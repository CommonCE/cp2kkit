"""Bounded CP2K 2026.2 SCCS implicit solvation (901-903) and GC-SCF (921) controls.

Pure standard-library input subdomain module shared by inputgen, CLI, TUI, and Agent.
Keywords and strict runtime gates were verified directly against CP2K 2026.2
(git:c92cc08) sources:
  - input_cp2k_dft.F (create_sccs_section, create_pcc_section)
  - input_cp2k_scf.F (create_gce_section)
  - qs_environment.F:1606-1623 (GCE 3D periodic + diag + FERMI_DIRAC smearing)
  - qs_sccs.F (ANDREUSSI / SAA_ANDREUSSI checks, rho_max - rho_min, charged warning)

Default settings preserve 0.6.1 generated inputs byte-for-byte. No CP2K execution
is performed and physical settings (solver, smearing, PBC, SCCS) are never changed
silently.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .errors import KitError
from .scf_settings import ScfConfig

SCCS_METHODS = ("ANDREUSSI", "SAA_ANDREUSSI")
SCCS_DERIVATIVE_METHODS = ("FFT", "CD3", "CD5", "CD7")
PCC_PARALLEL_PLANES = ("XY", "YZ", "XZ")

ELECTROCHEM_FIELDS = (
    "sccs",
    "sccs_method",
    "sccs_dielectric",
    "sccs_rho_min",
    "sccs_rho_max",
    "sccs_r_solv",
    "sccs_f0",
    "sccs_gamma",
    "sccs_alpha",
    "sccs_beta",
    "sccs_derivative_method",
    "sccs_eps_sccs",
    "sccs_eps_scf",
    "sccs_max_iter",
    "sccs_mixing",
    "gce",
    "gce_target_workfunction_ev",
    "gce_mixing_coef",
    "pcc_parallel_plane",
    "pcc_dist_edge_angstrom",
    "pcc_gau_c_angstrom",
)

_PLANE_NORMAL_INDEX = {"YZ": 0, "XZ": 1, "XY": 2}


@dataclass(frozen=True)
class SccsConfig:
    """Validated FORCE_EVAL/DFT/SCCS plan."""

    enabled: bool = False
    method: str = "ANDREUSSI"
    dielectric: float = 78.36
    rho_min: float | None = None
    rho_max: float | None = None
    r_solv_bohr: float | None = None
    f0: float | None = None
    gamma_mn_m: float | None = None
    alpha_mn_m: float | None = None
    beta_gpa: float | None = None
    derivative_method: str | None = None
    eps_sccs: float | None = None
    eps_scf: float | None = None
    max_iter: int | None = None
    mixing: float | None = None


@dataclass(frozen=True)
class GceConfig:
    """Validated FORCE_EVAL/DFT/SCF/GCE + FORCE_EVAL/DFT/PLANAR_COUNTER_CHARGE plan."""

    enabled: bool = False
    target_workfunction_ev: float | None = None
    mixing_coef: float = 0.3
    pcc_parallel_plane: str = "XY"
    pcc_dist_edge_angstrom: float = 1.0
    pcc_gau_c_angstrom: float = 0.1


@dataclass(frozen=True)
class ElectrochemConfig:
    """Combined validated SCCS + GC-SCF plan."""

    sccs: SccsConfig
    gce: GceConfig

    @property
    def any_enabled(self) -> bool:
        return self.sccs.enabled or self.gce.enabled


def _require_bool(value: Any, name: str) -> bool:
    if type(value) is not bool:
        raise KitError(f"{name} must be Boolean")
    return value


def _finite_number(value: Any, name: str) -> float:
    if type(value) not in (int, float):
        raise KitError(f"{name} must be a finite number")
    try:
        numeric = float(value)
    except OverflowError as exc:
        raise KitError(f"{name} must be a finite number") from exc
    if not math.isfinite(numeric):
        raise KitError(f"{name} must be a finite number")
    return numeric


def _positive_finite(value: Any, name: str) -> float:
    numeric = _finite_number(value, name)
    if numeric <= 0.0:
        raise KitError(f"{name} must be finite and positive")
    return numeric


def _is_orthorhombic(cell: list[list[float]] | tuple[tuple[float, float, float], ...]) -> bool:
    return (
        all(abs(cell[i][j]) <= 1e-7 for i in range(3) for j in range(3) if i != j)
        and all(cell[i][i] > 0.0 for i in range(3))
    )


def _num(value: float) -> str:
    return format(value, ".12g")


def validate_electrochem_raw(settings: Any) -> ElectrochemConfig:
    """Validate raw SCCS and GC-SCF settings on any draft (including xTB)."""
    sccs_on = _require_bool(settings.sccs, "sccs")
    raw_method = settings.sccs_method
    if not isinstance(raw_method, str) or raw_method.strip().upper() not in SCCS_METHODS:
        raise KitError(f"Unsupported sccs_method: {raw_method!r} (expected {', '.join(SCCS_METHODS)})")
    sccs_method = raw_method.strip().upper()

    dielectric = _finite_number(settings.sccs_dielectric, "sccs_dielectric")
    if dielectric < 1.0:
        raise KitError("sccs_dielectric (RELATIVE_PERMITTIVITY) must be >= 1.0")

    rho_min = _positive_finite(settings.sccs_rho_min, "sccs_rho_min") if settings.sccs_rho_min is not None else None
    rho_max = _positive_finite(settings.sccs_rho_max, "sccs_rho_max") if settings.sccs_rho_max is not None else None
    r_solv = _positive_finite(settings.sccs_r_solv, "sccs_r_solv [bohr]") if settings.sccs_r_solv is not None else None
    f0 = None
    if settings.sccs_f0 is not None:
        f0 = _finite_number(settings.sccs_f0, "sccs_f0")
        if not 0.0 < f0 < 1.0:
            raise KitError("sccs_f0 must be strictly in (0, 1)")

    gamma = _finite_number(settings.sccs_gamma, "sccs_gamma [mN/m]") if settings.sccs_gamma is not None else None
    alpha = _finite_number(settings.sccs_alpha, "sccs_alpha [mN/m]") if settings.sccs_alpha is not None else None
    beta = _finite_number(settings.sccs_beta, "sccs_beta [GPa]") if settings.sccs_beta is not None else None

    deriv = None
    if settings.sccs_derivative_method is not None:
        if not isinstance(settings.sccs_derivative_method, str):
            raise KitError(f"sccs_derivative_method must be one of {', '.join(SCCS_DERIVATIVE_METHODS)}")
        cleaned_d = settings.sccs_derivative_method.strip().upper()
        if cleaned_d not in {"", "AUTO"}:
            if cleaned_d not in SCCS_DERIVATIVE_METHODS:
                raise KitError(f"Unsupported sccs_derivative_method: {settings.sccs_derivative_method!r}")
            deriv = cleaned_d

    eps_sccs = _positive_finite(settings.sccs_eps_sccs, "sccs_eps_sccs") if settings.sccs_eps_sccs is not None else None
    eps_scf = _positive_finite(settings.sccs_eps_scf, "sccs_eps_scf") if settings.sccs_eps_scf is not None else None
    max_iter = None
    if settings.sccs_max_iter is not None:
        if type(settings.sccs_max_iter) is not int or settings.sccs_max_iter < 1:
            raise KitError("sccs_max_iter must be a positive integer")
        max_iter = settings.sccs_max_iter
    mixing = None
    if settings.sccs_mixing is not None:
        mixing = _positive_finite(settings.sccs_mixing, "sccs_mixing")
        if mixing > 1.0:
            raise KitError("sccs_mixing must be in (0, 1]")

    has_sccs_nondefault = (
        sccs_method != "ANDREUSSI"
        or not math.isclose(dielectric, 78.36, abs_tol=1e-12)
        or any(
            v is not None
            for v in (rho_min, rho_max, r_solv, f0, gamma, alpha, beta, deriv, eps_sccs, eps_scf, max_iter, mixing)
        )
    )
    if not sccs_on and has_sccs_nondefault:
        raise KitError("SCCS parameters require sccs=True; reset them to default to disable SCCS")
    if sccs_on:
        eff_rmin = rho_min if rho_min is not None else 0.0001
        eff_rmax = rho_max if rho_max is not None else 0.0035
        if eff_rmax <= eff_rmin or (eff_rmax - eff_rmin) < 1e-6:
            raise KitError("SCCS requires sccs_rho_max > sccs_rho_min (difference >= 1e-6; CP2K qs_sccs.F)")
        if sccs_method != "SAA_ANDREUSSI" and (r_solv is not None or f0 is not None):
            raise KitError("sccs_r_solv and sccs_f0 apply only to sccs_method=SAA_ANDREUSSI")

    # GC-SCF + PLANAR_COUNTER_CHARGE
    gce_on = _require_bool(settings.gce, "gce")
    target_wf = None
    if settings.gce_target_workfunction_ev is not None:
        target_wf = _positive_finite(settings.gce_target_workfunction_ev, "gce_target_workfunction_ev [eV]")
    gce_mix = _positive_finite(settings.gce_mixing_coef, "gce_mixing_coef")
    if gce_mix > 1.0:
        raise KitError("gce_mixing_coef must be in (0, 1]")

    raw_plane = settings.pcc_parallel_plane
    if not isinstance(raw_plane, str) or raw_plane.strip().upper() not in PCC_PARALLEL_PLANES:
        raise KitError(f"Unsupported pcc_parallel_plane: {raw_plane!r} (expected XY, YZ, or XZ)")
    pcc_plane = raw_plane.strip().upper()
    dist_edge = _positive_finite(settings.pcc_dist_edge_angstrom, "pcc_dist_edge_angstrom [angstrom]")
    gau_c = _positive_finite(settings.pcc_gau_c_angstrom, "pcc_gau_c_angstrom [angstrom]")

    has_gce_nondefault = (
        target_wf is not None
        or not math.isclose(gce_mix, 0.3, abs_tol=1e-12)
        or pcc_plane != "XY"
        or not math.isclose(dist_edge, 1.0, abs_tol=1e-12)
        or not math.isclose(gau_c, 0.1, abs_tol=1e-12)
    )
    if not gce_on and has_gce_nondefault:
        raise KitError("GC-SCF / planar counter-charge parameters require gce=True; reset them to disable")
    if gce_on and target_wf is None:
        raise KitError(
            "gce=True requires an explicit positive --gce-target-workfunction-ev (e.g. 4.44 eV); "
            "no target electrode potential is assumed automatically"
        )

    if (sccs_on or gce_on) and settings.method != "DFT":
        raise KitError("SCCS implicit solvation and GC-SCF require DFT/GPW, not GFN-xTB")

    return ElectrochemConfig(
        sccs=SccsConfig(
            enabled=sccs_on,
            method=sccs_method,
            dielectric=dielectric,
            rho_min=rho_min,
            rho_max=rho_max,
            r_solv_bohr=r_solv,
            f0=f0,
            gamma_mn_m=gamma,
            alpha_mn_m=alpha,
            beta_gpa=beta,
            derivative_method=deriv,
            eps_sccs=eps_sccs,
            eps_scf=eps_scf,
            max_iter=max_iter,
            mixing=mixing,
        ),
        gce=GceConfig(
            enabled=gce_on,
            target_workfunction_ev=target_wf,
            mixing_coef=gce_mix,
            pcc_parallel_plane=pcc_plane,
            pcc_dist_edge_angstrom=dist_edge,
            pcc_gau_c_angstrom=gau_c,
        ),
    )


def resolve_electrochem_config(
    settings: Any,
    *,
    periodic: str,
    solver: str,
    cell: list[list[float]] | tuple[tuple[float, float, float], ...],
    all_electron: bool,
    scf_config: ScfConfig,
    surface_dipole_correction: bool,
) -> tuple[ElectrochemConfig, list[str]]:
    """Validate CP2K 2026.2 SCCS and GC-SCF prerequisites against resolved geometry and SCF."""
    cfg = validate_electrochem_raw(settings)
    if not cfg.any_enabled:
        return cfg, []

    if settings.cp2k_version != "2026.2":
        raise KitError("SCCS and GC-SCF input controls are checked only for target CP2K 2026.2")
    if all_electron:
        raise KitError("SCCS and GC-SCF currently support GPW pseudopotentials, not GAPW")
    if settings.run_type == "VIBRATIONAL_ANALYSIS":
        raise KitError("SCCS and GC-SCF are not enabled for VIBRATIONAL_ANALYSIS")
    if settings.density_difference:
        raise KitError("SCCS and GC-SCF cannot be combined with density_difference (602)")

    warnings: list[str] = []

    if cfg.sccs.enabled:
        if cfg.sccs.method == "SAA_ANDREUSSI":
            if periodic != "XYZ" or solver != "PERIODIC":
                raise KitError(
                    "SCCS METHOD SAA_ANDREUSSI requires 3D periodicity (PERIODIC XYZ) and POISSON_SOLVER PERIODIC"
                )
            if not _is_orthorhombic(cell):
                raise KitError(
                    "SCCS METHOD SAA_ANDREUSSI requires an axis-aligned orthorhombic cell "
                    "(qs_sccs.F grid-spacing convolution)"
                )
        if settings.charge != 0 and solver not in {"MT", "ANALYTIC"}:
            warnings.append(
                "Charged solute with SCCS and non-MT/ANALYTIC Poisson solver: CP2K recommends PERIODIC NONE "
                "with MT or ANALYTIC unless using a counter-charge model (qs_sccs.F)."
            )
        if settings.kpoints != (1, 1, 1):
            warnings.append("CP2K 2026.2 warns that SCCS with k-points has not yet been fully validated (qs_sccs.F).")
        if settings.run_type == "CELL_OPT":
            warnings.append("CP2K 2026.2 warns that the SCCS stress tensor has not yet been fully validated (qs_sccs.F).")

    if cfg.gce.enabled:
        if periodic != "XYZ" or solver != "PERIODIC":
            raise KitError(
                "GC-SCF (&SCF/&GCE + &PLANAR_COUNTER_CHARGE) requires 3D periodicity (PERIODIC XYZ) "
                "and POISSON_SOLVER PERIODIC (CP2K qs_environment.F)"
            )
        if settings.scf != "diag":
            raise KitError(
                "GC-SCF requires standard diagonalization (--scf diag); CP2K aborts under OT "
                "(qs_environment.F) and cp2kkit never switches SCF solvers silently"
            )
        if scf_config.smearing is None or scf_config.smearing.method != "FERMI_DIRAC":
            raise KitError(
                "GC-SCF requires explicit FERMI_DIRAC smearing (--smearing <K> with --scf diag); "
                "CP2K 2026.2 aborts without FERMI_DIRAC smearing (qs_environment.F) and cp2kkit never adds smearing silently"
            )
        if settings.added_mos < 1:
            raise KitError("GC-SCF requires positive --added-mos")
        if surface_dipole_correction:
            raise KitError(
                "GC-SCF (&GCE + &PLANAR_COUNTER_CHARGE) assumes a symmetric slab model and cannot be "
                "combined with SURFACE_DIPOLE_CORRECTION"
            )
        normal_idx = _PLANE_NORMAL_INDEX[cfg.gce.pcc_parallel_plane]
        for i in range(3):
            if i != normal_idx and (abs(cell[normal_idx][i]) > 1e-7 or abs(cell[i][normal_idx]) > 1e-7):
                raise KitError(
                    f"PLANAR_COUNTER_CHARGE PARALLEL_PLANE {cfg.gce.pcc_parallel_plane} requires the normal "
                    f"lattice vector ({'XYZ'[normal_idx]}) to be orthogonal to the slab plane"
                )
        normal_len = abs(cell[normal_idx][normal_idx])
        if cfg.gce.pcc_dist_edge_angstrom >= 0.5 * normal_len:
            raise KitError(
                f"pcc_dist_edge_angstrom ({cfg.gce.pcc_dist_edge_angstrom:g} angstrom) must be strictly less "
                f"than half the normal cell length ({0.5 * normal_len:g} angstrom)"
            )
        if not cfg.sccs.enabled:
            warnings.append(
                "GC-SCF enabled without SCCS implicit solvent (vacuum planar counter-charge only); "
                "verify whether implicit electrolyte (e.g. --sccs --sccs-method SAA_ANDREUSSI) is intended."
            )
        if scf_config.mixing is None or scf_config.mixing.method != "NEW_PULAY_MIXING":
            warnings.append(
                "GC-SCF commonly uses --mixing-method NEW_PULAY_MIXING in CP2K 2026.2 for convergence stability; "
                "mixing method was NOT changed automatically."
            )
        warnings.append(
            "GC-SCF targets a symmetric slab centered in the box with vacuum/solvent at the cell boundaries "
            "(gce_methods.F reads reference Hartree potential at the boundary plane)."
        )

    return cfg, warnings


def render_scf_gce_lines(cfg: ElectrochemConfig) -> list[str]:
    """Render FORCE_EVAL/DFT/SCF/GCE subsection."""
    if not cfg.gce.enabled:
        return []
    return [
        "      &GCE ON",
        f"        TARGET_WORKFUNCTION [eV] {_num(cfg.gce.target_workfunction_ev)}",
        f"        MIXING_COEF {_num(cfg.gce.mixing_coef)}",
        "      &END GCE",
    ]


def render_dft_sccs_pcc_lines(cfg: ElectrochemConfig) -> list[str]:
    """Render FORCE_EVAL/DFT/SCCS and FORCE_EVAL/DFT/PLANAR_COUNTER_CHARGE subsections."""
    lines: list[str] = []
    s = cfg.sccs
    if s.enabled:
        lines += [
            "    &SCCS ON",
            f"      METHOD {s.method}",
            f"      RELATIVE_PERMITTIVITY {_num(s.dielectric)}",
        ]
        if s.gamma_mn_m is not None:
            lines.append(f"      GAMMA {_num(s.gamma_mn_m)}")
        if s.alpha_mn_m is not None:
            lines.append(f"      ALPHA {_num(s.alpha_mn_m)}")
        if s.beta_gpa is not None:
            lines.append(f"      BETA {_num(s.beta_gpa)}")
        if s.derivative_method is not None:
            lines.append(f"      DERIVATIVE_METHOD {s.derivative_method}")
        if s.eps_sccs is not None:
            lines.append(f"      EPS_SCCS {_num(s.eps_sccs)}")
        if s.eps_scf is not None:
            lines.append(f"      EPS_SCF {_num(s.eps_scf)}")
        if s.max_iter is not None:
            lines.append(f"      MAX_ITER {s.max_iter}")
        if s.mixing is not None:
            lines.append(f"      MIXING {_num(s.mixing)}")

        if s.method == "ANDREUSSI":
            lines.append("      &ANDREUSSI")
            if s.rho_min is not None:
                lines.append(f"        RHO_MIN {_num(s.rho_min)}")
            if s.rho_max is not None:
                lines.append(f"        RHO_MAX {_num(s.rho_max)}")
            lines.append("      &END ANDREUSSI")
        else:
            lines.append("      &SAA_ANDREUSSI")
            if s.rho_min is not None:
                lines.append(f"        RHO_MIN {_num(s.rho_min)}")
            if s.rho_max is not None:
                lines.append(f"        RHO_MAX {_num(s.rho_max)}")
            if s.r_solv_bohr is not None:
                lines.append(f"        R_SOLV {_num(s.r_solv_bohr)}")
            if s.f0 is not None:
                lines.append(f"        F0 {_num(s.f0)}")
            lines.append("      &END SAA_ANDREUSSI")
        lines.append("    &END SCCS")

    g = cfg.gce
    if g.enabled:
        lines += [
            "    &PLANAR_COUNTER_CHARGE ON",
            f"      PARALLEL_PLANE {g.pcc_parallel_plane}",
            f"      DIST_EDGE {_num(g.pcc_dist_edge_angstrom)}",
            f"      GAU_C {_num(g.pcc_gau_c_angstrom)}",
            "    &END PLANAR_COUNTER_CHARGE",
        ]
    return lines


def electrochem_manifest_section(cfg: ElectrochemConfig) -> dict[str, Any]:
    """Build deterministic manifest metadata for SCCS and GC-SCF."""
    s = cfg.sccs
    g = cfg.gce
    return {
        "sccs": {
            "enabled": s.enabled,
            "section": "FORCE_EVAL/DFT/SCCS" if s.enabled else None,
            "method": s.method if s.enabled else None,
            "relative_permittivity": s.dielectric if s.enabled else None,
            "rho_min": (s.rho_min if s.rho_min is not None else 0.0001) if s.enabled else None,
            "rho_max": (s.rho_max if s.rho_max is not None else 0.0035) if s.enabled else None,
            "r_solv_bohr": (s.r_solv_bohr if s.r_solv_bohr is not None else 2.6) if (s.enabled and s.method == "SAA_ANDREUSSI") else None,
            "f0": (s.f0 if s.f0 is not None else 0.65) if (s.enabled and s.method == "SAA_ANDREUSSI") else None,
            "gamma_mn_m": s.gamma_mn_m if s.enabled else None,
            "alpha_mn_m": s.alpha_mn_m if s.enabled else None,
            "beta_gpa": s.beta_gpa if s.enabled else None,
            "derivative_method": (s.derivative_method or "FFT") if s.enabled else None,
            "eps_sccs": s.eps_sccs if s.enabled else None,
            "eps_scf": s.eps_scf if s.enabled else None,
            "max_iter": s.max_iter if s.enabled else None,
            "mixing": s.mixing if s.enabled else None,
            "reference_version": "CP2K 2026.2" if s.enabled else None,
            "runtime_validated": False,
        },
        "gce": {
            "enabled": g.enabled,
            "scf_section": "FORCE_EVAL/DFT/SCF/GCE" if g.enabled else None,
            "pcc_section": "FORCE_EVAL/DFT/PLANAR_COUNTER_CHARGE" if g.enabled else None,
            "target_workfunction_ev": g.target_workfunction_ev if g.enabled else None,
            "mixing_coef": g.mixing_coef if g.enabled else None,
            "pcc_parallel_plane": g.pcc_parallel_plane if g.enabled else None,
            "pcc_dist_edge_angstrom": g.pcc_dist_edge_angstrom if g.enabled else None,
            "pcc_gau_c_angstrom": g.pcc_gau_c_angstrom if g.enabled else None,
            "reference_version": "CP2K 2026.2" if g.enabled else None,
            "runtime_validated": False,
        },
    }
