"""Built-in streaming work-function workflow from CP2K v_hartree CUBE + Fermi level.

Sign convention (verified against CP2K 2026.2 V_HARTREE_CUBE and cube_esp.py):
  CP2K's native V_HARTREE_CUBE stores the electron electrostatic potential energy
  V_el = -e * phi_ESP in Hartree (opposite sign to physical ESP for a +1e test
  charge). Consequently, V_el(vacuum) lies ABOVE V_el(slab) and shares the exact
  same energy scale as Kohn-Sham eigenvalues and Fermi energy E_F:
      Phi = V_vac - E_F.

Core streaming planar averaging, vacuum-plateau detection (single-plateau symmetric
slab and dual-plateau Bengtsson dipole-corrected slab), Fermi-energy extraction,
and exclusive CSV/JSON export use Python stdlib only. PNG plotting uses optional
Matplotlib (exit code 6 when absent).
"""

from __future__ import annotations

import csv
import math
import os
import re
from contextlib import ExitStack
from pathlib import Path
from typing import Any

from . import __version__
from .cube import (
    BOHR_TO_ANGSTROM,
    HARTREE_TO_EV,
    CubeOptions,
    CubeReader,
    Statistics,
    Sum,
    finite,
)
from .errors import KitError, MissingDependency, OutputExists, ParseError
from .io import json_text, new_file, read_text
from .models import SCHEMA_VERSION
from .parser import _parse_output_text_with_ranges

MAX_PLANES = 100000
FERMI_UNITS = ("hartree", "au", "a.u.", "ev")
WF_CONVENTIONS = ("auto", "cp2k-v-hartree", "electron-potential")

_FERMI_OUT_RE = re.compile(
    r"^\s*Fermi\s+energy\s*:\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[EeDd][+-]?\d+)?)(?:\s*(a\.u\.|hartree|eV))?\s*$",
    re.I,
)
_MO_FERMI_RE = re.compile(
    r"^\s*MO\|\s*E\(Fermi\)\s*:\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[EeDd][+-]?\d+)?)\s*a\.u\.(?:\s+([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[EeDd][+-]?\d+)?)\s*eV)?",
    re.I,
)
_PDOS_FERMI_RE = re.compile(
    r"^\s*#.*E\(Fermi\)\s*=\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[EeDd][+-]?\d+)?)\s*a\.u\.(?:\s*=\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[EeDd][+-]?\d+)?)\s*eV)?",
    re.I,
)
_SLAB_DIPOLE_RE = re.compile(
    r"^\s*the\s+slab\s+\[electrons-Angstroem\]\s*:\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[EeDd][+-]?\d+)?)\s*$",
    re.I,
)


def _to_float(token: str, *, line: int, label: str) -> float:
    val = float(token.replace("D", "E").replace("d", "e"))
    if not math.isfinite(val):
        raise ParseError(f"Non-finite {label} at line {line}", line=line)
    return val


