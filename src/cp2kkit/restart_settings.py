"""Wavefunction and MOTION restart writing, backup count, and SCF_GUESS controls.

Strictly separates three independent concepts:
1. Writing wavefunction / MOTION restart files (520 / 522)
2. Retaining backup copies (521 / 523)
3. Reading a wavefunction restart via SCF_GUESS / WFN_RESTART_FILE_NAME (524)

Generation never opens, inspects, modifies, or overwrites existing restart files.
Default settings preserve 0.6.0 generated CP2K input text byte-for-byte.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .cp2k_data import cp2k_long_path
from .errors import KitError

SCF_GUESS_CHOICES = ("ATOMIC", "RESTART", "MOPAC", "CORE", "RANDOM")

RESTART_FIELDS = (
    "wfn_restart_write",
    "wfn_restart_backup_copies",
    "motion_restart_write",
    "motion_restart_backup_copies",
    "scf_guess",
    "wfn_restart_file",
)

WFN_RESTART_ONLY_FIELDS = (
    "wfn_restart_write",
    "wfn_restart_backup_copies",
    "scf_guess",
    "wfn_restart_file",
)


@dataclass(frozen=True)
class RestartConfig:
    """Resolved wavefunction and MOTION restart configuration."""

    wfn_restart_write: bool
    wfn_restart_backup_copies: int
    motion_restart_write: bool
    motion_restart_backup_copies: int
    scf_guess: str | None
    wfn_restart_file: str | None
    default_restart_filename: str
    optimizing: bool
    warnings: tuple[str, ...]


def validate_motion_restart(settings: Any, *, optimizing: bool) -> tuple[bool, int]:
    """Validate MOTION restart controls shared by DFT and GFN-xTB."""
    if type(settings.motion_restart_write) is not bool:
        raise KitError("motion_restart_write must be Boolean")
    if type(settings.motion_restart_backup_copies) is not int or settings.motion_restart_backup_copies < 0:
        raise KitError(
            f"Invalid integer motion_restart_backup_copies: {settings.motion_restart_backup_copies}"
        )
    if optimizing and not settings.motion_restart_write and settings.motion_restart_backup_copies != 0:
        raise KitError(
            "motion_restart_backup_copies cannot be nonzero when motion_restart_write is disabled"
        )
    return settings.motion_restart_write, settings.motion_restart_backup_copies


def resolve_restart_config(
    settings: Any,
    *,
    default_restart_filename: str,
    optimizing: bool,
) -> RestartConfig:
    """Validate and resolve WFN/MOTION restart writing, backup copies, and SCF_GUESS."""
    warnings: list[str] = []

    if type(settings.wfn_restart_write) is not bool:
        raise KitError("wfn_restart_write must be Boolean")
    if type(settings.wfn_restart_backup_copies) is not int or settings.wfn_restart_backup_copies < 0:
        raise KitError(
            f"Invalid integer wfn_restart_backup_copies: {settings.wfn_restart_backup_copies}"
        )
    if not settings.wfn_restart_write and settings.wfn_restart_backup_copies != 0:
        raise KitError(
            "wfn_restart_backup_copies cannot be nonzero when wfn_restart_write is disabled"
        )

    motion_write, motion_backups = validate_motion_restart(settings, optimizing=optimizing)

    scf_guess: str | None = settings.scf_guess
    if scf_guess is not None:
        if not isinstance(scf_guess, str) or scf_guess not in SCF_GUESS_CHOICES:
            raise KitError(f"Unsupported scf_guess: {scf_guess}")

    wfn_restart_file: str | None = settings.wfn_restart_file
    if wfn_restart_file is not None:
        if not isinstance(wfn_restart_file, str) or not wfn_restart_file.strip():
            raise KitError("wfn_restart_file must be a nonempty filename/path or null")
        cp2k_long_path(wfn_restart_file)
        if scf_guess != "RESTART":
            raise KitError(
                "wfn_restart_file requires explicit --scf-guess RESTART; "
                "SCF_GUESS is never changed silently"
            )

    if settings.wfn_restart_write:
        if settings.wfn_restart_backup_copies == 0:
            warnings.append(
                "SCF/PRINT/RESTART BACKUP_COPIES 0 disables wavefunction restart backups, "
                "not restart writing; archive existing wavefunctions before running in a reused directory."
            )
    else:
        warnings.append(
            "SCF/PRINT/RESTART is explicitly OFF; CP2K will not write wavefunction restart files."
        )

    if optimizing:
        if motion_write:
            if motion_backups == 0:
                warnings.append(
                    "MOTION/PRINT/RESTART BACKUP_COPIES 0 disables restart backup copies, "
                    "not restart writing; archive restart files before running in a reused directory."
                )
        else:
            warnings.append(
                "MOTION/PRINT/RESTART is explicitly OFF; CP2K will not write optimization restart checkpoints."
            )

    if scf_guess == "RESTART":
        target = wfn_restart_file or default_restart_filename
        warnings.append(
            f"SCF_GUESS RESTART requests reading wavefunction file {target}; "
            "cp2kkit does not open, validate, or verify basis/grid compatibility of existing restart files."
        )

    return RestartConfig(
        wfn_restart_write=settings.wfn_restart_write,
        wfn_restart_backup_copies=settings.wfn_restart_backup_copies,
        motion_restart_write=motion_write,
        motion_restart_backup_copies=motion_backups,
        scf_guess=scf_guess,
        wfn_restart_file=wfn_restart_file,
        default_restart_filename=default_restart_filename,
        optimizing=optimizing,
        warnings=tuple(warnings),
    )


def render_wfn_restart_file_lines(cfg: RestartConfig) -> list[str]:
    if cfg.wfn_restart_file is None:
        return []
    return [f"    WFN_RESTART_FILE_NAME {cp2k_long_path(cfg.wfn_restart_file)}"]


def render_scf_guess_lines(cfg: RestartConfig) -> list[str]:
    if cfg.scf_guess is None:
        return []
    return [f"      SCF_GUESS {cfg.scf_guess}"]


def render_scf_print_restart_lines(cfg: RestartConfig) -> list[str]:
    if not cfg.wfn_restart_write:
        return [
            "      &PRINT",
            "        &RESTART OFF",
            "        &END RESTART",
            "      &END PRINT",
        ]
    return [
        "      &PRINT",
        "        &RESTART",
        f"          BACKUP_COPIES {cfg.wfn_restart_backup_copies}",
        "        &END RESTART",
        "      &END PRINT",
    ]


def render_motion_print_restart_lines(motion_restart_write: bool, backup_copies: int) -> list[str]:
    if not motion_restart_write:
        return [
            "    &RESTART OFF",
            "    &END RESTART",
        ]
    return [
        "    &RESTART",
        f"      BACKUP_COPIES {backup_copies}",
        "    &END RESTART",
    ]


def restart_template_manifest(cfg: RestartConfig) -> dict[str, Any]:
    """Build backward-compatible restart_template manifest metadata."""
    active_restart = cfg.scf_guess == "RESTART"
    filename = cfg.wfn_restart_file if cfg.wfn_restart_file is not None else cfg.default_restart_filename
    return {
        "filename": filename,
        "scf_guess": cfg.scf_guess or "RESTART",
        "enabled": active_restart,
        "emitted": cfg.scf_guess is not None or cfg.wfn_restart_file is not None,
        "filename_emitted": cfg.wfn_restart_file is not None,
        "filename_commented": False,
        "guess_commented": False,
        "naming_basis": (
            "user-supplied WFN_RESTART_FILE_NAME (not opened or verified)"
            if cfg.wfn_restart_file is not None
            else "PROJECT and Gamma/non-Gamma default restart naming"
        ),
        "runtime_verified": False,
    }


def wavefunction_output_manifest(cfg: RestartConfig) -> dict[str, Any]:
    return {
        "restart_enabled": cfg.wfn_restart_write,
        "restart_backup_copies": cfg.wfn_restart_backup_copies if cfg.wfn_restart_write else None,
        "section": "FORCE_EVAL/DFT/SCF/PRINT/RESTART",
        "runtime_validated": False,
    }
