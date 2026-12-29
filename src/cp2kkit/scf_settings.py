"""SCF numerical controls: EPS_DEFAULT, outer SCF, density mixing, and smearing.

Pure standard-library subdomain module shared by inputgen, xtb, CLI, TUI, and Agent.
Default settings preserve 0.6.0 generated CP2K input text byte-for-byte.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .errors import KitError
from .ri_hfx import qs_eps_default

MIXING_METHODS = (
    "DIRECT_P_MIXING",
    "BROYDEN_MIXING",
    "PULAY_MIXING",
    "NEW_PULAY_MIXING",
    "KERKER_MIXING",
)
SMEARING_METHODS = (
    "FERMI_DIRAC",
    "GAUSSIAN",
    "METHFESSEL_PAXTON",
    "MARZARI_VANDERBILT",
)
SIGMA_SMEARING_METHODS = frozenset({"GAUSSIAN", "METHFESSEL_PAXTON", "MARZARI_VANDERBILT"})
NBUFFER_MIXING_METHODS = frozenset({"BROYDEN_MIXING", "PULAY_MIXING", "NEW_PULAY_MIXING"})
BETA_MIXING_METHODS = frozenset({"KERKER_MIXING", "PULAY_MIXING", "BROYDEN_MIXING", "NEW_PULAY_MIXING"})

MIXING_FIELDS = (
    "mixing_method",
    "mixing_alpha",
    "mixing_beta",
    "mixing_nbuffer",
    "mixing_qk",
    "mixing_qkappa",
    "mixing_qm",
)
SMEARING_EXTRA_FIELDS = (
    "smearing_method",
    "smearing_sigma",
)
SCF_EXTENSION_FIELDS = (
    "eps_default",
    "outer_scf",
    *MIXING_FIELDS,
    *SMEARING_EXTRA_FIELDS,
)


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


def _num(value: float) -> str:
    return format(value, ".12g")


def render_outer_scf_lines(cfg: ScfConfig, eps_scf_text: str) -> list[str]:
    if not cfg.outer_scf_enabled or cfg.max_outer_scf is None:
        return []
    return [
        "      &OUTER_SCF",
        f"        EPS_SCF {eps_scf_text}",
        f"        MAX_SCF {cfg.max_outer_scf}",
        "      &END OUTER_SCF",
    ]


def smearing_requested(settings: Any) -> bool:
    """Return True if any smearing control (temperature, method, or sigma) is requested."""
    return (
        getattr(settings, "smearing", None) is not None
        or getattr(settings, "smearing_method", None) is not None
        or getattr(settings, "smearing_sigma", None) is not None
    )


def mixing_requested(settings: Any) -> bool:
    """Return True if any explicit density-mixing control is set."""
    return any(getattr(settings, name, None) is not None for name in MIXING_FIELDS)


@dataclass(frozen=True)
class MixingConfig:
    """Resolved &MIXING configuration for diagonalization SCF."""

    method: str
    alpha: float
    beta: float | None
    nbuffer: int | None
    qk: float | None
    qkappa: float | None
    qm: float | None
    legacy_nbroyden_style: bool
    origin: str


@dataclass(frozen=True)
class SmearingConfig:
    """Resolved &SMEAR configuration for diagonalization SCF."""

    method: str
    electronic_temperature_k: float | None
    sigma_ev: float | None


@dataclass(frozen=True)
class ScfConfig:
    """Resolved SCF numerical, outer-SCF, mixing, and smearing plan."""

    eps_default: float
    eps_default_origin: str
    outer_scf_enabled: bool
    max_outer_scf: int | None
    mixing: MixingConfig | None
    smearing: SmearingConfig | None
    warnings: tuple[str, ...]


def resolve_scf_config(
    settings: Any,
    *,
    vib_eps_default: float | None = None,
) -> ScfConfig:
    """Validate and resolve EPS_DEFAULT, outer SCF, density mixing, and smearing for DFT."""
    warnings: list[str] = []

    if type(settings.outer_scf) is not bool:
        raise KitError("outer_scf must be Boolean")

    # 1. EPS_DEFAULT
    default_eps = vib_eps_default if vib_eps_default is not None else qs_eps_default(settings.run_type)
    if settings.eps_default is not None:
        eps_default = _positive_finite(settings.eps_default, "eps_default")
        if eps_default >= 1.0:
            raise KitError("eps_default must be strictly less than 1.0")
        if vib_eps_default is not None and eps_default > vib_eps_default:
            raise KitError(
                f"VIBRATIONAL_ANALYSIS requires eps_default <= {vib_eps_default:.0e}; "
                "looser EPS_DEFAULT degrades finite-difference force accuracy"
            )
        eps_default_origin = "user_explicit"
    else:
        eps_default = default_eps
        eps_default_origin = "task_preset" if vib_eps_default is not None else "task_default"

    # 2. Outer SCF (OT only)
    if settings.scf == "ot":
        outer_scf_enabled = settings.outer_scf
        max_outer_scf = settings.max_outer_scf if outer_scf_enabled else None
        if not outer_scf_enabled:
            warnings.append(
                "OUTER_SCF is explicitly disabled for OT; convergence depends solely on inner SCF steps."
            )
    else:
        outer_scf_enabled = False
        max_outer_scf = None

    # 3. Density mixing (diag only)
    has_mixing = mixing_requested(settings)
    if settings.mixing_method is not None:
        if not isinstance(settings.mixing_method, str) or settings.mixing_method not in MIXING_METHODS:
            raise KitError(f"Unsupported mixing_method: {settings.mixing_method}")
    if settings.mixing_alpha is not None:
        alpha_val = _positive_finite(settings.mixing_alpha, "mixing_alpha")
        if alpha_val > 1.0:
            raise KitError("mixing_alpha must be in (0, 1]")
    if settings.mixing_beta is not None:
        _positive_finite(settings.mixing_beta, "mixing_beta [bohr^-1]")
    if settings.mixing_nbuffer is not None:
        if type(settings.mixing_nbuffer) is not int or settings.mixing_nbuffer < 1:
            raise KitError(f"Invalid integer mixing_nbuffer: {settings.mixing_nbuffer}")
    for q_name in ("mixing_qk", "mixing_qkappa", "mixing_qm"):
        q_val = getattr(settings, q_name)
        if q_val is not None:
            _positive_finite(q_val, f"{q_name} [bohr^-1]")

    mixing: MixingConfig | None = None
    if settings.scf != "diag":
        if has_mixing:
            raise KitError(
                "Density mixing controls require diagonalization (--scf diag); "
                "OT does not use &MIXING and the SCF solver is never changed silently"
            )
    else:
        method = settings.mixing_method or "BROYDEN_MIXING"
        if method == "NEW_PULAY_MIXING" and settings.cp2k_version != "2026.2":
            raise KitError("NEW_PULAY_MIXING is keyword-checked only for target CP2K 2026.2")
        if settings.mixing_beta is not None and method not in BETA_MIXING_METHODS:
            raise KitError(f"mixing_beta is not applicable to {method}")
        if settings.mixing_nbuffer is not None and method not in NBUFFER_MIXING_METHODS:
            raise KitError(f"mixing_nbuffer is not applicable to {method}")
        if any(getattr(settings, name) is not None for name in ("mixing_qk", "mixing_qkappa", "mixing_qm")):
            if method != "NEW_PULAY_MIXING":
                raise KitError("mixing_qk, mixing_qkappa, and mixing_qm require mixing_method=NEW_PULAY_MIXING")
        alpha = float(settings.mixing_alpha) if settings.mixing_alpha is not None else 0.4
        beta = float(settings.mixing_beta) if settings.mixing_beta is not None else None
        if method == "BROYDEN_MIXING":
            nbuffer = settings.mixing_nbuffer if settings.mixing_nbuffer is not None else 8
            legacy_nbroyden = True
        elif method in NBUFFER_MIXING_METHODS:
            nbuffer = settings.mixing_nbuffer
            legacy_nbroyden = False
        else:
            nbuffer = None
            legacy_nbroyden = False
        mixing = MixingConfig(
            method=method,
            alpha=alpha,
            beta=beta,
            nbuffer=nbuffer,
            qk=float(settings.mixing_qk) if settings.mixing_qk is not None else None,
            qkappa=float(settings.mixing_qkappa) if settings.mixing_qkappa is not None else None,
            qm=float(settings.mixing_qm) if settings.mixing_qm is not None else None,
            legacy_nbroyden_style=legacy_nbroyden,
            origin="user_explicit" if has_mixing else "default",
        )
        if method == "NEW_PULAY_MIXING":
            warnings.append(
                "NEW_PULAY_MIXING uses the Sundararaman metric/preconditioner (CP2K 2026.2); "
                "verify SCF convergence and mixing parameters for your system."
            )

    # 4. Smearing (diag + added_mos >= 1 only)
    smearing_cfg: SmearingConfig | None = None
    raw_method = settings.smearing_method
    raw_temp = settings.smearing
    raw_sigma = settings.smearing_sigma

    if raw_method is not None:
        if not isinstance(raw_method, str) or raw_method not in SMEARING_METHODS:
            raise KitError(f"Unsupported smearing_method: {raw_method}")
    if raw_temp is not None:
        _positive_finite(raw_temp, "smearing temperature [K]")
    if raw_sigma is not None:
        _positive_finite(raw_sigma, "smearing_sigma [eV]")

    if raw_temp is not None and raw_sigma is not None:
        raise KitError(
            "Specify either smearing temperature [K] (FERMI_DIRAC) or smearing_sigma [eV] "
            "(GAUSSIAN/METHFESSEL_PAXTON/MARZARI_VANDERBILT), not both"
        )

    if smearing_requested(settings):
        if raw_method is None:
            if raw_sigma is not None:
                raise KitError(
                    "smearing_sigma requires an explicit --smearing-method "
                    "(GAUSSIAN, METHFESSEL_PAXTON, or MARZARI_VANDERBILT)"
                )
            eff_method = "FERMI_DIRAC"
        else:
            eff_method = raw_method

        if eff_method == "FERMI_DIRAC":
            if raw_sigma is not None:
                raise KitError("FERMI_DIRAC uses electronic temperature [K] (--smearing), not --smearing-sigma")
            if raw_temp is None:
                raise KitError("FERMI_DIRAC smearing requires an explicit positive temperature [K] (--smearing)")
            eff_temp: float | None = float(raw_temp)
            eff_sigma: float | None = None
        else:
            if settings.cp2k_version != "2026.2":
                raise KitError(f"Smearing method {eff_method} is keyword-checked only for target CP2K 2026.2")
            if raw_temp is not None:
                raise KitError(f"{eff_method} uses --smearing-sigma [eV], not --smearing temperature [K]")
            if raw_sigma is None:
                raise KitError(f"{eff_method} smearing requires an explicit positive width --smearing-sigma [eV]")
            eff_temp = None
            eff_sigma = float(raw_sigma)

        if settings.scf != "diag" or settings.added_mos < 1:
            raise KitError("Smearing requires diagonalization and positive added_mos")

        smearing_cfg = SmearingConfig(
            method=eff_method,
            electronic_temperature_k=eff_temp,
            sigma_ev=eff_sigma,
        )
        if eff_method == "METHFESSEL_PAXTON":
            warnings.append(
                "METHFESSEL_PAXTON smearing is intended for metals and can produce unphysical negative "
                "occupancies in semiconductors or insulators."
            )
        elif eff_method in {"GAUSSIAN", "MARZARI_VANDERBILT"}:
            warnings.append(
                f"{eff_method} smearing broadens occupations with SIGMA={_num(eff_sigma)} eV; "
                "check sigma convergence and extrapolated T/sigma->0 energy for the target property."
            )

    return ScfConfig(
        eps_default=eps_default,
        eps_default_origin=eps_default_origin,
        outer_scf_enabled=outer_scf_enabled,
        max_outer_scf=max_outer_scf,
        mixing=mixing,
        smearing=smearing_cfg,
        warnings=tuple(warnings),
    )


def render_mixing_lines(cfg: ScfConfig) -> list[str]:
    if cfg.mixing is None:
        return []
    m = cfg.mixing
    lines = [
        "      &MIXING",
        f"        METHOD {m.method}",
        f"        ALPHA {_num(m.alpha)}",
    ]
    if m.beta is not None:
        lines.append(f"        BETA {_num(m.beta)}")
    if m.nbuffer is not None:
        key = "NBROYDEN" if m.legacy_nbroyden_style else "NBUFFER"
        lines.append(f"        {key} {m.nbuffer}")
    if m.qk is not None:
        lines.append(f"        QK {_num(m.qk)}")
    if m.qkappa is not None:
        lines.append(f"        QKAPPA {_num(m.qkappa)}")
    if m.qm is not None:
        lines.append(f"        QM {_num(m.qm)}")
    lines.append("      &END MIXING")
    return lines


def render_smearing_lines(cfg: ScfConfig) -> list[str]:
    if cfg.smearing is None:
        return []
    sm = cfg.smearing
    lines = ["      &SMEAR", f"        METHOD {sm.method}"]
    if sm.electronic_temperature_k is not None:
        lines.append(f"        ELECTRONIC_TEMPERATURE [K] {_num(sm.electronic_temperature_k)}")
    if sm.sigma_ev is not None:
        lines.append(f"        SIGMA [eV] {_num(sm.sigma_ev)}")
    lines.append("      &END SMEAR")
    return lines


def scf_manifest_section(cfg: ScfConfig) -> dict[str, Any]:
    mixing_dict: dict[str, Any] | None = None
    if cfg.mixing is not None:
        m = cfg.mixing
        mixing_dict = {
            "method": m.method,
            "alpha": m.alpha,
            "beta_bohr_inv": m.beta,
            "nbuffer": m.nbuffer,
            "qk_bohr_inv": m.qk,
            "qkappa_bohr_inv": m.qkappa,
            "qm_bohr_inv": m.qm,
            "origin": m.origin,
        }
    smearing_dict: dict[str, Any] | None = None
    if cfg.smearing is not None:
        sm = cfg.smearing
        smearing_dict = {
            "method": sm.method,
            "electronic_temperature_k": sm.electronic_temperature_k,
            "sigma_ev": sm.sigma_ev,
        }
    return {
        "eps_default": cfg.eps_default,
        "eps_default_origin": cfg.eps_default_origin,
        "outer_scf_enabled": cfg.outer_scf_enabled,
        "max_outer_scf": cfg.max_outer_scf,
        "mixing": mixing_dict,
        "smearing": smearing_dict,
        "runtime_validated": False,
    }