def extract_fermi_from_text(
    text: str,
    provenance: dict[str, Any],
    *,
    segment: int | None = None,
) -> dict[str, Any]:
    """Read-only Fermi energy (and optional slab dipole moment) extractor for CP2K .out or .pdos."""
    # First check if this is a .pdos/.dos file header
    first_nonempty = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    if first_nonempty.startswith("#"):
        for line_no, raw in enumerate(text.splitlines(), 1):
            m = _PDOS_FERMI_RE.match(raw)
            if m:
                ha = _to_float(m[1], line=line_no, label="E(Fermi)")
                ev = _to_float(m[2], line=line_no, label="E(Fermi) eV") if m[2] else ha * HARTREE_TO_EV
                return {
                    "fermi_hartree": ha,
                    "fermi_ev": ev,
                    "origin": "cp2k_pdos_header",
                    "line": line_no,
                    "source": dict(provenance),
                    "scf_converged": None,
                    "slab_dipole_e_angstrom": None,
                    "warnings": [
                        "Fermi energy was read from a .pdos/.dos header; verify SCF convergence independently in the CP2K .out file."
                    ],
                }
        raise ParseError(f"No E(Fermi) header line found in {provenance.get('path', '<text>')}", line=1)

    # Otherwise parse as a CP2K .out file and verify segment integrity
    run, lines, ranges = _parse_output_text_with_ranges(text, provenance)
    if segment is not None:
        if type(segment) is not int or segment < 1 or segment > len(run.segments):
            raise KitError(f"segment must be in 1..{len(run.segments)} (got {segment})")
        target_seg = run.segments[segment - 1]
    elif len(run.segments) == 1:
        target_seg = run.segments[0]
    else:
        raise KitError(
            f"CP2K output contains {len(run.segments)} segments; specify --segment explicitly (1..{len(run.segments)})"
        )

    lo_line, hi_line = ranges[target_seg.id]

    fermi_records: list[tuple[int, float, float, str]] = []
    dipole_records: list[tuple[int, float]] = []
    for line_no in range(lo_line, hi_line + 1):
        raw = lines[line_no - 1]
        m_f = _FERMI_OUT_RE.match(raw)
        if m_f:
            val = _to_float(m_f[1], line=line_no, label="Fermi energy")
            unit_tok = (m_f[2] or "hartree").lower()
            if unit_tok == "ev":
                fermi_records.append((line_no, val / HARTREE_TO_EV, val, "cp2k_out_fermi_line"))
            else:
                fermi_records.append((line_no, val, val * HARTREE_TO_EV, "cp2k_out_fermi_line"))
            continue
        m_mo = _MO_FERMI_RE.match(raw)
        if m_mo:
            ha = _to_float(m_mo[1], line=line_no, label="MO E(Fermi)")
            ev = _to_float(m_mo[2], line=line_no, label="MO E(Fermi) eV") if m_mo[2] else ha * HARTREE_TO_EV
            fermi_records.append((line_no, ha, ev, "cp2k_out_mo_fermi"))
            continue
        m_dip = _SLAB_DIPOLE_RE.match(raw)
        if m_dip:
            dipole_records.append((line_no, _to_float(m_dip[1], line=line_no, label="slab dipole moment")))

    if not fermi_records:
        raise KitError(
            "No 'Fermi energy:' or 'MO| E(Fermi):' line found in the selected CP2K output segment; "
            "OT runs without smearing/MO printing do not emit Fermi energy (specify --fermi-energy explicitly)"
        )

    line_no, ha, ev, origin = fermi_records[-1]
    warnings: list[str] = []
    if not target_seg.completed:
        warnings.append("Selected CP2K output segment lacks PROGRAM ENDED AT; verify completion before trusting work function.")
    if target_seg.scf_converged is not True:
        warnings.append("Selected CP2K output segment is not confirmed SCF-converged; work function may be unreliable.")
    if len(fermi_records) > 1:
        warnings.append(f"Observed {len(fermi_records)} Fermi energy records in segment; using the final record at line {line_no}.")

    return {
        "fermi_hartree": ha,
        "fermi_ev": ev,
        "origin": origin,
        "line": line_no,
        "segment": target_seg.id + 1,
        "source": dict(provenance),
        "scf_converged": target_seg.scf_converged,
        "completed": target_seg.completed,
        "slab_dipole_e_angstrom": dipole_records[-1][1] if dipole_records else None,
        "slab_dipole_line": dipole_records[-1][0] if dipole_records else None,
        "warnings": warnings,
    }


def extract_fermi(path: str | Path, *, segment: int | None = None) -> dict[str, Any]:
    text, provenance = read_text(path)
    return extract_fermi_from_text(text, provenance, segment=segment)


def _plane_mean_and_stats(values_sum: float, count: int, min_v: float, max_v: float, m2: float) -> tuple[float, float, float, float]:
    mean = values_sum / count
    std = math.sqrt(max(0.0, m2 / count))
    return mean, min_v, max_v, std


