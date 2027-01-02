"""Read-only CP2K .bs band-structure parser, VBM/CBM/gap extractor, and optional PNG plotter.

Pure standard-library core parser and CSV/JSON exporter (schema_version 0.1.0);
Matplotlib PNG plotting is optional (exit code 6 when absent). Verified against
CP2K 2026.2 (git:c92cc08) FORCE_EVAL/DFT/PRINT/BAND_STRUCTURE output format.
"""

from __future__ import annotations

import csv
import math
import os
import re
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import __version__
from .cube import HARTREE_TO_EV
from .errors import KitError, MissingDependency, OutputExists, ParseError
from .io import json_text, new_file, read_text
from .models import SCHEMA_VERSION

BAND_ENERGY_ZEROS = ("auto", "vbm", "fermi", "absolute")

_SET_HEADER_RE = re.compile(
    r"^\s*#\s*Set\s+(\d+)\s*:\s*(\d+)\s+special\s+points?,\s*(\d+)\s+k-points?,\s*(\d+)\s+bands?\b",
    re.I,
)
_SPECIAL_POINT_RE = re.compile(
    r"^\s*#\s*Special\s+point\s+(\d+)\s+([+-]?\S+)\s+([+-]?\S+)\s+([+-]?\S+)(?:\s+(\S+))?\s*$",
    re.I,
)
_POINT_HEADER_RE = re.compile(
    r"^\s*#\s*Point\s+(\d+)\s+Spin\s+(\d+)\s*:\s*([+-]?\S+)\s+([+-]?\S+)\s+([+-]?\S+)\s+([+-]?\S+)\s*$",
    re.I,
)
_BAND_COL_HEADER_RE = re.compile(r"^\s*#\s*Band\s+Energy\s*\[([^\]]+)\]\s+Occupation\b", re.I)


def _finite_float(token: str, *, line: int, label: str) -> float:
    try:
        value = float(token.replace("D", "E").replace("d", "e"))
    except ValueError as exc:
        raise ParseError(f"Malformed {label} {token!r} at line {line}", line=line) from exc
    if not math.isfinite(value):
        raise ParseError(f"Non-finite {label} {token!r} at line {line}", line=line)
    return value


def _reciprocal_vectors(cell_angstrom: list[list[float]] | tuple[tuple[float, float, float], ...]) -> tuple[tuple[float, float, float], ...]:
    """Compute reciprocal lattice vectors b_i = 2*pi*(a_j x a_k)/V [angstrom^-1]."""
    a1, a2, a3 = cell_angstrom
    c23 = (a2[1] * a3[2] - a2[2] * a3[1], a2[2] * a3[0] - a2[0] * a3[2], a2[0] * a3[1] - a2[1] * a3[0])
    c31 = (a3[1] * a1[2] - a3[2] * a1[1], a3[2] * a1[0] - a3[0] * a1[2], a3[0] * a1[1] - a3[1] * a1[0])
    c12 = (a1[1] * a2[2] - a1[2] * a2[1], a1[2] * a2[0] - a1[0] * a2[2], a1[0] * a2[1] - a1[1] * a2[0])
    vol = a1[0] * c23[0] + a1[1] * c23[1] + a1[2] * c23[2]
    if not math.isfinite(vol) or abs(vol) < 1e-12:
        raise KitError("Singular or degenerate cell matrix for reciprocal k-path metric")
    scale = 2.0 * math.pi / vol
    return (
        (c23[0] * scale, c23[1] * scale, c23[2] * scale),
        (c31[0] * scale, c31[1] * scale, c31[2] * scale),
        (c12[0] * scale, c12[1] * scale, c12[2] * scale),
    )


def _k_to_cart(k: tuple[float, float, float], bvecs: tuple[tuple[float, float, float], ...] | None) -> tuple[float, float, float]:
    if bvecs is None:
        return k
    return (
        k[0] * bvecs[0][0] + k[1] * bvecs[1][0] + k[2] * bvecs[2][0],
        k[0] * bvecs[0][1] + k[1] * bvecs[1][1] + k[2] * bvecs[2][1],
        k[0] * bvecs[0][2] + k[1] * bvecs[1][2] + k[2] * bvecs[2][2],
    )


