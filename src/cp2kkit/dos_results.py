"""Pure-stdlib CP2K DOS/PDOS/CURVE & k-point eigenvalue parser, broadening, and optional PNG plotter.

Supports four CP2K 2026.2 (and classic) inputs:
  1. Discrete kind-projected *.pdos files (both CP2K 2026.2 multi-line E(Fermi)/E(HOCO)/Total
     headers and classic single-line headers; RKS and UKS alpha/beta files).
  2. Pre-broadened CP2K 2026.2 &CURVE files (*-curve-*.dos and *-k*_curve-*.pdos).
  3. Raw histogram *.dos files (Energy[a.u.], Density, Occupation).
  4. K-point eigenvalues from CP2K *.bs files (reusing band_results.parse_band_structure_text).

Core parsing, Gaussian/Lorentzian/Pseudo-Voigt broadening, shell aggregation, gap estimation,
and exclusive CSV/JSON export use Python stdlib only. PNG plotting uses optional Matplotlib
(exit code 6 when absent).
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
from .band_results import parse_band_structure_text
from .cube import HARTREE_TO_EV
from .errors import KitError, MissingDependency, OutputExists, ParseError
from .io import json_text, new_file, read_text
from .models import SCHEMA_VERSION

DOS_LINESHAPES = ("gaussian", "lorentzian", "pseudo_voigt")
DOS_ENERGY_ZEROS = ("auto", "fermi", "hoco", "absolute")
_LN2_2 = 2.0 * math.sqrt(2.0 * math.log(2.0))  # FWHM / sigma for Gaussian

_KIND_RE = re.compile(
    r"^\s*#\s*(?:K-point\s+)?Projected\s+DOS\s+for\s+atomic\s+kind\s+(\S+)\s+at\s+iteration\s+step\s+i\s*=\s*(\d+)(?:,\s*E\(Fermi\)\s*=\s*([+-]?\S+)\s*a\.u\.)?",
    re.I,
)
_DOS_ITER_RE = re.compile(r"^\s*#\s*DOS\s+at\s+iteration\s+step\s+i\s*=\s*(\d+)", re.I)
_E_FERMI_RE = re.compile(r"^\s*#\s*E\(Fermi\)\s*=\s*([+-]?\S+)\s*a\.u\.(?:\s*=\s*([+-]?\S+)\s*eV)?", re.I)
_E_HOCO_RE = re.compile(r"^\s*#\s*E\(HOCO\)\s*=\s*([+-]?\S+)\s*a\.u\.(?:\s*=\s*([+-]?\S+)\s*eV)?", re.I)
_ENERGY_ZERO_RE = re.compile(r"^\s*#\s*Energy\s+zero\s*:\s*(.+)$", re.I)
_BROADEN_RE = re.compile(r"^\s*#\s*(Gaussian|Lorentzian|Pseudo-?Voigt)\s+broadening,\s*FWHM\s*=\s*([+-]?\S+)\s*a\.u\.(?:\s*=\s*([+-]?\S+)\s*eV)?", re.I)


def _finite_float(token: str, *, line: int, label: str) -> float:
    try:
        value = float(token.replace("D", "E").replace("d", "e"))
    except ValueError as exc:
        raise ParseError(f"Malformed {label} {token!r} at line {line}", line=line) from exc
    if not math.isfinite(value):
        raise ParseError(f"Non-finite {label} {token!r} at line {line}", line=line)
    return value


_SPIN_TOKEN_RE = re.compile(
    r"(?:^|[-_])(alpha|beta)(?=(?:_k\d+|_list\d+|_curve|-\d+|\.|$))",
    re.I,
)


def _infer_spin_from_name(path_str: str) -> str:
    name = Path(path_str).name
    matches = list(_SPIN_TOKEN_RE.finditer(name))
    if not matches:
        return "restricted"
    return matches[-1].group(1).lower()


def _shell_of_orbital(col_name: str) -> str | None:
    low = col_name.strip().lower()
    if low in {"total", "density", "occupation"}:
        return None
    if low.startswith("s"):
        return "s"
    if low.startswith("p"):
        return "p"
    if low.startswith("d"):
        return "d"
    if low.startswith("f"):
        return "f"
    if low.startswith("g"):
        return "g"
    return low


def _parse_single_dos_or_pdos_text(text: str, provenance: dict[str, Any]) -> dict[str, Any]:
    """Parse one CP2K .pdos, .dos, or curve .dos/.pdos text file."""
    lines = text.splitlines()
    kind_label: str | None = None
    is_kpoint_pdos = False
    iteration_step: int | None = None
    e_fermi_ha: float | None = None
    e_fermi_ev: float | None = None
    e_hoco_ha: float | None = None
    e_hoco_ev: float | None = None
    curve_energy_zero: str | None = None
    curve_broadening: dict[str, Any] | None = None
    columns: list[str] | None = None
    energy_unit: str = "hartree"
    file_format: str | None = None
    rows: list[list[float]] = []

    for line_no, raw in enumerate(lines, 1):
        stripped = raw.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            m_kind = _KIND_RE.match(raw)
            if m_kind:
                kind_label = m_kind[1]
                iteration_step = int(m_kind[2])
                is_kpoint_pdos = "k-point" in raw.lower()
                if m_kind[3] is not None:
                    e_fermi_ha = _finite_float(m_kind[3], line=line_no, label="E(Fermi)")
                    e_fermi_ev = e_fermi_ha * HARTREE_TO_EV
                continue
            m_iter = _DOS_ITER_RE.match(raw)
            if m_iter:
                iteration_step = int(m_iter[1])
                continue
            m_ef = _E_FERMI_RE.match(raw)
            if m_ef:
                e_fermi_ha = _finite_float(m_ef[1], line=line_no, label="E(Fermi)")
                e_fermi_ev = (
                    _finite_float(m_ef[2], line=line_no, label="E(Fermi) eV")
                    if m_ef[2] is not None
                    else e_fermi_ha * HARTREE_TO_EV
                )
                continue
            m_hoco = _E_HOCO_RE.match(raw)
            if m_hoco:
                e_hoco_ha = _finite_float(m_hoco[1], line=line_no, label="E(HOCO)")
                e_hoco_ev = (
                    _finite_float(m_hoco[2], line=line_no, label="E(HOCO) eV")
                    if m_hoco[2] is not None
                    else e_hoco_ha * HARTREE_TO_EV
                )
                continue
            m_ez = _ENERGY_ZERO_RE.match(raw)
            if m_ez:
                curve_energy_zero = m_ez[1].strip()
                continue
            m_br = _BROADEN_RE.match(raw)
            if m_br:
                fwhm_ha = _finite_float(m_br[2], line=line_no, label="broadening FWHM")
                fwhm_ev = (
                    _finite_float(m_br[3], line=line_no, label="broadening FWHM eV")
                    if m_br[3] is not None
                    else fwhm_ha * HARTREE_TO_EV
                )
                curve_broadening = {
                    "type": m_br[1].lower().replace("-", "_"),
                    "fwhm_hartree": fwhm_ha,
                    "fwhm_ev": fwhm_ev,
                }
                continue

            # Column header line (normalize classic CP2K 'Eigenvalue [a.u.]' space before '[')
            body = stripped.lstrip("#").strip()
            if "Energy[eV]" in body or "Energy[a.u.]" in body or "Energy [" in body or "Eigenvalue" in body:
                tokens = re.sub(r"\s+\[", "[", body).split()
                if any("Energy[eV]" in t or "Eigenvalue[eV]" in t for t in tokens):
                    energy_unit = "eV"
                elif any("Energy[a.u.]" in t or "Eigenvalue[a.u.]" in t for t in tokens):
                    energy_unit = "hartree"
                columns = tokens
                if tokens[0].upper() == "MO" and len(tokens) >= 4:
                    file_format = "pdos_discrete"
                elif curve_broadening is not None or curve_energy_zero is not None:
                    file_format = "pdos_curve" if kind_label is not None else "dos_curve"
                elif kind_label is not None:
                    file_format = "pdos_curve"
                else:
                    file_format = "dos_raw"
            continue

        if columns is None:
            raise ParseError(f"Data row encountered before CP2K DOS/PDOS column header at line {line_no}", line=line_no)
        parts = stripped.split()
        if len(parts) != len(columns):
            raise ParseError(
                f"Row has {len(parts)} columns, expected {len(columns)} at line {line_no}",
                line=line_no,
            )
        if file_format == "pdos_discrete":
            try:
                mo_idx = int(parts[0])
            except ValueError as exc:
                raise ParseError(f"Invalid MO index {parts[0]!r} at line {line_no}", line=line_no) from exc
            vals = [float(mo_idx)] + [
                _finite_float(tok, line=line_no, label=columns[i]) for i, tok in enumerate(parts[1:], 1)
            ]
        else:
            vals = [_finite_float(tok, line=line_no, label=columns[i]) for i, tok in enumerate(parts)]
        rows.append(vals)

    if columns is None or file_format is None or not rows:
        raise ParseError(f"No recognizable CP2K DOS/PDOS table found in {provenance.get('path', '<text>')}", line=1)

    spin = _infer_spin_from_name(provenance.get("path", ""))
    if file_format == "pdos_discrete" and spin != "restricted":
        # Double-occupied orbitals (> 1.5) prove spin-restricted output even if project name matched
        if max(r[2] for r in rows) > 1.5:
            spin = "restricted"
    return {
        "source": dict(provenance),
        "format": file_format,
        "kind": kind_label,
        "is_kpoint_pdos": is_kpoint_pdos,
        "spin": spin,
        "iteration_step": iteration_step,
        "energy_unit": energy_unit,
        "e_fermi_hartree": e_fermi_ha,
        "e_fermi_ev": e_fermi_ev,
        "e_hoco_hartree": e_hoco_ha,
        "e_hoco_ev": e_hoco_ev,
        "curve_energy_zero": curve_energy_zero,
        "curve_broadening": curve_broadening,
        "columns": columns,
        "rows": rows,
    }


def _kernel_value(dx: float, lineshape: str, fwhm: float, voigt_mixing: float) -> float:
    if lineshape == "gaussian":
        sigma = fwhm / _LN2_2
        arg = 0.5 * (dx / sigma) ** 2
        return 0.0 if arg >= 700.0 else math.exp(-arg) / (sigma * math.sqrt(2.0 * math.pi))
    if lineshape == "lorentzian":
        gamma = 0.5 * fwhm
        return (gamma / math.pi) / (dx * dx + gamma * gamma)
    # pseudo_voigt
    g = _kernel_value(dx, "gaussian", fwhm, 0.0)
    l = _kernel_value(dx, "lorentzian", fwhm, 1.0)
    return voigt_mixing * l + (1.0 - voigt_mixing) * g


def analyze_dos_texts(
    items: list[tuple[str, dict[str, Any]]],
    *,
    lineshape: str = "gaussian",
    fwhm_ev: float = 0.1,
    voigt_mixing: float = 0.5,
    energy_zero: str = "auto",
    e_min_ev: float | None = None,
    e_max_ev: float | None = None,
    points: int = 1001,
    occ_threshold: float = 0.5,
    fermi_energy_ev: float | None = None,
) -> dict[str, Any]:
    """Parse one or more CP2K .pdos/.dos/.bs texts and produce broadened DOS/PDOS & gap analysis."""
    if not items:
        raise KitError("At least one CP2K .pdos, .dos, or .bs file is required")
    lineshape_norm = lineshape.strip().lower()
    if lineshape_norm not in DOS_LINESHAPES:
        raise KitError(f"lineshape must be one of {', '.join(DOS_LINESHAPES)}")
    energy_zero_norm = energy_zero.strip().lower()
    if energy_zero_norm not in DOS_ENERGY_ZEROS:
        raise KitError(f"energy_zero must be one of {', '.join(DOS_ENERGY_ZEROS)}")
    if type(fwhm_ev) not in (int, float) or not math.isfinite(float(fwhm_ev)) or float(fwhm_ev) <= 0.0:
        raise KitError("fwhm_ev must be finite and positive")
    fwhm_ev = float(fwhm_ev)
    if type(voigt_mixing) not in (int, float) or not math.isfinite(float(voigt_mixing)) or not 0.0 <= float(voigt_mixing) <= 1.0:
        raise KitError("voigt_mixing must be a finite number in [0, 1]")
    voigt_mixing = float(voigt_mixing)
    if type(points) is not int or not 2 <= points <= 50001:
        raise KitError("points must be an integer in [2, 50001]")
    if (
        type(occ_threshold) not in (int, float)
        or not math.isfinite(float(occ_threshold))
        or not 0.0 < float(occ_threshold) < 2.0
    ):
        raise KitError("occ_threshold must be a finite number strictly between 0 and 2")
    occ_threshold = float(occ_threshold)
    if e_min_ev is not None and (type(e_min_ev) not in (int, float) or not math.isfinite(float(e_min_ev))):
        raise KitError("e_min_ev must be finite")
    if e_max_ev is not None and (type(e_max_ev) not in (int, float) or not math.isfinite(float(e_max_ev))):
        raise KitError("e_max_ev must be finite")
    if e_min_ev is not None and e_max_ev is not None and float(e_max_ev) <= float(e_min_ev):
        raise KitError("e_max_ev must be greater than e_min_ev")
    if fermi_energy_ev is not None:
        if type(fermi_energy_ev) not in (int, float) or not math.isfinite(float(fermi_energy_ev)):
            raise KitError("fermi_energy_ev must be finite")
        fermi_energy_ev = float(fermi_energy_ev)

    # Check if input is a CP2K .bs band-structure file (k-point eigenvalue DOS/gap extraction)
    if len(items) == 1 and re.search(r"^\s*#\s*Set\s+\d+\s*:", items[0][0], re.M | re.I):
        return _dos_from_band_structure(
            items[0][0],
            items[0][1],
            lineshape=lineshape_norm,
            fwhm_ev=fwhm_ev,
            voigt_mixing=voigt_mixing,
            energy_zero=energy_zero_norm,
            e_min_ev=e_min_ev,
            e_max_ev=e_max_ev,
            points=points,
            occ_threshold=occ_threshold,
            fermi_energy_ev=fermi_energy_ev,
        )

    parsed_files = []
    for text, prov in items:
        try:
            parsed_files.append(_parse_single_dos_or_pdos_text(text, prov))
        except ParseError as exc:
            exc.source_path = prov.get("path")
            raise
    formats = {p["format"] for p in parsed_files}
    if len(formats) != 1:
        raise KitError(f"Cannot mix incompatible DOS/PDOS file formats in one call: {sorted(formats)}")
    fmt = next(iter(formats))

    if fmt in {"dos_curve", "pdos_curve"}:
        return _assemble_prebroadened_curves(
            parsed_files,
            energy_zero=energy_zero_norm,
            e_min_ev=e_min_ev,
            e_max_ev=e_max_ev,
            fermi_energy_ev=fermi_energy_ev,
        )
    if fmt == "dos_raw":
        if len(parsed_files) != 1:
            raise KitError("Raw histogram .dos analysis accepts one file at a time")
        return _broaden_raw_dos(
            parsed_files[0],
            lineshape=lineshape_norm,
            fwhm_ev=fwhm_ev,
            voigt_mixing=voigt_mixing,
            energy_zero=energy_zero_norm,
            e_min_ev=e_min_ev,
            e_max_ev=e_max_ev,
            points=points,
            fermi_energy_ev=fermi_energy_ev,
        )
    # pdos_discrete: one or more kind/spin .pdos files
    return _broaden_discrete_pdos(
        parsed_files,
        lineshape=lineshape_norm,
        fwhm_ev=fwhm_ev,
        voigt_mixing=voigt_mixing,
        energy_zero=energy_zero_norm,
        e_min_ev=e_min_ev,
        e_max_ev=e_max_ev,
        points=points,
        occ_threshold=occ_threshold,
        fermi_energy_ev=fermi_energy_ev,
    )


def _dos_from_band_structure(
    text: str,
    provenance: dict[str, Any],
    *,
    lineshape: str,
    fwhm_ev: float,
    voigt_mixing: float,
    energy_zero: str,
    e_min_ev: float | None,
    e_max_ev: float | None,
    points: int,
    occ_threshold: float,
    fermi_energy_ev: float | None,
) -> dict[str, Any]:
    bs = parse_band_structure_text(
        text,
        provenance,
        occ_threshold=occ_threshold,
        energy_zero="vbm" if energy_zero == "hoco" else energy_zero,
        fermi_energy_ev=fermi_energy_ev,
    )
    ref_ev = bs["energy_reference_ev"]
    all_e = [e - ref_ev for pt in bs["points"] for e in pt["energies_ev"]]
    pad = max(1.0, 5.0 * fwhm_ev)
    lo = float(e_min_ev) if e_min_ev is not None else min(all_e) - pad
    hi = float(e_max_ev) if e_max_ev is not None else max(all_e) + pad
    if hi <= lo:
        raise KitError("Computed DOS energy range is empty; specify explicit e_min_ev and e_max_ev")
    step = (hi - lo) / (points - 1)
    grid = [lo + i * step for i in range(points)]

    curves: dict[str, list[float]] = {}
    spin_list = bs["spins"]
    for spin_id in spin_list:
        spin_pts = [pt for pt in bs["points"] if pt["spin"] == spin_id]
        total_w = sum(pt["weight"] for pt in spin_pts)
        if total_w <= 0.0:
            total_w = float(len(spin_pts))
        occ_factor = 1.0 if bs["spin_polarized"] else 2.0
        y_vals = [0.0] * points
        cutoff = 6.0 * fwhm_ev if lineshape == "gaussian" else (hi - lo) + 10.0 * fwhm_ev
        for pt in spin_pts:
            w = (pt["weight"] / total_w) * occ_factor
            for e_val in pt["energies_ev"]:
                e0 = e_val - ref_ev
                i0 = max(0, int(math.floor((e0 - cutoff - lo) / step)))
                i1 = min(points - 1, int(math.ceil((e0 + cutoff - lo) / step)))
                for idx in range(i0, i1 + 1):
                    y_vals[idx] += w * _kernel_value(grid[idx] - e0, lineshape, fwhm_ev, voigt_mixing)
        key = f"total_spin{spin_id}" if bs["spin_polarized"] else "total"
        curves[key] = y_vals
    if bs["spin_polarized"]:
        curves["total"] = [sum(curves[f"total_spin{s}"][i] for s in spin_list) for i in range(points)]

    return {
        "schema_version": SCHEMA_VERSION,
        "operation": "dos_analysis",
        "source_mode": "kpoint_eigenvalues_bs",
        "parser": {"name": "cp2kkit", "version": __version__},
        "software": "CP2K",
        "sources": [dict(provenance)],
        "spin_polarized": bs["spin_polarized"],
        "energy_unit": "eV",
        "dos_unit": "states/eV",
        "energy_zero_requested": energy_zero,
        "energy_zero_resolved": bs["energy_zero_resolved"],
        "energy_reference_ev": ref_ev,
        "e_fermi_ev": fermi_energy_ev,
        "e_hoco_ev": bs["vbm"]["energy_ev"] if bs["vbm"] is not None else None,
        "gap_type": bs["gap_type"],
        "band_gap_ev": bs["indirect_gap_ev"],
        "direct_gap_ev": bs["direct_gap_ev"],
        "vbm_ev": bs["vbm"]["energy_ev"] if bs["vbm"] is not None else None,
        "cbm_ev": bs["cbm"]["energy_ev"] if bs["cbm"] is not None else None,
        "broadening": {
            "source": "cp2kkit_builtin",
            "lineshape": lineshape,
            "fwhm_ev": fwhm_ev,
            "voigt_mixing": voigt_mixing if lineshape == "pseudo_voigt" else None,
        },
        "range_ev": [lo, hi],
        "points": points,
        "energy_ev": grid,
        "curves": curves,
        "kinds": [],
        "warnings": list(bs["warnings"]) + [
            "DOS computed from .bs k-point path eigenvalues is path-weighted, not a uniform Brillouin-zone Monkhorst-Pack mesh."
        ],
    }


def _broaden_raw_dos(
    parsed: dict[str, Any],
    *,
    lineshape: str,
    fwhm_ev: float,
    voigt_mixing: float,
    energy_zero: str,
    e_min_ev: float | None,
    e_max_ev: float | None,
    points: int,
    fermi_energy_ev: float | None,
) -> dict[str, Any]:
    scale = HARTREE_TO_EV if parsed["energy_unit"] == "hartree" else 1.0
    ef_ev = fermi_energy_ev if fermi_energy_ev is not None else parsed["e_fermi_ev"]
    hoco_ev = parsed["e_hoco_ev"]
    ref_ev, ref_kind = _resolve_ref(energy_zero, ef_ev, hoco_ev)

    energies = [row[0] * scale - ref_ev for row in parsed["rows"]]
    weights = [row[1] for row in parsed["rows"]]
    occs = [row[2] for row in parsed["rows"]]

    pad = max(1.0, 5.0 * fwhm_ev)
    lo = float(e_min_ev) if e_min_ev is not None else min(energies) - pad
    hi = float(e_max_ev) if e_max_ev is not None else max(energies) + pad
    step = (hi - lo) / (points - 1)
    grid = [lo + i * step for i in range(points)]
    y_total = [0.0] * points
    y_occ = [0.0] * points
    cutoff = 6.0 * fwhm_ev if lineshape == "gaussian" else (hi - lo) + 10.0 * fwhm_ev
    for e0, dens_w, occ_w in zip(energies, weights, occs):
        if dens_w == 0.0 and occ_w == 0.0:
            continue
        i0 = max(0, int(math.floor((e0 - cutoff - lo) / step)))
        i1 = min(points - 1, int(math.ceil((e0 + cutoff - lo) / step)))
        for idx in range(i0, i1 + 1):
            kval = _kernel_value(grid[idx] - e0, lineshape, fwhm_ev, voigt_mixing)
            y_total[idx] += dens_w * kval
            y_occ[idx] += occ_w * kval

    # Estimate occupied/unoccupied gap from raw histogram bins
    raw_e_sorted = sorted({row[0] * scale for row in parsed["rows"]})
    bin_spacings = [b - a for a, b in zip(raw_e_sorted, raw_e_sorted[1:]) if b > a]
    bin_de = sorted(bin_spacings)[len(bin_spacings) // 2] if bin_spacings else 0.0
    occ_bins = [row[0] * scale for row in parsed["rows"] if row[2] > 1e-6]
    unocc_bins = [row[0] * scale for row in parsed["rows"] if row[1] > 1e-9 and row[2] <= 1e-6]
    vbm_ev = max(occ_bins) if occ_bins else hoco_ev
    cbm_ev = min((e for e in unocc_bins if vbm_ev is None or e > vbm_ev), default=None)
    raw_gap = (cbm_ev - vbm_ev) if (vbm_ev is not None and cbm_ev is not None) else None
    if raw_gap is not None and bin_de > 0.0 and raw_gap <= 1.5 * bin_de:
        gap_type = "metallic_or_unresolved"
        gap_ev: float | None = 0.0
    elif raw_gap is not None and raw_gap > 0.0:
        gap_type = "gapped"
        gap_ev = raw_gap
    else:
        gap_type = "unknown"
        gap_ev = raw_gap

    return {
        "schema_version": SCHEMA_VERSION,
        "operation": "dos_analysis",
        "source_mode": "dos_raw",
        "parser": {"name": "cp2kkit", "version": __version__},
        "software": "CP2K",
        "sources": [parsed["source"]],
        "spin_polarized": False,
        "energy_unit": "eV",
        "dos_unit": "1/eV (normalized)",
        "curve_units": {
            "total": "1/eV (normalized density)",
            "occupied": "electrons/eV",
        },
        "energy_zero_requested": energy_zero,
        "energy_zero_resolved": ref_kind,
        "energy_reference_ev": ref_ev,
        "e_fermi_ev": ef_ev,
        "e_hoco_ev": hoco_ev,
        "gap_type": gap_type,
        "band_gap_ev": gap_ev,
        "direct_gap_ev": None,
        "vbm_ev": vbm_ev,
        "cbm_ev": cbm_ev,
        "broadening": {
            "source": "cp2kkit_builtin",
            "lineshape": lineshape,
            "fwhm_ev": fwhm_ev,
            "voigt_mixing": voigt_mixing if lineshape == "pseudo_voigt" else None,
        },
        "range_ev": [lo, hi],
        "points": points,
        "energy_ev": grid,
        "curves": {"total": y_total, "occupied": y_occ},
        "kinds": [],
        "warnings": [
            "Raw .dos file stores normalized density (integral=1, unit 1/eV) in 'total' and electron count per bin "
            "(integral=N_electrons, unit electrons/eV) in 'occupied'; gap estimate is limited by CP2K DELTA_E bin resolution."
        ],
    }


def _assemble_prebroadened_curves(
    parsed_files: list[dict[str, Any]],
    *,
    energy_zero: str = "auto",
    e_min_ev: float | None = None,
    e_max_ev: float | None = None,
    fermi_energy_ev: float | None = None,
) -> dict[str, Any]:
    """Assemble CP2K 2026.2 &CURVE pre-broadened DOS/PDOS files without double-broadening."""
    ref_file = parsed_files[0]
    ref_scale = HARTREE_TO_EV if ref_file["energy_unit"] == "hartree" else 1.0
    grid = [row[0] * ref_scale for row in ref_file["rows"]]
    if len(grid) < 2:
        raise ParseError("Pre-broadened CP2K curve file must contain at least 2 energy points", line=1)
    for pf in parsed_files[1:]:
        p_scale = HARTREE_TO_EV if pf["energy_unit"] == "hartree" else 1.0
        p_grid = [row[0] * p_scale for row in pf["rows"]]
        if len(p_grid) != len(grid) or any(not math.isclose(a, b, rel_tol=0.0, abs_tol=1e-4) for a, b in zip(grid, p_grid)):
            raise KitError("Pre-broadened CP2K curve files do not share a matching energy grid")

    warnings = [
        "Loaded pre-broadened CP2K 2026.2 &CURVE file(s) directly without re-broadening; "
        "discrete HOMO/LUMO gap requires raw .pdos or .bs eigenvalues."
    ]
    native_zero = (ref_file["curve_energy_zero"] or "unknown").strip()
    native_zero_low = native_zero.lower()
    ef_ev = fermi_energy_ev if fermi_energy_ev is not None else ref_file["e_fermi_ev"]
    hoco_ev = ref_file["e_hoco_ev"]
    shift_ev = 0.0
    resolved_zero = native_zero
    if energy_zero != "auto" or fermi_energy_ev is not None:
        if "absolute" in native_zero_low or native_zero_low == "none":
            shift_ev, resolved_zero = _resolve_ref(energy_zero, ef_ev, hoco_ev)
            grid = [e - shift_ev for e in grid]
        else:
            warnings.append(
                f"Pre-broadened curve was already energy-referenced by CP2K ({native_zero}); "
                "requested energy_zero/fermi_energy_ev shift was not applied a second time."
            )

    # Optional energy window slicing on pre-broadened curves
    keep_indices = list(range(len(grid)))
    if e_min_ev is not None or e_max_ev is not None:
        lo_cut = float(e_min_ev) if e_min_ev is not None else -math.inf
        hi_cut = float(e_max_ev) if e_max_ev is not None else math.inf
        keep_indices = [i for i, e in enumerate(grid) if lo_cut <= e <= hi_cut]
        if len(keep_indices) < 2:
            raise KitError("Fewer than 2 pre-broadened curve points fall inside the requested energy window")
        grid = [grid[i] for i in keep_indices]

    curves: dict[str, list[float]] = {}
    kinds: list[dict[str, Any]] = []
    spin_polarized = any(pf["spin"] != "restricted" for pf in parsed_files)
    n_pts = len(keep_indices)
    total_accum = [0.0] * n_pts
    has_pdos = ref_file["format"] == "pdos_curve"
    dos_curve_total_keys: list[str] = []

    for pf in parsed_files:
        p_scale = HARTREE_TO_EV if pf["energy_unit"] == "hartree" else 1.0
        cols = pf["columns"]
        rows_sliced = [pf["rows"][i] for i in keep_indices]
        if not has_pdos:
            # dos_curve: Energy, Density, Occupation
            suffix = f"_{pf['spin']}" if spin_polarized else ""
            tot_key = f"total{suffix}"
            occ_key = f"occupied{suffix}"
            if tot_key in curves:
                idx_s = 2
                while f"{tot_key}_{idx_s}" in curves:
                    idx_s += 1
                tot_key = f"{tot_key}_{idx_s}"
                occ_key = f"{occ_key}_{idx_s}"
            curves[tot_key] = [row[1] / p_scale for row in rows_sliced]
            dos_curve_total_keys.append(tot_key)
            if len(cols) >= 3:
                curves[occ_key] = [row[2] / p_scale for row in rows_sliced]
        else:
            kind = pf["kind"] or Path(pf["source"]["path"]).stem
            prefix = f"{kind}_{pf['spin']}" if spin_polarized else kind
            if f"{prefix}_total" in curves:
                idx_s = 2
                while f"{prefix}_{idx_s}_total" in curves:
                    idx_s += 1
                prefix = f"{prefix}_{idx_s}"
            shell_sums: dict[str, list[float]] = {}
            kind_total = [0.0] * n_pts
            has_total_col = len(cols) > 1 and cols[1].lower() == "total"
            start_orb = 2 if has_total_col else 1
            for row_idx, row in enumerate(rows_sliced):
                if has_total_col:
                    kind_total[row_idx] = row[1] / p_scale
                else:
                    kind_total[row_idx] = sum(row[start_orb:]) / p_scale
                total_accum[row_idx] += kind_total[row_idx]
            curves[f"{prefix}_total"] = kind_total
            for col_idx in range(start_orb, len(cols)):
                shell = _shell_of_orbital(cols[col_idx])
                if shell is None:
                    continue
                if shell not in shell_sums:
                    shell_sums[shell] = [0.0] * n_pts
                for row_idx, row in enumerate(rows_sliced):
                    shell_sums[shell][row_idx] += row[col_idx] / p_scale
            for shell, vals in shell_sums.items():
                curves[f"{prefix}_{shell}"] = vals
            kinds.append({
                "kind": kind,
                "spin": pf["spin"],
                "is_kpoint_pdos": pf["is_kpoint_pdos"],
                "raw_columns": cols[start_orb:],
                "shells": sorted(shell_sums),
            })

    if has_pdos:
        curves["total"] = total_accum
    elif "total" not in curves and dos_curve_total_keys:
        curves["total"] = [sum(curves[k][i] for k in dos_curve_total_keys) for i in range(n_pts)]

    return {
        "schema_version": SCHEMA_VERSION,
        "operation": "dos_analysis",
        "source_mode": ref_file["format"],
        "parser": {"name": "cp2kkit", "version": __version__},
        "software": "CP2K",
        "sources": [pf["source"] for pf in parsed_files],
        "spin_polarized": spin_polarized,
        "energy_unit": "eV",
        "dos_unit": "states/eV",
        "energy_zero_requested": energy_zero,
        "energy_zero_resolved": resolved_zero,
        "energy_reference_ev": shift_ev,
        "e_fermi_ev": ef_ev,
        "e_hoco_ev": hoco_ev,
        "gap_type": "unknown",
        "band_gap_ev": None,
        "direct_gap_ev": None,
        "vbm_ev": None,
        "cbm_ev": None,
        "broadening": {
            "source": "cp2k_native_curve",
            **(ref_file["curve_broadening"] or {}),
        },
        "range_ev": [grid[0], grid[-1]],
        "points": len(grid),
        "energy_ev": grid,
        "curves": curves,
        "kinds": kinds,
        "warnings": warnings,
    }


def _resolve_ref(energy_zero: str, ef_ev: float | None, hoco_ev: float | None) -> tuple[float, str]:
    if energy_zero == "absolute":
        return 0.0, "absolute"
    if energy_zero == "fermi":
        if ef_ev is None:
            raise KitError("energy_zero='fermi' requires E(Fermi) in the DOS/PDOS header or explicit --fermi-energy")
        return ef_ev, "fermi"
    if energy_zero == "hoco":
        if hoco_ev is None:
            raise KitError("energy_zero='hoco' requires occupied states or E(HOCO) in the DOS/PDOS file")
        return hoco_ev, "hoco"
    # auto
    if ef_ev is not None:
        return ef_ev, "fermi"
    if hoco_ev is not None:
        return hoco_ev, "hoco"
    return 0.0, "absolute"


def _broaden_discrete_pdos(
    parsed_files: list[dict[str, Any]],
    *,
    lineshape: str,
    fwhm_ev: float,
    voigt_mixing: float,
    energy_zero: str,
    e_min_ev: float | None,
    e_max_ev: float | None,
    points: int,
    occ_threshold: float,
    fermi_energy_ev: float | None,
) -> dict[str, Any]:
    warnings: list[str] = []
    # Check Fermi consistency across supplied files
    fermis = [pf["e_fermi_ev"] for pf in parsed_files if pf["e_fermi_ev"] is not None]
    if fermis and max(fermis) - min(fermis) > 1e-3:
        warnings.append(
            f"Supplied .pdos files report differing E(Fermi) values ({min(fermis):.4f} to {max(fermis):.4f} eV); "
            "using first observed value unless --fermi-energy overrides."
        )
    ef_ev = fermi_energy_ev if fermi_energy_ev is not None else (fermis[0] if fermis else None)

    spins = sorted({pf["spin"] for pf in parsed_files})
    spin_polarized = any(s in {"alpha", "beta"} for s in spins)

    # Extract MO eigenvalues & occupations per spin and verify matching MO tables within each spin channel
    vbm_ev: float | None = None
    cbm_ev: float | None = None
    all_raw_e: list[float] = []
    spin_ref_eigens: dict[str, list[float]] = {}
    for pf in parsed_files:
        scale = HARTREE_TO_EV if pf["energy_unit"] == "hartree" else 1.0
        file_eigens = [row[1] * scale for row in pf["rows"]]
        all_raw_e.extend(file_eigens)
        spin_key = pf["spin"]
        if spin_key not in spin_ref_eigens:
            spin_ref_eigens[spin_key] = file_eigens
            for row, e_ev in zip(pf["rows"], file_eigens):
                occ = row[2]
                if occ >= occ_threshold:
                    vbm_ev = e_ev if vbm_ev is None else max(vbm_ev, e_ev)
                else:
                    cbm_ev = e_ev if cbm_ev is None else min(cbm_ev, e_ev)
        else:
            ref_e = spin_ref_eigens[spin_key]
            if len(file_eigens) != len(ref_e) or any(
                not math.isclose(a, b, rel_tol=0.0, abs_tol=1e-3) for a, b in zip(file_eigens, ref_e)
            ):
                raise KitError(
                    f"Supplied .pdos files for spin {spin_key!r} do not share matching MO eigenvalue tables; "
                    "combine only .pdos files from the same CP2K calculation step"
                )

    hoco_vals = [pf["e_hoco_ev"] for pf in parsed_files if pf["e_hoco_ev"] is not None]
    hoco_ev = hoco_vals[0] if hoco_vals else vbm_ev
    ref_ev, ref_kind = _resolve_ref(energy_zero, ef_ev, hoco_ev)

    gap_ev: float | None = None
    gap_type = "unknown"
    if vbm_ev is not None and cbm_ev is not None:
        gap_ev = cbm_ev - vbm_ev
        gap_type = "metallic" if gap_ev <= 0.0 else "gapped"
    elif vbm_ev is not None and cbm_ev is None:
        gap_type = "no_unoccupied_states"
        warnings.append("No unoccupied orbitals found in .pdos file(s); set NLUMO > 0 or -1 in CP2K to include virtual states.")

    shifted_e = [e - ref_ev for e in all_raw_e]
    pad = max(1.0, 5.0 * fwhm_ev)
    lo = float(e_min_ev) if e_min_ev is not None else min(shifted_e) - pad
    hi = float(e_max_ev) if e_max_ev is not None else max(shifted_e) + pad
    if hi <= lo:
        raise KitError("Computed DOS energy range is empty; specify explicit e_min_ev and e_max_ev")
    step = (hi - lo) / (points - 1)
    grid = [lo + i * step for i in range(points)]
    cutoff = 6.0 * fwhm_ev if lineshape == "gaussian" else (hi - lo) + 10.0 * fwhm_ev

    curves: dict[str, list[float]] = {}
    kinds: list[dict[str, Any]] = []
    # Total DOS from unique spin eigenvalue lists (weight 1 per spin state, or 2 for RKS?
    # Convention: 1 state per MO per spin channel matches CP2K &CURVE per-MO projection sums).
    total_dos = [0.0] * points
    projected_sum = [0.0] * points
    counted_spins: set[str] = set()

    for pf in parsed_files:
        scale = HARTREE_TO_EV if pf["energy_unit"] == "hartree" else 1.0
        cols = pf["columns"]
        has_total_col = len(cols) > 3 and cols[3].lower() == "total"
        start_orb = 4 if has_total_col else 3
        kind = pf["kind"] or Path(pf["source"]["path"]).stem
        prefix = f"{kind}_{pf['spin']}" if spin_polarized else kind
        if f"{prefix}_total" in curves:
            # Disambiguate duplicate kind filenames deterministically
            suffix_idx = 2
            while f"{prefix}_{suffix_idx}_total" in curves:
                suffix_idx += 1
            prefix = f"{prefix}_{suffix_idx}"

        shell_map: dict[str, list[int]] = {}
        for col_idx in range(start_orb, len(cols)):
            sh = _shell_of_orbital(cols[col_idx])
            if sh is not None:
                shell_map.setdefault(sh, []).append(col_idx)

        y_kind = [0.0] * points
        y_shells = {sh: [0.0] * points for sh in shell_map}
        add_total = pf["spin"] not in counted_spins
        if add_total:
            counted_spins.add(pf["spin"])

        for row in pf["rows"]:
            e0 = row[1] * scale - ref_ev
            w_kind = row[3] if has_total_col else sum(row[start_orb:])
            sh_weights = {sh: sum(row[c] for c in idxs) for sh, idxs in shell_map.items()}
            i0 = max(0, int(math.floor((e0 - cutoff - lo) / step)))
            i1 = min(points - 1, int(math.ceil((e0 + cutoff - lo) / step)))
            for idx in range(i0, i1 + 1):
                kval = _kernel_value(grid[idx] - e0, lineshape, fwhm_ev, voigt_mixing)
                if add_total:
                    total_dos[idx] += kval
                y_kind[idx] += w_kind * kval
                projected_sum[idx] += w_kind * kval
                for sh, sw in sh_weights.items():
                    if sw != 0.0:
                        y_shells[sh][idx] += sw * kval

        curves[f"{prefix}_total"] = y_kind
        for sh in sorted(y_shells):
            curves[f"{prefix}_{sh}"] = y_shells[sh]
        kinds.append({
            "kind": kind,
            "spin": pf["spin"],
            "state_count": len(pf["rows"]),
            "raw_columns": cols[start_orb:],
            "shells": sorted(shell_map),
        })

    curves = {"total": total_dos, "projected_sum": projected_sum, **curves}
    return {
        "schema_version": SCHEMA_VERSION,
        "operation": "dos_analysis",
        "source_mode": "pdos_discrete",
        "parser": {"name": "cp2kkit", "version": __version__},
        "software": "CP2K",
        "sources": [pf["source"] for pf in parsed_files],
        "spin_polarized": spin_polarized,
        "energy_unit": "eV",
        "dos_unit": "states/eV",
        "energy_zero_requested": energy_zero,
        "energy_zero_resolved": ref_kind,
        "energy_reference_ev": ref_ev,
        "e_fermi_ev": ef_ev,
        "e_hoco_ev": hoco_ev,
        "gap_type": gap_type,
        "band_gap_ev": gap_ev,
        "direct_gap_ev": None,
        "vbm_ev": vbm_ev,
        "cbm_ev": cbm_ev,
        "broadening": {
            "source": "cp2kkit_builtin",
            "lineshape": lineshape,
            "fwhm_ev": fwhm_ev,
            "voigt_mixing": voigt_mixing if lineshape == "pseudo_voigt" else None,
        },
        "range_ev": [lo, hi],
        "points": points,
        "energy_ev": grid,
        "curves": curves,
        "kinds": kinds,
        "warnings": warnings,
    }


def analyze_dos(
    paths: list[str | Path] | tuple[str | Path, ...],
    *,
    lineshape: str = "gaussian",
    fwhm_ev: float = 0.1,
    voigt_mixing: float = 0.5,
    energy_zero: str = "auto",
    e_min_ev: float | None = None,
    e_max_ev: float | None = None,
    points: int = 1001,
    occ_threshold: float = 0.5,
    fermi_energy_ev: float | None = None,
) -> dict[str, Any]:
    items = [read_text(p) for p in paths]
    return analyze_dos_texts(
        items,
        lineshape=lineshape,
        fwhm_ev=fwhm_ev,
        voigt_mixing=voigt_mixing,
        energy_zero=energy_zero,
        e_min_ev=e_min_ev,
        e_max_ev=e_max_ev,
        points=points,
        occ_threshold=occ_threshold,
        fermi_energy_ev=fermi_energy_ev,
    )


def export_dos_spectrum(
    output_path: str | Path,
    report: dict[str, Any],
    *,
    plot_png: bool = False,
) -> list[Path]:
    """Exclusively export DOS/PDOS CSV + JSON sidecar, plus optional Matplotlib PNG."""
    target = Path(output_path)
    want_png = plot_png or target.suffix.lower() == ".png"
    if want_png:
        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
        except ImportError as exc:
            raise MissingDependency(
                "Matplotlib is required for DOS/PDOS PNG plotting; install cp2kkit[plot] or export CSV/JSON instead"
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

    curve_names = list(report["curves"].keys())
    written: list[Path] = []
    with ExitStack() as stack:
        csv_handle = stack.enter_context(new_file(csv_path))
        writer = csv.writer(csv_handle, lineterminator="\n")
        writer.writerow(["energy_ev", *curve_names])
        for idx, e_val in enumerate(report["energy_ev"]):
            writer.writerow([f"{e_val:.8f}", *(f"{report['curves'][name][idx]:.10g}" for name in curve_names)])
        written.append(csv_path.resolve())

        meta = {k: v for k, v in report.items() if k not in {"energy_ev", "curves"}}
        meta["curve_columns"] = curve_names
        meta["csv_path"] = str(csv_path.resolve())
        if png_path is not None:
            meta["png_path"] = str(png_path.resolve())
        json_handle = stack.enter_context(new_file(json_path))
        json_handle.write(json_text(meta))
        written.append(json_path.resolve())

        if png_path is not None:
            fig, ax = plt.subplots(figsize=(8.0, 4.8), dpi=150)
            try:
                xs = report["energy_ev"]
                if "total" in report["curves"]:
                    ax.plot(xs, report["curves"]["total"], color="#111111", linewidth=1.6, label="Total DOS")
                palette = ("#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e", "#8c564b", "#17becf")
                plotted = 0
                ax2 = None
                for name in curve_names:
                    if name in {"total", "projected_sum"}:
                        continue
                    if report.get("source_mode") == "dos_raw" and name == "occupied":
                        ax2 = ax.twinx()
                        ax2.plot(xs, report["curves"][name], color="#1f77b4", linestyle="--", linewidth=1.2, label="Occupied (electrons/eV)")
                        ax2.set_ylim(bottom=0.0)
                        ax2.set_ylabel("Occupied DOS (electrons/eV)", color="#1f77b4")
                        continue
                    if len(curve_names) > 10 and not name.endswith("_total"):
                        continue
                    ax.plot(xs, report["curves"][name], color=palette[plotted % len(palette)], linewidth=1.1, label=name)
                    plotted += 1
                if report["energy_zero_resolved"] not in {"absolute", "unknown"}:
                    ax.axvline(0.0, color="#555555", linewidth=0.9, linestyle="--")
                ax.set_xlim(report["range_ev"][0], report["range_ev"][1])
                ax.set_ylim(bottom=0.0)
                ax.set_xlabel(f"Energy ({report['energy_unit']}, zero={report['energy_zero_resolved']})")
                ax.set_ylabel(f"DOS ({report['dos_unit']})")
                title = f"Electronic DOS ({Path(report['sources'][0]['path']).name})"
                if report["band_gap_ev"] is not None:
                    title += f" | gap = {report['band_gap_ev']:.3f} eV"
                ax.set_title(title)
                handles, labels = ax.get_legend_handles_labels()
                if ax2 is not None:
                    h2, l2 = ax2.get_legend_handles_labels()
                    handles += h2
                    labels += l2
                ax.legend(handles, labels, frameon=False, fontsize=8)
                ax.grid(True, linestyle=":", alpha=0.35)
                fig.tight_layout()
                png_handle = stack.enter_context(new_file(png_path, binary=True))
                fig.savefig(png_handle, format="png")
            finally:
                plt.close(fig)
            written.insert(0, png_path.resolve())

    return written
