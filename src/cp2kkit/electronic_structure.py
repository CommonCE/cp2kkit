"""Bounded CP2K 2026.2 electronic-structure print controls: DOS/PDOS/CURVE and BAND_STRUCTURE.

Pure standard-library input subdomain module shared by inputgen, CLI, TUI, and Agent.
Keywords and runtime gates were checked directly against CP2K 2026.2 (git:c92cc08)
sources (input_cp2k_print_dft.F, qs_scf_post_gpw.F, qs_dos.F, qs_dos_utils.F,
qs_pdos.F, qs_band_structure.F). Default settings preserve 0.6.1 generated inputs
byte-for-byte. No CP2K execution is performed.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

from .constraints import parse_fixed_atoms, resolve_atom_indices
from .errors import KitError

DOS_CURVE_UNITS = ("EV", "HARTREE")
DOS_CURVE_ZEROS = ("AUTO", "ABSOLUTE", "FERMI", "HOCO")
DOS_BROADEN_TYPES = ("GAUSSIAN", "LORENTZIAN", "PSEUDO_VOIGT")
BAND_UNITS = ("B_VECTOR", "CART_ANGSTROM", "CART_BOHR")

ELECTRONIC_STRUCTURE_FIELDS = (
    "dos",
    "dos_delta_e",
    "dos_nlumo",
    "dos_ndigits",
    "dos_curve",
    "dos_curve_unit",
    "dos_curve_zero",
    "dos_broaden_type",
    "dos_broaden_width_ev",
    "dos_voigt_mixing",
    "pdos",
    "pdos_components",
    "ldos_atoms",
    "band_structure",
    "band_kpoint_sets",
    "band_npoints",
    "band_units",
    "band_added_mos",
    "band_file_name",
)

_SAFE_LABEL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_'\-]{0,15}$")
_SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\-]{0,127}$")


@dataclass(frozen=True)
class DosConfig:
    """Validated FORCE_EVAL/DFT/PRINT/DOS configuration."""

    enabled: bool = False
    delta_e_hartree: float | None = None
    nlumo: int | None = None
    ndigits: int | None = None
    curve: bool = False
    curve_unit: str | None = None
    curve_zero: str | None = None
    broaden_type: str | None = None
    broaden_width_ev: float | None = None
    voigt_mixing: float | None = None
    pdos: bool = False
    pdos_components: bool = False
    ldos_selection: str = "off"
    ldos_atoms: tuple[int, ...] = ()


@dataclass(frozen=True)
class BandStructureConfig:
    """Validated FORCE_EVAL/DFT/PRINT/BAND_STRUCTURE configuration."""

    enabled: bool = False
    kpoint_sets: tuple[tuple[tuple[str, float, float, float], ...], ...] = ()
    npoints: int = 20
    units: str = "B_VECTOR"
    added_mos: int = 0
    file_name: str | None = None


@dataclass(frozen=True)
class ElectronicStructureConfig:
    """Combined validated DOS/PDOS and BAND_STRUCTURE plan."""

    dos: DosConfig
    band_structure: BandStructureConfig

    @property
    def any_enabled(self) -> bool:
        return self.dos.enabled or self.band_structure.enabled


def _require_bool(value: Any, name: str) -> bool:
    if type(value) is not bool:
        raise KitError(f"{name} must be Boolean")
    return value


def _positive_finite(value: Any, name: str) -> float:
    if type(value) not in (int, float):
        raise KitError(f"{name} must be a finite positive number")
    try:
        numeric = float(value)
    except OverflowError as exc:
        raise KitError(f"{name} must be a finite positive number") from exc
    if not math.isfinite(numeric) or numeric <= 0.0:
        raise KitError(f"{name} must be a finite positive number")
    return numeric


def _normalize_choice(value: Any, choices: tuple[str, ...], name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise KitError(f"{name} must be one of {', '.join(choices)}")
    cleaned = value.strip().upper()
    if cleaned in {"", "AUTO"}:
        return None
    if cleaned not in choices:
        raise KitError(f"Unsupported {name}: {value!r} (expected {', '.join(choices)})")
    return cleaned


def parse_band_kpoint_sets(raw: Any) -> tuple[tuple[tuple[str, float, float, float], ...], ...]:
    """Parse high-symmetry k-point path specification into canonical nested tuples.

    Accepted string syntax:
      'GAMMA:0,0,0;X:0.5,0,0.5;L:0.5,0.5,0.5'
      Use '|' to separate disconnected &KPOINT_SET segments:
      'GAMMA:0,0,0;X:0.5,0,0.5|K:0.375,0.375,0.75;GAMMA:0,0,0'
      'off' / '' clears the path.

    Also accepts nested sequences/tuples of (label, kx, ky, kz) entries.
    """
    if raw is None:
        return ()
    if isinstance(raw, str):
        text = raw.strip()
        if not text or text.lower() in {"off", "none"}:
            return ()
        sets: list[tuple[tuple[str, float, float, float], ...]] = []
        for seg_raw in text.split("|"):
            seg_text = seg_raw.strip()
            if not seg_text:
                raise ValueError("Empty segment in band_kpoint_sets (check '|' delimiters)")
            points: list[tuple[str, float, float, float]] = []
            for item in seg_text.split(";"):
                item = item.strip()
                if not item:
                    raise ValueError("Empty point entry in band_kpoint_sets (check ';' delimiters)")
                if ":" not in item:
                    raise ValueError(
                        f"Invalid band special point {item!r}; expected LABEL:kx,ky,kz (e.g. GAMMA:0,0,0)"
                    )
                label_raw, coords_raw = item.split(":", 1)
                label = label_raw.strip()
                if not _SAFE_LABEL_RE.fullmatch(label):
                    raise ValueError(
                        f"Invalid k-point label {label!r}; use letters/digits/_/'/- starting with a letter"
                    )
                parts = [p.strip() for p in re.split(r"[\s,]+", coords_raw.strip()) if p.strip()]
                if len(parts) != 3:
                    raise ValueError(f"Special point {label!r} requires exactly three coordinates kx,ky,kz")
                coords = []
                for token in parts:
                    try:
                        val = float(token)
                    except (ValueError, OverflowError) as exc:
                        raise ValueError(f"Invalid coordinate {token!r} in special point {label!r}") from exc
                    if not math.isfinite(val):
                        raise ValueError(f"Non-finite coordinate in special point {label!r}")
                    coords.append(val)
                points.append((label, coords[0], coords[1], coords[2]))
            if len(points) < 2:
                raise ValueError("Each band k-point path segment requires at least two special points")
            sets.append(tuple(points))
        return tuple(sets)

    if isinstance(raw, (list, tuple)):
        if not raw:
            return ()
        sets = []
        for seg in raw:
            if not isinstance(seg, (list, tuple)) or len(seg) < 2:
                raise ValueError("Each band_kpoint_sets segment must be a list of at least two [label, kx, ky, kz] points")
            points = []
            for pt in seg:
                if not isinstance(pt, (list, tuple)) or len(pt) != 4 or not isinstance(pt[0], str):
                    raise ValueError("Each band special point must be [label, kx, ky, kz]")
                label = pt[0].strip()
                if not _SAFE_LABEL_RE.fullmatch(label):
                    raise ValueError(f"Invalid k-point label {label!r}")
                coords = []
                for val in pt[1:]:
                    if type(val) not in (int, float):
                        raise ValueError(f"Coordinates for special point {label!r} must be finite numbers")
                    try:
                        fval = float(val)
                    except OverflowError as exc:
                        raise ValueError(f"Coordinates for special point {label!r} must be finite numbers") from exc
                    if not math.isfinite(fval):
                        raise ValueError(f"Coordinates for special point {label!r} must be finite numbers")
                    coords.append(fval)
                points.append((label, coords[0], coords[1], coords[2]))
            sets.append(tuple(points))
        return tuple(sets)

    raise ValueError("Unsupported band_kpoint_sets format")


def format_band_kpoint_sets(kpoint_sets: tuple[tuple[tuple[str, float, float, float], ...], ...]) -> str:
    """Format canonical band_kpoint_sets back to CLI/replay string syntax."""
    if not kpoint_sets:
        return "off"
    segments = []
    for seg in kpoint_sets:
        pts = [f"{label}:{kx:g},{ky:g},{kz:g}" for label, kx, ky, kz in seg]
        segments.append(";".join(pts))
    return "|".join(segments)


def validate_electronic_structure_raw(settings: Any) -> tuple[DosConfig, BandStructureConfig]:
    """Validate raw electronic-structure fields on any draft (including xTB)."""
    dos_flag = _require_bool(settings.dos, "dos")
    dos_curve = _require_bool(settings.dos_curve, "dos_curve")
    pdos_flag = _require_bool(settings.pdos, "pdos")
    pdos_components = _require_bool(settings.pdos_components, "pdos_components")
    try:
        ldos_selection = parse_fixed_atoms(settings.ldos_atoms)
    except ValueError as exc:
        raise KitError(f"Invalid ldos_atoms: {exc}") from exc
    ldos_active = ldos_selection != "off"

    delta_e = None
    if settings.dos_delta_e is not None:
        delta_e = _positive_finite(settings.dos_delta_e, "dos_delta_e [hartree]")

    nlumo = None
    if settings.dos_nlumo is not None:
        if type(settings.dos_nlumo) is not int or settings.dos_nlumo < -1:
            raise KitError("dos_nlumo must be an integer >= -1 (-1 means all unoccupied orbitals)")
        nlumo = settings.dos_nlumo

    ndigits = None
    if settings.dos_ndigits is not None:
        if type(settings.dos_ndigits) is not int or not 1 <= settings.dos_ndigits <= 16:
            raise KitError("dos_ndigits must be an integer in [1, 16]")
        ndigits = settings.dos_ndigits

    curve_unit = _normalize_choice(settings.dos_curve_unit, DOS_CURVE_UNITS, "dos_curve_unit")
    curve_zero_raw = settings.dos_curve_zero
    if curve_zero_raw is None:
        curve_zero = None
    else:
        if not isinstance(curve_zero_raw, str):
            raise KitError(f"dos_curve_zero must be one of {', '.join(DOS_CURVE_ZEROS)}")
        cleaned_zero = curve_zero_raw.strip().upper()
        if cleaned_zero not in DOS_CURVE_ZEROS:
            raise KitError(f"Unsupported dos_curve_zero: {curve_zero_raw!r} (expected {', '.join(DOS_CURVE_ZEROS)})")
        curve_zero = cleaned_zero

    broaden_type = _normalize_choice(settings.dos_broaden_type, DOS_BROADEN_TYPES, "dos_broaden_type")
    broaden_width = None
    if settings.dos_broaden_width_ev is not None:
        broaden_width = _positive_finite(settings.dos_broaden_width_ev, "dos_broaden_width_ev [eV]")
    voigt_mixing = None
    if settings.dos_voigt_mixing is not None:
        if type(settings.dos_voigt_mixing) not in (int, float):
            raise KitError("dos_voigt_mixing must be a finite number in [0, 1]")
        try:
            voigt_mixing = float(settings.dos_voigt_mixing)
        except OverflowError as exc:
            raise KitError("dos_voigt_mixing must be a finite number in [0, 1]") from exc
        if not math.isfinite(voigt_mixing) or not 0.0 <= voigt_mixing <= 1.0:
            raise KitError("dos_voigt_mixing must be a finite number in [0, 1]")

    dos_enabled = dos_flag or pdos_flag or dos_curve or ldos_active

    has_curve_sub = any(v is not None for v in (curve_unit, curve_zero, broaden_type, broaden_width, voigt_mixing))
    if has_curve_sub and not dos_curve:
        raise KitError("DOS curve sub-options (unit/zero/broadening) require dos_curve=True")
    if voigt_mixing is not None and (broaden_type or "GAUSSIAN") != "PSEUDO_VOIGT":
        raise KitError("dos_voigt_mixing requires dos_broaden_type=PSEUDO_VOIGT")
    if pdos_components and not (pdos_flag or ldos_active):
        raise KitError("pdos_components requires pdos=True or ldos_atoms")
    if not dos_enabled and any(v is not None for v in (delta_e, nlumo, ndigits)):
        raise KitError("DOS options (dos_delta_e, dos_nlumo, dos_ndigits) require dos=True, pdos=True, or dos_curve=True")

    band_enabled = _require_bool(settings.band_structure, "band_structure")
    try:
        kpoint_sets = parse_band_kpoint_sets(settings.band_kpoint_sets)
    except ValueError as exc:
        raise KitError(str(exc)) from exc
    if type(settings.band_npoints) is not int or settings.band_npoints < 1:
        raise KitError("band_npoints must be a positive integer")
    if not isinstance(settings.band_units, str) or settings.band_units.strip().upper() not in BAND_UNITS:
        raise KitError(f"Unsupported band_units: {settings.band_units!r} (expected {', '.join(BAND_UNITS)})")
    band_units = settings.band_units.strip().upper()
    if type(settings.band_added_mos) is not int or settings.band_added_mos < 0:
        raise KitError("band_added_mos must be a nonnegative integer")
    band_file_name = None
    if settings.band_file_name is not None:
        if not isinstance(settings.band_file_name, str) or not _SAFE_FILENAME_RE.fullmatch(settings.band_file_name.strip()):
            raise KitError(
                "band_file_name must be a safe basename (letters, digits, _, ., -; no directories or directives)"
            )
        band_file_name = settings.band_file_name.strip()

    if not band_enabled:
        if kpoint_sets or settings.band_npoints != 20 or band_units != "B_VECTOR" or settings.band_added_mos != 0 or band_file_name is not None:
            raise KitError("Band-structure options require band_structure=True; reset them to disable")

    if (dos_enabled or band_enabled) and settings.method != "DFT":
        raise KitError("Electronic-structure print controls (DOS/PDOS/BAND_STRUCTURE) require DFT, not GFN-xTB")

    dos_cfg = DosConfig(
        enabled=dos_enabled,
        delta_e_hartree=delta_e,
        nlumo=nlumo,
        ndigits=ndigits,
        curve=dos_curve,
        curve_unit=(curve_unit or "EV") if dos_curve else None,
        curve_zero=(curve_zero or "AUTO") if dos_curve else None,
        broaden_type=(broaden_type or "GAUSSIAN") if dos_curve else None,
        broaden_width_ev=(broaden_width if broaden_width is not None else 0.1) if dos_curve else None,
        voigt_mixing=voigt_mixing if dos_curve else None,
        pdos=pdos_flag,
        pdos_components=pdos_components,
        ldos_selection=ldos_selection,
        ldos_atoms=(),
    )
    band_cfg = BandStructureConfig(
        enabled=band_enabled,
        kpoint_sets=kpoint_sets,
        npoints=settings.band_npoints,
        units=band_units,
        added_mos=settings.band_added_mos,
        file_name=band_file_name,
    )
    return dos_cfg, band_cfg


def resolve_electronic_structure_config(
    settings: Any,
    *,
    natoms: int,
    periodic: str,
    all_electron: bool,
) -> tuple[ElectronicStructureConfig, list[str]]:
    """Validate DFT electronic-structure prerequisites and return config + warnings."""
    dos_cfg, band_cfg = validate_electronic_structure_raw(settings)
    if not (dos_cfg.enabled or band_cfg.enabled):
        return ElectronicStructureConfig(dos=dos_cfg, band_structure=band_cfg), []

    if settings.cp2k_version != "2026.2":
        raise KitError("DOS/PDOS/CURVE and BAND_STRUCTURE controls are checked only for target CP2K 2026.2")
    if all_electron:
        raise KitError("DOS/PDOS and BAND_STRUCTURE generation currently supports GPW pseudopotentials, not GAPW")
    if settings.run_type == "VIBRATIONAL_ANALYSIS":
        raise KitError("DOS/PDOS and BAND_STRUCTURE print controls are not supported for VIBRATIONAL_ANALYSIS")
    if settings.density_difference:
        raise KitError("DOS/PDOS and BAND_STRUCTURE print controls cannot be combined with density_difference (602)")

    warnings: list[str] = []
    is_kpoints = settings.kpoints != (1, 1, 1)

    # Resolve LDOS atom indices against actual atom count
    ldos_atoms: tuple[int, ...] = ()
    if dos_cfg.ldos_selection != "off":
        canonical, indices = resolve_atom_indices(dos_cfg.ldos_selection, natoms)
        ldos_atoms = tuple(indices)
        dos_cfg = DosConfig(
            enabled=dos_cfg.enabled,
            delta_e_hartree=dos_cfg.delta_e_hartree,
            nlumo=dos_cfg.nlumo,
            ndigits=dos_cfg.ndigits,
            curve=dos_cfg.curve,
            curve_unit=dos_cfg.curve_unit,
            curve_zero=dos_cfg.curve_zero,
            broaden_type=dos_cfg.broaden_type,
            broaden_width_ev=dos_cfg.broaden_width_ev,
            voigt_mixing=dos_cfg.voigt_mixing,
            pdos=dos_cfg.pdos,
            pdos_components=dos_cfg.pdos_components,
            ldos_selection=canonical,
            ldos_atoms=ldos_atoms,
        )

    if dos_cfg.enabled:
        if is_kpoints and (dos_cfg.pdos or ldos_atoms) and not dos_cfg.curve:
            raise KitError(
                "CP2K 2026.2 does not implement state-resolved k-point PDOS (qs_pdos.F); "
                "enable --dos-curve / dos_curve=True to emit broadened k-point PDOS curves"
            )
        if dos_cfg.nlumo is not None and dos_cfg.nlumo != 0:
            if settings.scf == "diag" and (dos_cfg.nlumo == -1 or settings.added_mos < dos_cfg.nlumo):
                warnings.append(
                    "CP2K 2026.2 increases SCF%ADDED_MOS at runtime when PRINT/DOS/NLUMO exceeds ADDED_MOS "
                    "(qs_environment.F); set explicit --added-mos to keep SCF settings transparent."
                )
            elif settings.scf == "ot":
                warnings.append(
                    "PRINT/DOS/NLUMO with OT invokes post-SCF unoccupied orbital eigensolver work; "
                    "SCF convergence alone does not certify virtual-state convergence."
                )
        if settings.run_type in {"GEO_OPT", "CELL_OPT"}:
            warnings.append(
                "DOS/PDOS enabled during optimization may print at intermediate steps; "
                "use a converged single-point ENERGY calculation for production DOS/PDOS."
            )

    if band_cfg.enabled:
        if periodic == "NONE":
            raise KitError("BAND_STRUCTURE requires periodic boundary conditions (PERIODIC != NONE)")
        if not band_cfg.kpoint_sets:
            raise KitError(
                "band_structure=True requires explicit --band-path / band_kpoint_sets "
                "(e.g. 'GAMMA:0,0,0;X:0.5,0,0.5;L:0.5,0.5,0.5'); no k-path is guessed automatically"
            )
        if settings.scf != "diag":
            raise KitError(
                "BAND_STRUCTURE requires diagonalization (--scf diag); "
                "the SCF solver is never switched silently"
            )
        if not is_kpoints:
            warnings.append(
                "BAND_STRUCTURE is requested with Gamma-only SCF (kpoints 1 1 1); CP2K constructs a post-SCF "
                "k-point Hamiltonian from the Gamma density, which may be under-converged for bulk crystals."
            )
        if periodic != "XYZ":
            warnings.append(
                f"BAND_STRUCTURE with {periodic} periodicity: verify that k-point path coordinates only vary "
                "along periodic reciprocal directions."
            )
        if band_cfg.added_mos == 0 and settings.added_mos == 0:
            warnings.append(
                "BAND_STRUCTURE has band_added_mos=0 and added_mos=0; conduction bands above the occupied "
                "manifold may be absent. Specify --band-added-mos explicitly for conduction-band dispersion."
            )
        resolved_file = band_cfg.file_name or f"{settings.project}.bs"
        band_cfg = BandStructureConfig(
            enabled=True,
            kpoint_sets=band_cfg.kpoint_sets,
            npoints=band_cfg.npoints,
            units=band_cfg.units,
            added_mos=band_cfg.added_mos,
            file_name=resolved_file,
        )

    return ElectronicStructureConfig(dos=dos_cfg, band_structure=band_cfg), warnings


def _num(value: float) -> str:
    return format(value, ".12g")


def render_electronic_structure_lines(cfg: ElectronicStructureConfig) -> list[str]:
    """Render FORCE_EVAL/DFT/PRINT subsections for DOS/PDOS/CURVE and BAND_STRUCTURE."""
    lines: list[str] = []
    d = cfg.dos
    if d.enabled:
        lines.append("      &DOS ON")
        if d.delta_e_hartree is not None:
            lines.append(f"        DELTA_E {_num(d.delta_e_hartree)}")
        if d.nlumo is not None:
            lines.append(f"        NLUMO {d.nlumo}")
        if d.ndigits is not None:
            lines.append(f"        NDIGITS {d.ndigits}")
        lines.append("        APPEND F")
        if d.pdos:
            lines.append("        &PDOS")
            lines.append(f"          COMPONENTS {'T' if d.pdos_components else 'F'}")
            lines.append("        &END PDOS")
        if d.ldos_atoms:
            lines.append("        &LDOS")
            lines.append(f"          COMPONENTS {'T' if d.pdos_components else 'F'}")
            for start in range(0, len(d.ldos_atoms), 20):
                chunk = " ".join(str(idx) for idx in d.ldos_atoms[start:start + 20])
                lines.append(f"          LIST {chunk}")
            lines.append("        &END LDOS")
        if d.curve:
            lines.append("        &CURVE")
            lines.append(f"          ENERGY_UNIT {d.curve_unit}")
            lines.append(f"          ENERGY_ZERO {d.curve_zero}")
            lines.append("          &BROADEN")
            lines.append(f"            TYPE {d.broaden_type}")
            lines.append(f"            WIDTH [eV] {_num(d.broaden_width_ev)}")
            if d.broaden_type == "PSEUDO_VOIGT" and d.voigt_mixing is not None:
                lines.append(f"            VOIGT_MIXING {_num(d.voigt_mixing)}")
            lines.append("          &END BROADEN")
            lines.append("        &END CURVE")
        lines.append("      &END DOS")

    b = cfg.band_structure
    if b.enabled:
        lines.append("      &BAND_STRUCTURE")
        if b.file_name:
            lines.append(f"        FILE_NAME {b.file_name}")
        if b.added_mos > 0:
            lines.append(f"        ADDED_MOS {b.added_mos}")
        for seg in b.kpoint_sets:
            lines.append("        &KPOINT_SET")
            lines.append(f"          UNITS {b.units}")
            lines.append(f"          NPOINTS {b.npoints}")
            for label, kx, ky, kz in seg:
                lines.append(f"          SPECIAL_POINT {label} {kx:.8f} {ky:.8f} {kz:.8f}")
            lines.append("        &END KPOINT_SET")
        lines.append("      &END BAND_STRUCTURE")
    return lines


def electronic_structure_manifest_section(cfg: ElectronicStructureConfig) -> dict[str, Any]:
    """Build deterministic manifest metadata for DOS/PDOS and BAND_STRUCTURE."""
    d = cfg.dos
    b = cfg.band_structure
    return {
        "dos": {
            "enabled": d.enabled,
            "section": "FORCE_EVAL/DFT/PRINT/DOS" if d.enabled else None,
            "delta_e_hartree": d.delta_e_hartree if d.enabled else None,
            "nlumo": d.nlumo if d.enabled else None,
            "ndigits": d.ndigits if d.enabled else None,
            "pdos_enabled": d.pdos if d.enabled else False,
            "pdos_components": d.pdos_components if (d.enabled and (d.pdos or d.ldos_atoms)) else None,
            "ldos_atoms": list(d.ldos_atoms) if d.ldos_atoms else [],
            "curve": {
                "enabled": d.curve,
                "energy_unit": d.curve_unit,
                "energy_zero": d.curve_zero,
                "broaden_type": d.broaden_type,
                "broaden_width_ev": d.broaden_width_ev,
                "voigt_mixing": d.voigt_mixing,
            } if d.curve else {"enabled": False},
            "reference_version": "CP2K 2026.2" if d.enabled else None,
            "runtime_validated": False,
        },
        "band_structure": {
            "enabled": b.enabled,
            "section": "FORCE_EVAL/DFT/PRINT/BAND_STRUCTURE" if b.enabled else None,
            "file_name": b.file_name if b.enabled else None,
            "added_mos": b.added_mos if b.enabled else None,
            "units": b.units if b.enabled else None,
            "npoints": b.npoints if b.enabled else None,
            "kpoint_sets": [
                [{"label": lbl, "k": [kx, ky, kz]} for lbl, kx, ky, kz in seg]
                for seg in b.kpoint_sets
            ] if b.enabled else [],
            "reference_version": "CP2K 2026.2" if b.enabled else None,
            "runtime_validated": False,
        },
    }