@dataclass(frozen=True)
class BandPoint:
    set_id: int
    point_index: int
    spin: int
    k: tuple[float, float, float]
    weight: float
    energies_ev: tuple[float, ...]
    occupations: tuple[float, ...]
    line: int


@dataclass(frozen=True)
class BandSet:
    set_id: int
    declared_special_points: int
    declared_kpoints: int
    declared_bands: int
    special_points: tuple[dict[str, Any], ...]
    points: tuple[BandPoint, ...]
    line: int


def parse_band_structure_text(
    text: str,
    provenance: dict[str, Any],
    *,
    cell_angstrom: list[list[float]] | tuple[tuple[float, float, float], ...] | None = None,
    occ_threshold: float = 0.5,
    energy_zero: str = "auto",
    fermi_energy_ev: float | None = None,
    fermi_source: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Parse CP2K .bs text and compute VBM, CBM, direct/indirect band gaps, and k-path distances."""
    energy_zero_norm = energy_zero.strip().lower()
    if energy_zero_norm not in BAND_ENERGY_ZEROS:
        raise KitError(f"energy_zero must be one of {', '.join(BAND_ENERGY_ZEROS)}")
    if type(occ_threshold) not in (int, float) or not math.isfinite(float(occ_threshold)) or not 0.0 < float(occ_threshold) < 2.0:
        raise KitError("occ_threshold must be a finite number in (0, 2)")
    if fermi_energy_ev is not None:
        if type(fermi_energy_ev) not in (int, float) or not math.isfinite(float(fermi_energy_ev)):
            raise KitError("fermi_energy_ev must be finite")
        fermi_energy_ev = float(fermi_energy_ev)

    bvecs = _reciprocal_vectors(cell_angstrom) if cell_angstrom is not None else None
    lines = text.splitlines()
    sets: list[BandSet] = []
    cur_set_meta: tuple[int, int, int, int, int] | None = None
    cur_specials: list[dict[str, Any]] = []
    cur_points: list[BandPoint] = []
    cur_point_meta: tuple[int, int, tuple[float, float, float], float, int] | None = None
    cur_energies: list[float] = []
    cur_occs: list[float] = []
    energy_unit_scale = 1.0
    observed_unit: str | None = None
    warnings: list[str] = []

    def flush_point() -> None:
        nonlocal cur_point_meta, cur_energies, cur_occs
        if cur_point_meta is None:
            return
        pt_idx, spin, kvec, weight, ln = cur_point_meta
        if not cur_energies:
            raise ParseError(f"Band-structure point {pt_idx} (spin {spin}) at line {ln} has no band rows", line=ln)
        cur_points.append(
            BandPoint(
                set_id=cur_set_meta[0],
                point_index=pt_idx,
                spin=spin,
                k=kvec,
                weight=weight,
                energies_ev=tuple(cur_energies),
                occupations=tuple(cur_occs),
                line=ln,
            )
        )
        cur_point_meta = None
        cur_energies = []
        cur_occs = []

    def flush_set() -> None:
        nonlocal cur_set_meta, cur_specials, cur_points
        flush_point()
        if cur_set_meta is None:
            return
        set_id, n_sp, n_kp, n_bands, ln = cur_set_meta
        if not cur_points:
            raise ParseError(f"Band-structure Set {set_id} at line {ln} contains no k-point blocks", line=ln)
        sets.append(
            BandSet(
                set_id=set_id,
                declared_special_points=n_sp,
                declared_kpoints=n_kp,
                declared_bands=n_bands,
                special_points=tuple(cur_specials),
                points=tuple(cur_points),
                line=ln,
            )
        )
        cur_set_meta = None
        cur_specials = []
        cur_points = []

    for line_no, raw_line in enumerate(lines, 1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            m_set = _SET_HEADER_RE.match(raw_line)
            if m_set:
                flush_set()
                cur_set_meta = (int(m_set[1]), int(m_set[2]), int(m_set[3]), int(m_set[4]), line_no)
                continue
            m_sp = _SPECIAL_POINT_RE.match(raw_line)
            if m_sp:
                if cur_set_meta is None:
                    raise ParseError(f"Special point outside any Set at line {line_no}", line=line_no)
                cur_specials.append({
                    "index": int(m_sp[1]),
                    "k": [
                        _finite_float(m_sp[2], line=line_no, label="special-point kx"),
                        _finite_float(m_sp[3], line=line_no, label="special-point ky"),
                        _finite_float(m_sp[4], line=line_no, label="special-point kz"),
                    ],
                    "label": m_sp[5] or f"P{m_sp[1]}",
                    "line": line_no,
                })
                continue
            m_pt = _POINT_HEADER_RE.match(raw_line)
            if m_pt:
                if cur_set_meta is None:
                    raise ParseError(f"K-point header outside any Set at line {line_no}", line=line_no)
                flush_point()
                kvec = (
                    _finite_float(m_pt[3], line=line_no, label="kx"),
                    _finite_float(m_pt[4], line=line_no, label="ky"),
                    _finite_float(m_pt[5], line=line_no, label="kz"),
                )
                weight = _finite_float(m_pt[6], line=line_no, label="k-point weight")
                cur_point_meta = (int(m_pt[1]), int(m_pt[2]), kvec, weight, line_no)
                continue
            m_col = _BAND_COL_HEADER_RE.match(raw_line)
            if m_col:
                unit_lbl = m_col[1].strip().lower()
                if unit_lbl in {"ev"}:
                    energy_unit_scale = 1.0
                    observed_unit = "eV"
                elif unit_lbl in {"a.u.", "au", "hartree"}:
                    energy_unit_scale = HARTREE_TO_EV
                    observed_unit = "hartree"
                else:
                    raise ParseError(f"Unsupported band energy unit [{m_col[1]}] at line {line_no}", line=line_no)
                continue
            continue

        if cur_point_meta is None:
            raise ParseError(f"Unexpected band data outside k-point block at line {line_no}", line=line_no)
        parts = stripped.split()
        if len(parts) < 3:
            raise ParseError(f"Expected 3 columns (Band Energy Occupation) at line {line_no}", line=line_no)
        try:
            band_idx = int(parts[0])
        except ValueError as exc:
            raise ParseError(f"Invalid band index {parts[0]!r} at line {line_no}", line=line_no) from exc
        if band_idx != len(cur_energies) + 1:
            raise ParseError(
                f"Non-sequential band index {band_idx} (expected {len(cur_energies) + 1}) at line {line_no}",
                line=line_no,
            )
        energy_ev = _finite_float(parts[1], line=line_no, label="band energy") * energy_unit_scale
        occ = _finite_float(parts[2], line=line_no, label="band occupation")
        cur_energies.append(energy_ev)
        cur_occs.append(occ)

    flush_set()
    if not sets:
        raise ParseError("No recognizable CP2K band-structure '# Set' blocks found", line=1)

    for bs in sets:
        if not bs.points:
            raise ParseError(f"Band structure set {bs.set_id} contains no k-points", line=1)
        for pt in bs.points:
            if not pt.energies_ev:
                raise ParseError(
                    f"Band structure set {bs.set_id} k-point {pt.point_index} contains no band eigenvalues",
                    line=1,
                )

    spins = sorted({pt.spin for bs in sets for pt in bs.points})
    if any(s not in {1, 2} for s in spins):
        raise ParseError(f"Unexpected spin channel index in band structure: {spins}")
    is_spin_polarized = len(spins) > 1 or 2 in spins
    # For RKS, max occupation is 2.0; for UKS, max occupation is 1.0.
    # occ_threshold=0.5 naturally separates occupied (>0.5 for RKS/UKS) from unoccupied (<=0.5)
    # while detecting fractional/metallic states.
    max_occ_observed = max(occ for bs in sets for pt in bs.points for occ in pt.occupations)

    # Validate declared counts and build k-path coordinates
    set_reports: list[dict[str, Any]] = []
    cumulative_s = 0.0
    ticks: list[dict[str, Any]] = []
    all_points_with_s: list[dict[str, Any]] = []

    for bs in sets:
        by_spin: dict[int, list[BandPoint]] = {s: [] for s in spins}
        for pt in bs.points:
            by_spin[pt.spin].append(pt)
            if len(pt.energies_ev) != bs.declared_bands:
                warnings.append(
                    f"Set {bs.set_id} Point {pt.point_index} Spin {pt.spin} has {len(pt.energies_ev)} bands "
                    f"(header declared {bs.declared_bands})."
                )
        for s in spins:
            if len(by_spin[s]) != bs.declared_kpoints:
                warnings.append(
                    f"Set {bs.set_id} Spin {s} has {len(by_spin[s])} k-points (header declared {bs.declared_kpoints})."
                )
        ref_points = by_spin[spins[0]]
        k_distances: list[float] = []
        prev_cart: tuple[float, float, float] | None = None
        for idx_in_set, pt in enumerate(ref_points):
            cart = _k_to_cart(pt.k, bvecs)
            if idx_in_set == 0:
                k_distances.append(cumulative_s)
            else:
                assert prev_cart is not None
                cumulative_s += math.dist(prev_cart, cart)
                k_distances.append(cumulative_s)
            prev_cart = cart

        # Map special points onto exact matching k-points along this segment
        sp_match_start = 0
        for sp in bs.special_points:
            spk = tuple(sp["k"])
            matched_idx = None
            for idx_in_set in range(sp_match_start, len(ref_points)):
                if all(math.isclose(ref_points[idx_in_set].k[j], spk[j], abs_tol=1e-5) for j in range(3)):
                    matched_idx = idx_in_set
                    sp_match_start = idx_in_set + 1
                    break
            if matched_idx is not None:
                ticks.append({
                    "set_id": bs.set_id,
                    "point_index": ref_points[matched_idx].point_index,
                    "distance": k_distances[matched_idx],
                    "label": sp["label"],
                    "k": list(spk),
                })

        for s in spins:
            for idx_in_set, pt in enumerate(by_spin[s]):
                dist = k_distances[idx_in_set] if idx_in_set < len(k_distances) else cumulative_s
                all_points_with_s.append({
                    "set_id": bs.set_id,
                    "point_index": pt.point_index,
                    "spin": pt.spin,
                    "k": list(pt.k),
                    "weight": pt.weight,
                    "distance": dist,
                    "energies_ev": list(pt.energies_ev),
                    "occupations": list(pt.occupations),
                })

        set_reports.append({
            "set_id": bs.set_id,
            "declared_special_points": bs.declared_special_points,
            "declared_kpoints": bs.declared_kpoints,
            "declared_bands": bs.declared_bands,
            "special_points": list(bs.special_points),
            "observed_kpoints_per_spin": {str(s): len(by_spin[s]) for s in spins},
        })

    # Compute per-spin VBM, CBM, indirect and direct gaps
    def analyze_spin(spin_id: int) -> dict[str, Any]:
        pts = [p for p in all_points_with_s if p["spin"] == spin_id]
        vbm = None
        cbm = None
        best_direct = None
        fractional_states = 0
        band_has_occ: set[int] = set()
        band_has_unocc: set[int] = set()
        max_full = 1.0 if is_spin_polarized else 2.0

        for pt in pts:
            occ_list = pt["occupations"]
            ene_list = pt["energies_ev"]
            pt_vbm = None
            pt_cbm = None
            for b_idx, (e_val, occ_val) in enumerate(zip(ene_list, occ_list), 1):
                if 1e-3 < occ_val < max_full - 1e-3:
                    fractional_states += 1
                if occ_val >= occ_threshold:
                    band_has_occ.add(b_idx)
                    if pt_vbm is None or e_val > pt_vbm["energy_ev"]:
                        pt_vbm = {
                            "energy_ev": e_val,
                            "band": b_idx,
                            "set_id": pt["set_id"],
                            "point_index": pt["point_index"],
                            "k": list(pt["k"]),
                            "distance": pt["distance"],
                            "occupation": occ_val,
                            "spin": spin_id,
                        }
                else:
                    band_has_unocc.add(b_idx)
                    if pt_cbm is None or e_val < pt_cbm["energy_ev"]:
                        pt_cbm = {
                            "energy_ev": e_val,
                            "band": b_idx,
                            "set_id": pt["set_id"],
                            "point_index": pt["point_index"],
                            "k": list(pt["k"]),
                            "distance": pt["distance"],
                            "occupation": occ_val,
                            "spin": spin_id,
                        }
            if pt_vbm is not None and (vbm is None or pt_vbm["energy_ev"] > vbm["energy_ev"]):
                vbm = pt_vbm
            if pt_cbm is not None and (cbm is None or pt_cbm["energy_ev"] < cbm["energy_ev"]):
                cbm = pt_cbm
            if pt_vbm is not None and pt_cbm is not None:
                d_gap = pt_cbm["energy_ev"] - pt_vbm["energy_ev"]
                if best_direct is None or d_gap < best_direct["gap_ev"]:
                    best_direct = {
                        "gap_ev": d_gap,
                        "set_id": pt["set_id"],
                        "point_index": pt["point_index"],
                        "k": list(pt["k"]),
                        "distance": pt["distance"],
                        "vbm_band": pt_vbm["band"],
                        "cbm_band": pt_cbm["band"],
                        "vbm_energy_ev": pt_vbm["energy_ev"],
                        "cbm_energy_ev": pt_cbm["energy_ev"],
                        "spin": spin_id,
                    }

        crossed_bands = sorted(band_has_occ & band_has_unocc)
        indirect_gap = None
        gap_type = "unknown"
        if crossed_bands:
            gap_type = "metallic"
            indirect_gap = 0.0
        elif vbm is not None and cbm is not None:
            indirect_gap = cbm["energy_ev"] - vbm["energy_ev"]
            if indirect_gap <= 0.0:
                gap_type = "metallic"
            elif all(math.isclose(vbm["k"][j], cbm["k"][j], abs_tol=1e-5) for j in range(3)):
                gap_type = "direct"
            else:
                gap_type = "indirect"
        elif vbm is not None and cbm is None:
            gap_type = "no_unoccupied_bands"

        return {
            "spin": spin_id,
            "vbm": vbm,
            "cbm": cbm,
            "indirect_gap_ev": indirect_gap,
            "direct_gap": best_direct,
            "gap_type": gap_type,
            "crossed_bands": crossed_bands,
            "fractional_occupation_count": fractional_states,
        }

    spin_summaries = [analyze_spin(s) for s in spins]
    valid_vbms = [s["vbm"] for s in spin_summaries if s["vbm"] is not None]
    valid_cbms = [s["cbm"] for s in spin_summaries if s["cbm"] is not None]
    overall_vbm = max(valid_vbms, key=lambda x: x["energy_ev"]) if valid_vbms else None
    overall_cbm = min(valid_cbms, key=lambda x: x["energy_ev"]) if valid_cbms else None
    valid_directs = [s["direct_gap"] for s in spin_summaries if s["direct_gap"] is not None]
    overall_direct = min(valid_directs, key=lambda x: x["gap_ev"]) if valid_directs else None

    overall_indirect_gap = None
    overall_gap_type = "unknown"
    if any(s["gap_type"] == "metallic" for s in spin_summaries):
        overall_gap_type = "metallic"
        overall_indirect_gap = 0.0
    elif overall_vbm is not None and overall_cbm is not None:
        overall_indirect_gap = overall_cbm["energy_ev"] - overall_vbm["energy_ev"]
        if overall_indirect_gap <= 0.0:
            overall_gap_type = "metallic"
        elif all(math.isclose(overall_vbm["k"][j], overall_cbm["k"][j], abs_tol=1e-5) for j in range(3)):
            overall_gap_type = "direct"
        else:
            overall_gap_type = "indirect"
    elif overall_vbm is not None and overall_cbm is None:
        overall_gap_type = "no_unoccupied_bands"
        warnings.append(
            "No unoccupied bands found in .bs file; set --band-added-mos in CP2K to compute conduction bands and band gap."
        )

    # Resolve energy reference shift
    if energy_zero_norm == "absolute":
        ref_ev = 0.0
        ref_kind = "absolute"
    elif energy_zero_norm == "fermi":
        if fermi_energy_ev is None:
            raise KitError("energy_zero='fermi' requires an explicit fermi_energy_ev or CP2K output file with Fermi energy")
        ref_ev = fermi_energy_ev
        ref_kind = "fermi"
    elif energy_zero_norm == "vbm":
        if overall_vbm is None:
            raise KitError("energy_zero='vbm' requires at least one occupied band")
        ref_ev = overall_vbm["energy_ev"]
        ref_kind = "vbm"
    else:  # auto
        if fermi_energy_ev is not None and overall_gap_type == "metallic":
            ref_ev = fermi_energy_ev
            ref_kind = "fermi"
        elif overall_vbm is not None:
            ref_ev = overall_vbm["energy_ev"]
            ref_kind = "vbm"
        elif fermi_energy_ev is not None:
            ref_ev = fermi_energy_ev
            ref_kind = "fermi"
        else:
            ref_ev = 0.0
            ref_kind = "absolute"

    if any(s["fractional_occupation_count"] > 0 for s in spin_summaries):
        warnings.append(
            "Fractional occupations observed along the band path; VBM/CBM classification uses explicit "
            f"occ_threshold={occ_threshold:g} and may indicate metallic or smeared states."
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "operation": "band_structure",
        "parser": {"name": "cp2kkit", "version": __version__},
        "software": "CP2K",
        "source": dict(provenance),
        "observed_energy_unit": observed_unit or "eV",
        "energy_unit": "eV",
        "k_distance_unit": "angstrom^-1" if bvecs is not None else "b_vector_fractional",
        "k_distance_convention": (
            "Cartesian reciprocal distance using 2*pi*(a_j x a_k)/V from supplied cell"
            if bvecs is not None
            else "Euclidean distance in fractional B_VECTOR coordinates (supply --structure for true reciprocal angstrom^-1 metric)"
        ),
        "spin_polarized": is_spin_polarized,
        "spins": spins,
        "max_occupation_observed": max_occ_observed,
        "occ_threshold": float(occ_threshold),
        "energy_zero_requested": energy_zero_norm,
        "energy_zero_resolved": ref_kind,
        "energy_reference_ev": ref_ev,
        "fermi_energy_ev": fermi_energy_ev,
        "fermi_source": fermi_source,
        "set_count": len(sets),
        "total_kpoints_per_spin": max(sum(1 for pt in all_points_with_s if pt["spin"] == s) for s in spins),
        "band_count": max(len(pt["energies_ev"]) for pt in all_points_with_s),
        "gap_type": overall_gap_type,
        "indirect_gap_ev": overall_indirect_gap,
        "direct_gap_ev": overall_direct["gap_ev"] if overall_direct is not None else None,
        "vbm": overall_vbm,
        "cbm": overall_cbm,
        "direct_gap": overall_direct,
        "spin_summaries": spin_summaries,
        "sets": set_reports,
        "ticks": ticks,
        "points": all_points_with_s,
        "warnings": warnings,
    }


def parse_band_structure(
    path: str | Path,
    *,
    cell_angstrom: list[list[float]] | tuple[tuple[float, float, float], ...] | None = None,
    occ_threshold: float = 0.5,
    energy_zero: str = "auto",
    fermi_energy_ev: float | None = None,
    fermi_source: dict[str, Any] | None = None,
) -> dict[str, Any]:
    text, provenance = read_text(path)
    return parse_band_structure_text(
        text,
        provenance,
        cell_angstrom=cell_angstrom,
        occ_threshold=occ_threshold,
        energy_zero=energy_zero,
        fermi_energy_ev=fermi_energy_ev,
        fermi_source=fermi_source,
    )


def export_band_structure(
    output_path: str | Path,
    report: dict[str, Any],
    *,
    plot_png: bool = False,
    e_min_ev: float | None = None,
    e_max_ev: float | None = None,
) -> list[Path]:
    """Exclusively export band structure CSV + JSON sidecar, plus optional Matplotlib PNG."""
    if e_min_ev is not None and e_max_ev is not None and e_max_ev <= e_min_ev:
        raise KitError("e_max_ev must be greater than e_min_ev")
    target = Path(output_path)
    want_png = plot_png or target.suffix.lower() == ".png"
    if want_png:
        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
        except ImportError as exc:
            raise MissingDependency(
                "Matplotlib is required for band-structure PNG plotting; install cp2kkit[plot] or export CSV/JSON instead"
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

    ref_ev = report["energy_reference_ev"]
    written: list[Path] = []

    with ExitStack() as stack:
        csv_handle = stack.enter_context(new_file(csv_path))
        writer = csv.writer(csv_handle, lineterminator="\n")
        writer.writerow([
            "set_id",
            "point_index",
            "spin",
            "k_distance",
            "kx",
            "ky",
            "kz",
            "band",
            "energy_ev",
            "energy_shifted_ev",
            "occupation",
        ])
        for pt in report["points"]:
            for b_idx, (e_val, occ_val) in enumerate(zip(pt["energies_ev"], pt["occupations"]), 1):
                writer.writerow([
                    pt["set_id"],
                    pt["point_index"],
                    pt["spin"],
                    f"{pt['distance']:.8f}",
                    f"{pt['k'][0]:.8f}",
                    f"{pt['k'][1]:.8f}",
                    f"{pt['k'][2]:.8f}",
                    b_idx,
                    f"{e_val:.8f}",
                    f"{e_val - ref_ev:.8f}",
                    f"{occ_val:.8f}",
                ])
        written.append(csv_path.resolve())

        meta = {k: v for k, v in report.items() if k != "points"}
        meta["csv_path"] = str(csv_path.resolve())
        if png_path is not None:
            meta["png_path"] = str(png_path.resolve())
        json_handle = stack.enter_context(new_file(json_path))
        json_handle.write(json_text(meta))
        written.append(json_path.resolve())

        if png_path is not None:
            fig, ax = plt.subplots(figsize=(7.5, 5.2), dpi=150)
            try:
                spin_colors = {1: "#1f4e79", 2: "#b8332a"}
                spin_styles = {1: "-", 2: "--"}
                for spin_id in report["spins"]:
                    for s_info in report["sets"]:
                        seg_pts = [p for p in report["points"] if p["spin"] == spin_id and p["set_id"] == s_info["set_id"]]
                        if not seg_pts:
                            continue
                        xs = [p["distance"] for p in seg_pts]
                        nbands = min(len(p["energies_ev"]) for p in seg_pts)
                        for b_idx in range(nbands):
                            ys = [p["energies_ev"][b_idx] - ref_ev for p in seg_pts]
                            lbl = f"Spin {spin_id}" if (b_idx == 0 and s_info["set_id"] == report["sets"][0]["set_id"] and report["spin_polarized"]) else None
                            ax.plot(xs, ys, color=spin_colors.get(spin_id, "#1f4e79"), linestyle=spin_styles.get(spin_id, "-"), linewidth=1.1, label=lbl)

                # High-symmetry vertical lines & tick labels (collapse adjacent identical distances)
                tick_pos: list[float] = []
                tick_lbl: list[str] = []
                for tk in report["ticks"]:
                    pos = tk["distance"]
                    lbl = "Γ" if tk["label"].upper() in {"GAMMA", "G"} else tk["label"]
                    if tick_pos and math.isclose(tick_pos[-1], pos, abs_tol=1e-7):
                        if tick_lbl[-1] != lbl:
                            tick_lbl[-1] = f"{tick_lbl[-1]}|{lbl}"
                    else:
                        tick_pos.append(pos)
                        tick_lbl.append(lbl)
                for pos in tick_pos:
                    ax.axvline(pos, color="#888888", linewidth=0.7, linestyle=":")
                if tick_pos:
                    ax.set_xticks(tick_pos)
                    ax.set_xticklabels(tick_lbl)
                if report["energy_zero_resolved"] in {"vbm", "fermi"}:
                    ax.axhline(0.0, color="#444444", linewidth=0.8, linestyle="--")
                if e_min_ev is not None or e_max_ev is not None:
                    ax.set_ylim(e_min_ev, e_max_ev)
                if tick_pos:
                    ax.set_xlim(tick_pos[0], tick_pos[-1])
                zero_label = {
                    "vbm": "E - E_VBM (eV)",
                    "fermi": "E - E_F (eV)",
                    "absolute": "Energy (eV)",
                }.get(report["energy_zero_resolved"], "Energy (eV)")
                ax.set_ylabel(zero_label)
                ax.set_xlabel(f"k-path ({report['k_distance_unit']})")
                title = f"Band Structure ({Path(report['source']['path']).name})"
                if report["indirect_gap_ev"] is not None:
                    title += f" | {report['gap_type']} gap = {report['indirect_gap_ev']:.3f} eV"
                ax.set_title(title)
                if report["spin_polarized"]:
                    ax.legend(frameon=False)
                fig.tight_layout()
                png_handle = stack.enter_context(new_file(png_path, binary=True))
                fig.savefig(png_handle, format="png")
            finally:
                plt.close(fig)
            written.insert(0, png_path.resolve())

    return written