def _circular_vacuum_gap(atom_coords: list[float], period: float, offset: float = 0.0) -> tuple[float, float, float]:
    """Return (gap_start, gap_width, gap_end_unwrapped) for the largest periodic inter-atomic gap.

    Coordinates are measured in [offset, offset + period). Consequently, gap_start
    lies at the +normal (upper) face of the slab and gap_end_unwrapped lies at the
    -normal (lower) face of the next periodic slab image.
    """
    if not atom_coords:
        return offset, period, offset + period
    wrapped = sorted(offset + ((c - offset) % period) for c in atom_coords)
    best_width = -1.0
    best_start = offset
    n = len(wrapped)
    for i in range(n):
        a = wrapped[i]
        b = wrapped[i + 1] if i + 1 < n else wrapped[0] + period
        w = b - a
        if w > best_width:
            best_width = w
            best_start = a
    return best_start, best_width, best_start + best_width


def _stats_of(vals: list[float]) -> tuple[float, float]:
    mean = math.fsum(vals) / len(vals)
    var = math.fsum((v - mean) ** 2 for v in vals) / len(vals)
    return mean, math.sqrt(max(0.0, var))


def _in_circular_interval(pos: float, start: float, end_unwrapped: float, period: float, offset: float = 0.0) -> bool:
    rel_pos = (pos - offset) % period
    rel_start = (start - offset) % period
    span = end_unwrapped - start
    if span >= period:
        return True
    if span <= 0.0:
        return False
    return ((rel_pos - rel_start) % period) <= span + 1e-12


def _circular_offset(pos: float, start: float, period: float) -> float:
    return (pos - start) % period


