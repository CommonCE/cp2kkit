"""Bounded CP2K 2026.2 surface centering (213), dipole correction (920), and work-function prep (612).

Pure standard-library subdomain module shared by inputgen, CLI, TUI, and Agent.
Keywords and cell orthogonality gates were checked against CP2K 2026.2 (git:c92cc08)
sources (input_cp2k_dft.F, input_cp2k_subsys.F, surface_dipole.F,
topology_coordinate_util.F). Default settings preserve 0.6.1 generated inputs
byte-for-byte. No CP2K execution is performed.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .errors import KitError

CENTER_MODES = ("off", "cp2k", "slab-x", "slab-y", "slab-z")
DIPOLE_DIRECTIONS = ("X", "Y", "Z")
WORK_FUNCTION_AXES = ("x", "y", "z")

SURFACE_FIELDS = (
    "center_coordinates",
    "center_point",
    "surface_dipole_correction",
    "surf_dip_dir",
    "surf_dip_pos",
    "surf_dip_switch",
    "work_function",
    "work_function_axis",
)

_AXIS_INDEX = {"X": 0, "Y": 1, "Z": 2}


@dataclass(frozen=True)
class SurfaceConfig:
    """Validated centering, surface-dipole correction, and work-function prep plan."""

    center_mode: str = "off"
    center_point_angstrom: tuple[float, float, float] | None = None
    slab_shift_angstrom: tuple[float, float, float] | None = None
    surface_dipole_correction: bool = False
    surf_dip_dir: str = "Z"
    surf_dip_pos_angstrom: float | None = None
    surf_dip_switch: bool = False
    work_function: bool = False
    work_function_axis: str = "z"


def _require_bool(value: Any, name: str) -> bool:
    if type(value) is not bool:
        raise KitError(f"{name} must be Boolean")
    return value


def _check_axis_orthogonal(cell: list[list[float]] | tuple[tuple[float, float, float], ...], axis_idx: int, context: str) -> float:
    """Check CP2K surface_dipole.F requirement: normal vector along Cartesian axis, orthogonal to others."""
    for i in range(3):
        if i != axis_idx:
            if abs(cell[axis_idx][i]) > 1e-7 or abs(cell[i][axis_idx]) > 1e-7:
                axis_name = "XYZ"[axis_idx]
                raise KitError(
                    f"{context} along {axis_name} requires the {axis_name} cell vector to lie along Cartesian "
                    f"{axis_name} and be orthogonal to the other two lattice vectors (CP2K surface_dipole.F)"
                )
    length = abs(cell[axis_idx][axis_idx])
    if length <= 0.0:
        raise KitError(f"{context} requires a positive cell length along {'XYZ'[axis_idx]}")
    return length


def validate_surface_raw(settings: Any) -> SurfaceConfig:
    """Validate raw surface/centering/work-function fields on any draft (including xTB)."""
    raw_center = settings.center_coordinates
    if not isinstance(raw_center, str) or raw_center.strip().lower() not in CENTER_MODES:
        raise KitError(f"Unsupported center_coordinates: {raw_center!r} (expected {', '.join(CENTER_MODES)})")
    center_mode = raw_center.strip().lower()

    center_pt: tuple[float, float, float] | None = None
    if settings.center_point is not None:
        if not isinstance(settings.center_point, (list, tuple)) or len(settings.center_point) != 3:
            raise KitError("center_point requires three finite numbers in angstrom")
        vals = []
        for item in settings.center_point:
            if type(item) not in (int, float):
                raise KitError("center_point requires three finite numbers in angstrom")
            try:
                fval = float(item)
            except OverflowError as exc:
                raise KitError("center_point requires three finite numbers in angstrom") from exc
            if not math.isfinite(fval):
                raise KitError("center_point requires three finite numbers in angstrom")
            vals.append(fval)
        center_pt = (vals[0], vals[1], vals[2])
        if center_mode != "cp2k":
            raise KitError("center_point requires center_coordinates='cp2k'")

    dip_on = _require_bool(settings.surface_dipole_correction, "surface_dipole_correction")
    raw_dir = settings.surf_dip_dir
    if not isinstance(raw_dir, str) or raw_dir.strip().upper() not in DIPOLE_DIRECTIONS:
        raise KitError(f"Unsupported surf_dip_dir: {raw_dir!r} (expected X, Y, or Z)")
    dip_dir = raw_dir.strip().upper()

    dip_pos: float | None = None
    if settings.surf_dip_pos is not None:
        if type(settings.surf_dip_pos) not in (int, float):
            raise KitError("surf_dip_pos must be a finite number in angstrom (-1.0 for automatic minimum-density plane)")
        try:
            dip_pos = float(settings.surf_dip_pos)
        except OverflowError as exc:
            raise KitError("surf_dip_pos must be a finite number in angstrom (-1.0 for automatic minimum-density plane)") from exc
        if not math.isfinite(dip_pos):
            raise KitError("surf_dip_pos must be a finite number in angstrom (-1.0 for automatic minimum-density plane)")
        if dip_pos < 0.0 and not math.isclose(dip_pos, -1.0, abs_tol=1e-9):
            raise KitError("surf_dip_pos must be >= 0.0 angstrom or -1.0 (automatic)")

    dip_switch = _require_bool(settings.surf_dip_switch, "surf_dip_switch")
    if not dip_on and (dip_dir != "Z" or dip_pos is not None or dip_switch):
        raise KitError(
            "Surface-dipole sub-options (surf_dip_dir, surf_dip_pos, surf_dip_switch) require "
            "surface_dipole_correction=True"
        )

    wf_on = _require_bool(settings.work_function, "work_function")
    raw_wf_axis = settings.work_function_axis
    if not isinstance(raw_wf_axis, str) or raw_wf_axis.strip().lower() not in WORK_FUNCTION_AXES:
        raise KitError(f"Unsupported work_function_axis: {raw_wf_axis!r} (expected x, y, or z)")
    wf_axis = raw_wf_axis.strip().lower()
    if not wf_on and wf_axis != "z":
        raise KitError("work_function_axis requires work_function=True")

    if (dip_on or wf_on) and settings.method != "DFT":
        raise KitError("Surface dipole correction and work-function preparation require DFT/GPW, not GFN-xTB")

    return SurfaceConfig(
        center_mode=center_mode,
        center_point_angstrom=center_pt,
        slab_shift_angstrom=None,
        surface_dipole_correction=dip_on,
        surf_dip_dir=dip_dir,
        surf_dip_pos_angstrom=dip_pos,
        surf_dip_switch=dip_switch,
        work_function=wf_on,
        work_function_axis=wf_axis,
    )


def apply_slab_centering(
    positions: list[list[float]],
    cell: list[list[float]],
    *,
    center_mode: str,
    periodic: str,
) -> tuple[list[list[float]], tuple[float, float, float] | None]:
    """Center atomic span along the selected normal axis for slab-x/slab-y/slab-z.

    Locates the largest periodic inter-atomic vacuum gap along the normal axis so
    slabs split across the 0 / L cell boundary are unwrapped and centered cleanly
    at 0.5 * L with vacuum placed symmetrically at the cell boundaries.
    """
    if center_mode not in {"slab-x", "slab-y", "slab-z"}:
        return positions, None
    if periodic == "NONE":
        raise KitError(f"center_coordinates={center_mode!r} requires a periodic slab cell (PERIODIC != NONE)")
    axis_idx = {"slab-x": 0, "slab-y": 1, "slab-z": 2}[center_mode]
    axis_len = _check_axis_orthogonal(cell, axis_idx, f"Slab centering ({center_mode})")
    if not positions:
        return positions, None
    wrapped = sorted((row[axis_idx] % axis_len) for row in positions)
    best_width = -1.0
    best_start = 0.0
    n_atoms = len(wrapped)
    for i in range(n_atoms):
        a = wrapped[i]
        b = wrapped[i + 1] if i + 1 < n_atoms else wrapped[0] + axis_len
        w = b - a
        if w > best_width:
            best_width = w
            best_start = a
    gap_mid = (best_start + 0.5 * best_width) % axis_len
    # Shortest signed periodic shift placing vacuum center (gap_mid) at 0 / L
    delta = ((axis_len - gap_mid) + 0.5 * axis_len) % axis_len - 0.5 * axis_len
    shifted = [row.copy() for row in positions]
    for row in shifted:
        row[axis_idx] = (row[axis_idx] + delta) % axis_len
    shift_vec = [0.0, 0.0, 0.0]
    shift_vec[axis_idx] = delta
    return shifted, (shift_vec[0], shift_vec[1], shift_vec[2])


def resolve_surface_config(
    settings: Any,
    *,
    periodic: str,
    solver: str,
    cell: list[list[float]] | tuple[tuple[float, float, float], ...],
    all_electron: bool,
    slab_shift: tuple[float, float, float] | None = None,
) -> tuple[SurfaceConfig, list[str]]:
    """Validate resolved surface/dipole/work-function prerequisites and return config + warnings."""
    cfg = validate_surface_raw(settings)
    warnings: list[str] = []

    if cfg.center_mode != "off" and settings.density_difference:
        raise KitError(
            "Explicit centering (center_coordinates) is incompatible with density_difference (602); "
            "independent fragment centering breaks common-grid subtraction"
        )
    if cfg.center_mode == "cp2k":
        warnings.append(
            "TOPOLOGY/CENTER_COORDINATES shifts atoms relative to the CP2K real-space grid at runtime "
            "(egg-box effect may slightly change total energy)."
        )
    elif cfg.center_mode.startswith("slab-"):
        warnings.append(
            f"Slab coordinates were translated by cp2kkit along {cfg.center_mode[-1].upper()} to cell/2 "
            "without emitting CP2K CENTER_COORDINATES."
        )

    if cfg.surface_dipole_correction:
        if settings.cp2k_version != "2026.2":
            raise KitError("Surface dipole correction is checked only for target CP2K 2026.2")
        if all_electron:
            raise KitError("Surface dipole correction currently supports GPW pseudopotentials, not GAPW")
        if settings.run_type == "VIBRATIONAL_ANALYSIS":
            raise KitError("Surface dipole correction is not enabled for VIBRATIONAL_ANALYSIS")
        if settings.density_difference:
            raise KitError("Surface dipole correction cannot be combined with density_difference (602)")
        if periodic != "XYZ" or solver != "PERIODIC":
            raise KitError(
                "SURFACE_DIPOLE_CORRECTION requires 3D periodicity (PERIODIC XYZ) and POISSON_SOLVER PERIODIC"
            )
        axis_idx = _AXIS_INDEX[cfg.surf_dip_dir]
        axis_len = _check_axis_orthogonal(cell, axis_idx, "SURFACE_DIPOLE_CORRECTION")
        if cfg.surf_dip_pos_angstrom is not None and cfg.surf_dip_pos_angstrom >= 0.0:
            if cfg.surf_dip_pos_angstrom >= axis_len:
                raise KitError(
                    f"surf_dip_pos ({cfg.surf_dip_pos_angstrom:g} angstrom) must be strictly less than "
                    f"the {cfg.surf_dip_dir} cell length ({axis_len:g} angstrom)"
                )
        if cfg.surf_dip_switch:
            warnings.append(
                "SURF_DIP_SWITCH is marked experimental in CP2K 2026.2 and may disable dipole correction "
                "mid-SCF if convergence stalls."
            )
        warnings.append(
            "SURFACE_DIPOLE_CORRECTION requires sufficient vacuum along "
            f"{cfg.surf_dip_dir} (CP2K aborts if minimum planar density >= 1e-5 a.u.)."
        )

    if cfg.work_function:
        if settings.cp2k_version != "2026.2":
            raise KitError("Work-function preparation (612) is checked only for target CP2K 2026.2")
        if all_electron:
            raise KitError("Work-function preparation (612) currently supports GPW pseudopotentials, not GAPW")
        if settings.run_type == "VIBRATIONAL_ANALYSIS":
            raise KitError("Work-function preparation (612) is not supported for VIBRATIONAL_ANALYSIS")
        if settings.density_difference:
            raise KitError("Work-function preparation (612) cannot be combined with density_difference (602)")
        if periodic != "XYZ" or solver != "PERIODIC":
            raise KitError(
                "Work-function preparation (612) requires 3D periodic slab geometry (PERIODIC XYZ) "
                "and POISSON_SOLVER PERIODIC"
            )
        wf_axis_idx = _AXIS_INDEX[cfg.work_function_axis.upper()]
        _check_axis_orthogonal(cell, wf_axis_idx, "Work-function slab")
        if cfg.surface_dipole_correction and cfg.surf_dip_dir.lower() != cfg.work_function_axis:
            raise KitError(
                f"work_function_axis ({cfg.work_function_axis}) conflicts with surf_dip_dir ({cfg.surf_dip_dir})"
            )
        if settings.scf == "ot":
            warnings.append(
                "Work-function preparation enabled with OT SCF: CP2K OT does not print a metallic Fermi energy "
                "by default (use --scf diag with smearing for metallic slabs, or supply an explicit Fermi/HOCO "
                "energy during post-processing). SCF solver was NOT modified automatically."
            )
        if not cfg.surface_dipole_correction:
            warnings.append(
                "Work-function preparation without SURFACE_DIPOLE_CORRECTION assumes a symmetric slab; "
                "enable --surface-dipole-correction for asymmetric slabs."
            )

    resolved = SurfaceConfig(
        center_mode=cfg.center_mode,
        center_point_angstrom=cfg.center_point_angstrom,
        slab_shift_angstrom=slab_shift,
        surface_dipole_correction=cfg.surface_dipole_correction,
        surf_dip_dir=cfg.surf_dip_dir,
        surf_dip_pos_angstrom=cfg.surf_dip_pos_angstrom,
        surf_dip_switch=cfg.surf_dip_switch,
        work_function=cfg.work_function,
        work_function_axis=cfg.work_function_axis,
    )
    return resolved, warnings


def render_dft_dipole_lines(cfg: SurfaceConfig) -> list[str]:
    """Render FORCE_EVAL/DFT surface dipole correction keywords."""
    if not cfg.surface_dipole_correction:
        return []
    lines = [
        "    SURFACE_DIPOLE_CORRECTION T",
        f"    SURF_DIP_DIR {cfg.surf_dip_dir}",
    ]
    if cfg.surf_dip_pos_angstrom is not None:
        lines.append(f"    SURF_DIP_POS {format(cfg.surf_dip_pos_angstrom, '.12g')}")
    if cfg.surf_dip_switch:
        lines.append("    SURF_DIP_SWITCH T")
    return lines


def render_topology_center_lines(cfg: SurfaceConfig) -> list[str]:
    """Render FORCE_EVAL/SUBSYS/TOPOLOGY/CENTER_COORDINATES block when center_mode=='cp2k'."""
    if cfg.center_mode != "cp2k":
        return []
    lines = ["    &TOPOLOGY", "      &CENTER_COORDINATES T"]
    if cfg.center_point_angstrom is not None:
        x, y, z = cfg.center_point_angstrom
        lines.append(f"        CENTER_POINT [angstrom] {x:.8f} {y:.8f} {z:.8f}")
    lines += ["      &END CENTER_COORDINATES", "    &END TOPOLOGY"]
    return lines


def surface_manifest_section(cfg: SurfaceConfig) -> dict[str, Any]:
    """Build deterministic manifest metadata for centering, surface dipole, and work-function prep."""
    return {
        "centering": {
            "mode": cfg.center_mode,
            "emits_cp2k_center_coordinates": cfg.center_mode == "cp2k",
            "center_point_angstrom": list(cfg.center_point_angstrom) if cfg.center_point_angstrom is not None else None,
            "slab_shift_angstrom": list(cfg.slab_shift_angstrom) if cfg.slab_shift_angstrom is not None else None,
        },
        "surface_dipole_correction": {
            "enabled": cfg.surface_dipole_correction,
            "surf_dip_dir": cfg.surf_dip_dir if cfg.surface_dipole_correction else None,
            "surf_dip_pos_angstrom": (
                cfg.surf_dip_pos_angstrom if cfg.surf_dip_pos_angstrom is not None else -1.0
            ) if cfg.surface_dipole_correction else None,
            "surf_dip_switch": cfg.surf_dip_switch if cfg.surface_dipole_correction else None,
            "reference_version": "CP2K 2026.2" if cfg.surface_dipole_correction else None,
            "runtime_validated": False,
        },
        "work_function_prep": {
            "enabled": cfg.work_function,
            "axis": cfg.work_function_axis if cfg.work_function else None,
            "requires_v_hartree_cube": cfg.work_function,
            "runtime_validated": False,
        },
    }