def compute_work_function_from_reader(
    cube: CubeReader,
    *,
    axis: str = "z",
    potential_convention: str = "auto",
    fermi_info: dict[str, Any] | None = None,
    fermi_energy: float | None = None,
    fermi_unit: str = "hartree",
    vacuum_window: tuple[float, float] | None = None,
    dipole_correction: bool | None = None,
    slab_margin_angstrom: float = 2.5,
) -> dict[str, Any]:
    """Compute planar-averaged v_hartree potential, vacuum level(s), and work function from an open CubeReader."""
    axis_norm = axis.strip().lower()
    if axis_norm not in ("x", "y", "z"):
        raise KitError("axis must be x, y, or z (native CUBE grid index)")
    conv_req = potential_convention.strip().lower()
    if conv_req not in WF_CONVENTIONS:
        raise KitError(f"potential_convention must be one of {', '.join(WF_CONVENTIONS)}")
    if type(slab_margin_angstrom) not in (int, float) or not math.isfinite(float(slab_margin_angstrom)) or float(slab_margin_angstrom) < 0.0:
        raise KitError("slab_margin_angstrom must be finite and nonnegative")
    slab_margin = float(slab_margin_angstrom)

    # Resolve Fermi energy
    if fermi_info is not None and fermi_energy is not None:
        raise KitError("Specify either a CP2K output/PDOS file for Fermi energy or explicit fermi_energy, not both")
    if fermi_info is not None:
        ef_ha = float(fermi_info["fermi_hartree"])
        ef_ev = float(fermi_info["fermi_ev"])
        ef_meta = dict(fermi_info)
    elif fermi_energy is not None:
        if type(fermi_energy) not in (int, float) or not math.isfinite(float(fermi_energy)):
            raise KitError("fermi_energy must be finite")
        u = fermi_unit.strip().lower()
        if u not in FERMI_UNITS:
            raise KitError(f"Unsupported fermi_unit {fermi_unit!r} (expected hartree or eV)")
        if u == "ev":
            ef_ev = float(fermi_energy)
            ef_ha = ef_ev / HARTREE_TO_EV
        else:
            ef_ha = float(fermi_energy)
            ef_ev = ef_ha * HARTREE_TO_EV
        ef_meta = {
            "fermi_hartree": ef_ha,
            "fermi_ev": ef_ev,
            "origin": "user_explicit",
            "requested_unit": fermi_unit,
            "line": None,
            "source": None,
            "scf_converged": None,
            "slab_dipole_e_angstrom": None,
            "warnings": [],
        }
    else:
        raise KitError(
            "Work-function calculation requires a Fermi energy: pass --output-file (.out/.pdos) "
            "or explicit --fermi-energy"
        )

    # Verify CUBE sign convention (must be electron potential energy, NOT physical ESP)
    meta = cube.potential_convention
    if meta is None:
        if conv_req == "auto":
            raise KitError(
                "Untagged potential CUBE: specify --potential-convention cp2k-v-hartree or electron-potential "
                "(physical ESP has the opposite sign and cannot be silently assumed)"
            )
        resolved_conv = conv_req
    else:
        resolved_conv = meta["convention"]
        if resolved_conv == "physical-esp":
            raise KitError(
                "CUBE is tagged as physical-esp (opposite sign to CP2K V_HARTREE_CUBE electron potential energy); "
                "supply the native CP2K v_hartree CUBE for work-function analysis"
            )
        if conv_req != "auto" and conv_req != resolved_conv:
            raise KitError(f"Requested potential_convention {conv_req!r} conflicts with CUBE provenance {resolved_conv!r}")

    unit_scale_to_ha = 1.0
    if cube.scalar_unit not in {"unknown", "hartree/e", "au", "hartree"}:
        low_u = cube.scalar_unit.lower()
        if low_u in {"ev", "ev/e", "v"}:
            unit_scale_to_ha = 1.0 / HARTREE_TO_EV
        else:
            raise KitError(f"Unsupported potential CUBE scalar unit for work function: {cube.scalar_unit!r}")

    selected = ("x", "y", "z").index(axis_norm)
    grid = cube.canonical_grid()
    vectors = [[finite(v * BOHR_TO_ANGSTROM, "step conversion") for v in row] for row in grid["vectors"]]
    origin = [finite(v * BOHR_TO_ANGSTROM, "origin conversion") for v in grid["origin"]]
    n = cube.shape[selected]
    if n > MAX_PLANES:
        raise KitError(f"Work-function plane profile exceeds {MAX_PLANES} planes on selected axis")
    if n < 4:
        raise KitError("CUBE must contain at least 4 grid planes along the selected axis")

    others = [i for i in range(3) if i != selected]
    a, b = (vectors[i] for i in others)
    cross = [
        finite(a[1] * b[2] - a[2] * b[1], "plane cross product"),
        finite(a[2] * b[0] - a[0] * b[2], "plane cross product"),
        finite(a[0] * b[1] - a[1] * b[0], "plane cross product"),
    ]
    area_step = finite(math.hypot(*cross), "plane area")
    if area_step == 0.0:
        raise KitError("Degenerate averaging plane in potential CUBE")
    normal = [v / area_step for v in cross]
    projection = finite(math.fsum(v * w for v, w in zip(normal, vectors[selected])), "plane spacing")
    if projection < 0.0:
        normal = [-v for v in normal]
    spacing = abs(projection)
    if spacing == 0.0:
        raise KitError("Zero perpendicular plane spacing in potential CUBE")
    period_ang = finite(spacing * n, "periodic box length")
    offset = finite(math.fsum(v * w for v, w in zip(origin, normal)), "origin projection")
    points_per_plane = math.prod(cube.shape[i] for i in others)

    # Stream voxels once with online mean/min/max/M2 per plane
    counts = [0] * n
    means = [0.0] * n
    m2s = [Sum() for _ in range(n)]
    mins: list[float | None] = [None] * n
    maxs: list[float | None] = [None] * n
    stats = Statistics()
    divisor = math.prod(cube.shape[selected + 1:])
    for idx, raw_val in enumerate(cube.values()):
        val_ha = finite(raw_val * unit_scale_to_ha, "potential value")
        p_idx = (idx // divisor) % n
        c = counts[p_idx]
        if c == 0:
            mins[p_idx] = maxs[p_idx] = means[p_idx] = val_ha
        else:
            mins[p_idx] = min(mins[p_idx], val_ha)
            maxs[p_idx] = max(maxs[p_idx], val_ha)
            delta = val_ha - means[p_idx]
            means[p_idx] = finite(means[p_idx] + delta / (c + 1), "plane mean")
            m2s[p_idx].add(finite((delta * (c / (c + 1))) * delta, "plane variance"))
        counts[p_idx] = c + 1
        stats.add(raw_val)

    source_report = cube.report(stats)
    planes: list[dict[str, Any]] = []
    for p_idx in range(n):
        dist = finite(offset + p_idx * spacing, "plane position")
        mean_ha = means[p_idx]
        std_ha = math.sqrt(max(0.0, m2s[p_idx].value() / points_per_plane))
        planes.append({
            "index": p_idx,
            "distance_angstrom": dist,
            "mean_potential_hartree": mean_ha,
            "mean_potential_ev": mean_ha * HARTREE_TO_EV,
            "min_potential_ev": (mins[p_idx] or 0.0) * HARTREE_TO_EV,
            "max_potential_ev": (maxs[p_idx] or 0.0) * HARTREE_TO_EV,
            "std_potential_ev": std_ha * HARTREE_TO_EV,
        })

    # Project atom coordinates onto normal axis using the CUBE's actual length unit
    atom_to_ang = cube.length_factor() * BOHR_TO_ANGSTROM
    atom_proj: list[float] = []
    for atom in cube.atoms:
        pos_ang = [coord * atom_to_ang for coord in atom["position"]]
        atom_proj.append(math.fsum(p * w for p, w in zip(pos_ang, normal)))

    warnings = list(source_report["warnings"]) + list(ef_meta.get("warnings", []))

    # Determine vacuum region
    first_side_is_upper = False
    if vacuum_window is not None:
        w_lo, w_hi = float(vacuum_window[0]), float(vacuum_window[1])
        if not (math.isfinite(w_lo) and math.isfinite(w_hi)) or w_hi <= w_lo:
            raise KitError("vacuum_window requires two finite angstrom bounds with low < high")
        vac_planes = [p for p in planes if w_lo <= p["distance_angstrom"] <= w_hi]
        if not vac_planes:
            raise KitError(f"No grid planes fall inside explicit vacuum_window [{w_lo:g}, {w_hi:g}] angstrom")
        vac_origin = "user_explicit_window"
        gap_info = {"start_angstrom": w_lo, "end_angstrom": w_hi, "width_angstrom": w_hi - w_lo}
    else:
        gap_start, gap_width, gap_end = _circular_vacuum_gap(atom_proj, period_ang, offset=offset)
        eff_margin = min(slab_margin, 0.25 * gap_width)
        if gap_width < 2.0 * slab_margin:
            warnings.append(
                f"Largest inter-atomic vacuum gap ({gap_width:.2f} angstrom) is narrower than 2 * slab_margin "
                f"({2.0 * slab_margin:.2f} angstrom); using reduced margin {eff_margin:.2f} angstrom."
            )
        win_start = gap_start + eff_margin
        win_end = gap_end - eff_margin
        vac_planes = [
            p for p in planes if _in_circular_interval(p["distance_angstrom"], win_start, win_end, period_ang, offset=offset)
        ]
        # Sort vacuum planes sequentially across the periodic gap from win_start (+normal/upper slab face)
        # toward win_end (-normal/lower slab face of the next periodic image).
        vac_planes.sort(key=lambda p: _circular_offset(p["distance_angstrom"], win_start, period_ang))
        first_side_is_upper = bool(atom_proj)
        if not vac_planes:
            raise KitError("Could not locate any vacuum grid planes; specify --vacuum-window explicitly")
        vac_origin = "auto_largest_interatomic_gap"
        gap_info = {
            "largest_atomic_gap_start_angstrom": gap_start,
            "largest_atomic_gap_width_angstrom": gap_width,
            "effective_margin_angstrom": eff_margin,
            "window_start_angstrom": offset + ((win_start - offset) % period_ang),
            "window_width_angstrom": win_end - win_start,
        }

    # Check for dipole step inside the vacuum window
    vac_vals = [p["mean_potential_ev"] for p in vac_planes]
    diffs: list[float] = []
    med_diff = 0.0
    max_step_idx = None
    max_step_abs = 0.0
    if len(vac_vals) >= 6:
        diffs = [abs(vac_vals[i + 1] - vac_vals[i]) for i in range(len(vac_vals) - 1)]
        med_diff = sorted(diffs)[len(diffs) // 2]
        for i, d in enumerate(diffs):
            if d > max_step_abs:
                max_step_abs = d
                max_step_idx = i
        auto_step_detected = (
            max_step_idx is not None
            and max_step_abs > max(0.05, 8.0 * max(med_diff, 1e-6))
            and 1 <= max_step_idx <= len(vac_vals) - 3
        )
    else:
        auto_step_detected = False

    has_out_dipole = ef_meta.get("slab_dipole_e_angstrom") is not None
    use_dipole_split = (
        dipole_correction is True
        or (dipole_correction is None and (auto_step_detected or (has_out_dipole and max_step_idx is not None and max_step_abs > 0.02)))
    )

    if use_dipole_split and max_step_idx is not None and 1 <= max_step_idx <= len(vac_vals) - 3:
        # Exclude contiguous transition ramp planes around max_step_idx while retaining >= 2 plateau planes per side
        ramp_thresh = max(0.01, 5.0 * max(med_diff, 1e-6), 0.05 * max_step_abs)
        left_end = max_step_idx + 1
        while left_end > 2 and diffs[left_end - 2] > ramp_thresh:
            left_end -= 1
        # If the transition was a single-grid-step jump (no ramp detected), drop 1 guard plane when ample planes exist
        if left_end == max_step_idx + 1 and left_end >= 4:
            left_end -= 1

        right_start = max_step_idx + 1
        while right_start < len(vac_vals) - 2 and diffs[right_start] > ramp_thresh:
            right_start += 1
        if right_start == max_step_idx + 1 and (len(vac_vals) - right_start) >= 4:
            right_start += 1

        first_vals = vac_vals[:left_end]
        second_vals = vac_vals[right_start:]
        if first_side_is_upper:
            # First side borders the +normal (upper) slab face; second side borders the -normal (lower) slab face
            upper_vals, lower_vals = first_vals, second_vals
        else:
            lower_vals, upper_vals = first_vals, second_vals

        v_lo, std_lo = _stats_of(lower_vals)
        v_hi, std_hi = _stats_of(upper_vals)
        wf_lo = v_lo - ef_ev
        wf_hi = v_hi - ef_ev
        dipole_step_ev = v_hi - v_lo
        d1 = vac_planes[max_step_idx]["distance_angstrom"]
        d2 = vac_planes[max_step_idx + 1]["distance_angstrom"]
        delta_d = (d2 - d1) % period_ang
        step_pos = offset + (((d1 - offset) + 0.5 * delta_d) % period_ang)
        if max(std_lo, std_hi) > 0.02:
            warnings.append(
                f"Vacuum plateau std ({max(std_lo, std_hi):.4f} eV) exceeds 0.02 eV; check vacuum thickness and dipole-plane placement."
            )
        result_block: dict[str, Any] = {
            "mode": "dipole_corrected_dual_plateau",
            "vacuum_level_ev": 0.5 * (v_lo + v_hi),
            "work_function_ev": 0.5 * (wf_lo + wf_hi),
            "vacuum_lower_ev": v_lo,
            "vacuum_upper_ev": v_hi,
            "vacuum_lower_std_ev": std_lo,
            "vacuum_upper_std_ev": std_hi,
            "work_function_lower_ev": wf_lo,
            "work_function_upper_ev": wf_hi,
            "dipole_step_ev": dipole_step_ev,
            "dipole_step_position_angstrom": step_pos,
            "lower_plane_count": len(lower_vals),
            "upper_plane_count": len(upper_vals),
            "vacuum_std_ev": max(std_lo, std_hi),
        }
    else:
        if dipole_correction is True:
            warnings.append(
                "Dipole correction split was requested, but no distinct step was resolved inside the selected vacuum window; "
                "reporting a single vacuum plateau."
            )
        v_vac, v_std = _stats_of(vac_vals)
        wf_ev = v_vac - ef_ev
        if v_std > 0.02:
            warnings.append(
                f"Vacuum plateau std ({v_std:.4f} eV) exceeds 0.02 eV; slab may have an uncompensated dipole or insufficient vacuum."
            )
        result_block = {
            "mode": "single_plateau",
            "vacuum_level_ev": v_vac,
            "work_function_ev": wf_ev,
            "vacuum_lower_ev": None,
            "vacuum_upper_ev": None,
            "vacuum_lower_std_ev": None,
            "vacuum_upper_std_ev": None,
            "work_function_lower_ev": None,
            "work_function_upper_ev": None,
            "dipole_step_ev": None,
            "dipole_step_position_angstrom": None,
            "lower_plane_count": None,
            "upper_plane_count": None,
            "vacuum_std_ev": v_std,
        }

    return {
        "schema_version": SCHEMA_VERSION,
        "operation": "work_function",
        "parser": {"name": "cp2kkit", "version": __version__},
        "software": "CP2K",
        "potential_cube": source_report,
        "potential_convention": resolved_conv,
        "sign_convention": "CP2K electron potential energy V_el = -e * phi_ESP; work function Phi = V_vac - E_F",
        "axis": axis_norm,
        "axis_semantics": "native CUBE grid index, zero-based planes",
        "normal_cartesian": normal,
        "plane_spacing_angstrom": spacing,
        "period_angstrom": period_ang,
        "origin_projection_angstrom": offset,
        "energy_unit": "eV",
        "fermi_energy_hartree": ef_ha,
        "fermi_energy_ev": ef_ev,
        "fermi_provenance": ef_meta,
        "vacuum_selection": vac_origin,
        "vacuum_window_info": gap_info,
        "vacuum_plane_count": len(vac_planes),
        **result_block,
        "planes": planes,
        "warnings": warnings,
        "validation": {
            "calculation_settings_verified": False,
            "vacuum_flatness_threshold_ev": 0.02,
            "vacuum_plateau_flat": result_block["vacuum_std_ev"] <= 0.02,
        },
    }


def compute_work_function(
    cube_path: str | Path,
    *,
    axis: str = "z",
    cube_options: CubeOptions | None = None,
    potential_convention: str = "auto",
    output_file: str | Path | None = None,
    segment: int | None = None,
    fermi_energy: float | None = None,
    fermi_unit: str = "hartree",
    vacuum_window: tuple[float, float] | None = None,
    dipole_correction: bool | None = None,
    slab_margin_angstrom: float = 2.5,
) -> dict[str, Any]:
    """Compute work function from a CP2K v_hartree CUBE and optional .out/.pdos or explicit Fermi energy."""
    fermi_info = extract_fermi(output_file, segment=segment) if output_file is not None else None
    with CubeReader(cube_path, cube_options) as cube:
        return compute_work_function_from_reader(
            cube,
            axis=axis,
            potential_convention=potential_convention,
            fermi_info=fermi_info,
            fermi_energy=fermi_energy,
            fermi_unit=fermi_unit,
            vacuum_window=vacuum_window,
            dipole_correction=dipole_correction,
            slab_margin_angstrom=slab_margin_angstrom,
        )


def export_work_function(
    output_path: str | Path,
    report: dict[str, Any],
    *,
    plot_png: bool = False,
) -> list[Path]:
    """Exclusively export planar potential CSV + work-function JSON sidecar + optional PNG."""
    target = Path(output_path)
    want_png = plot_png or target.suffix.lower() == ".png"
    if want_png:
        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
        except ImportError as exc:
            raise MissingDependency(
                "Matplotlib is required for work-function PNG plotting; install cp2kkit[plot] or export CSV/JSON instead"
            ) from exc
        png_path: Path | None = target if target.suffix.lower() == ".png" else target.with_suffix(".png")
        csv_path = png_path.with_suffix(".csv")
        json_path = png_path.with_suffix(".json")
    elif target.suffix.lower() == ".json":
        png_path = None
        json_path = target
        csv_path = target.with_suffix(".csv")
    else:
        png_path = None
        csv_path = target
        json_path = Path(str(target) + ".json")

    for p in (png_path, csv_path, json_path):
        if p is not None and os.path.lexists(p):
            raise OutputExists(f"Refusing to overwrite: {p}")

    written: list[Path] = []
    with ExitStack() as stack:
        csv_handle = stack.enter_context(new_file(csv_path))
        writer = csv.writer(csv_handle, lineterminator="\n")
        writer.writerow([
            "index",
            "distance_angstrom",
            "mean_potential_hartree",
            "mean_potential_ev",
            "min_potential_ev",
            "max_potential_ev",
            "std_potential_ev",
        ])
        for row in report["planes"]:
            writer.writerow([
                row["index"],
                f"{row['distance_angstrom']:.8f}",
                f"{row['mean_potential_hartree']:.10g}",
                f"{row['mean_potential_ev']:.10g}",
                f"{row['min_potential_ev']:.10g}",
                f"{row['max_potential_ev']:.10g}",
                f"{row['std_potential_ev']:.10g}",
            ])
        written.append(csv_path.resolve())

        meta = {k: v for k, v in report.items() if k != "planes"}
        meta["csv_path"] = str(csv_path.resolve())
        if png_path is not None:
            meta["png_path"] = str(png_path.resolve())
        json_handle = stack.enter_context(new_file(json_path))
        json_handle.write(json_text(meta))
        written.append(json_path.resolve())

        if png_path is not None:
            fig, ax = plt.subplots(figsize=(8.0, 4.6), dpi=150)
            try:
                xs = [p["distance_angstrom"] for p in report["planes"]]
                ys = [p["mean_potential_ev"] for p in report["planes"]]
                ax.plot(xs, ys, color="#1f4e79", linewidth=1.6, label="Planar-averaged $V_{Hartree}$ (electron potential)")
                ef = report["fermi_energy_ev"]
                ax.axhline(ef, color="#b8332a", linestyle="--", linewidth=1.2, label=f"$E_F$ = {ef:.3f} eV")
                if report["mode"] == "dipole_corrected_dual_plateau":
                    ax.axhline(
                        report["vacuum_lower_ev"],
                        color="#2ca02c",
                        linestyle=":",
                        linewidth=1.1,
                        label=f"$V_{{vac,-{report['axis']}}}$ = {report['vacuum_lower_ev']:.3f} eV ($\\Phi$={report['work_function_lower_ev']:.3f} eV)",
                    )
                    ax.axhline(
                        report["vacuum_upper_ev"],
                        color="#9467bd",
                        linestyle=":",
                        linewidth=1.1,
                        label=f"$V_{{vac,+{report['axis']}}}$ = {report['vacuum_upper_ev']:.3f} eV ($\\Phi$={report['work_function_upper_ev']:.3f} eV)",
                    )
                else:
                    ax.axhline(
                        report["vacuum_level_ev"],
                        color="#2ca02c",
                        linestyle=":",
                        linewidth=1.2,
                        label=f"$V_{{vac}}$ = {report['vacuum_level_ev']:.3f} eV ($\\Phi$={report['work_function_ev']:.3f} eV)",
                    )
                ax.set_xlabel(f"Position along {report['axis'].upper()} (Å)")
                ax.set_ylabel("Planar-averaged electron potential (eV)")
                ax.set_title(f"Work Function Profile ({Path(report['potential_cube']['source']['path']).name})")
                ax.legend(frameon=False, fontsize=8)
                ax.grid(True, linestyle=":", alpha=0.35)
                fig.tight_layout()
                png_handle = stack.enter_context(new_file(png_path, binary=True))
                fig.savefig(png_handle, format="png")
            finally:
                plt.close(fig)
            written.insert(0, png_path.resolve())

    return written
