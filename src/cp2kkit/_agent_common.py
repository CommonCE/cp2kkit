"""Shared constants, budgets, envelopes, validation, and redaction helpers for Agent tools."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

from . import __version__
from .agent_workspace import MAX_CUBE_BYTES, MAX_CUBE_VALUES, AgentToolError

TOOL_CONTRACT_VERSION = "1.3.0"
MAX_SEGMENTS = 32
MAX_EVIDENCE_LINES = 24
MAX_AMBIGUOUS_CANDIDATES = 16
MAX_VIBRATION_MODES = 512
MAX_AMBIGUOUS_VIBRATION_CANDIDATES = 16
MAX_POPULATION_ATOMS = 512
MAX_POPULATION_TABLES = 64
MAX_DOS_FILES = 16
MAX_DOS_SAMPLE_POINTS = 256
MAX_BAND_SETS = 16
MAX_BAND_KPOINTS = 512
MAX_WORK_FUNCTION_PLANES = 256
MAX_INLINE_INPUT_TEXT_BYTES = 96 * 1024
MAX_WARNINGS = 64

SAFE_PROJECT_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
SAFE_RUN_TYPE_RE = re.compile(r"^[A-Z0-9_]{1,32}$")
SAFE_CP2K_VERSION_RE = re.compile(
    r"^\s*CP2K\s+version\s+([0-9]+(?:\.[0-9]+){1,3})(?=\s|$|[(\[,;])",
    re.I,
)
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")

ERROR_CODES = (
    "invalid_argument",
    "path_denied",
    "not_found",
    "io_error",
    "ambiguous_project",
    "ambiguous_vibration",
    "parse_error",
    "validation_error",
    "output_exists",
    "write_disabled",
    "unsupported_filesystem",
    "source_changed",
    "limit_exceeded",
    "timeout",
    "busy",
)


@dataclass(frozen=True)
class AgentBudgets:
    """Bounded projection and streaming limits passed from the agent facade."""

    max_segments: int = MAX_SEGMENTS
    max_evidence_lines: int = MAX_EVIDENCE_LINES
    max_ambiguous_candidates: int = MAX_AMBIGUOUS_CANDIDATES
    max_vibration_modes: int = MAX_VIBRATION_MODES
    max_ambiguous_vibration_candidates: int = MAX_AMBIGUOUS_VIBRATION_CANDIDATES
    max_population_atoms: int = MAX_POPULATION_ATOMS
    max_population_tables: int = MAX_POPULATION_TABLES
    max_dos_files: int = MAX_DOS_FILES
    max_dos_sample_points: int = MAX_DOS_SAMPLE_POINTS
    max_band_sets: int = MAX_BAND_SETS
    max_band_kpoints: int = MAX_BAND_KPOINTS
    max_work_function_planes: int = MAX_WORK_FUNCTION_PLANES
    max_inline_input_text_bytes: int = MAX_INLINE_INPUT_TEXT_BYTES
    max_warnings: int = MAX_WARNINGS
    max_cube_bytes: int = MAX_CUBE_BYTES
    max_cube_values: int = MAX_CUBE_VALUES


DEFAULT_BUDGETS = AgentBudgets()


def ok_envelope(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "tool_contract_version": TOOL_CONTRACT_VERSION,
        "toolkit_version": __version__,
        "ok": True,
        "data": data,
    }


def error_envelope(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "tool_contract_version": TOOL_CONTRACT_VERSION,
        "toolkit_version": __version__,
        "ok": False,
        "error": {
            "code": code,
            "message": message,
            "details": {} if details is None else dict(details),
        },
    }


def safe_project(raw_name: str | None) -> tuple[str | None, str]:
    if raw_name is None:
        return None, "missing"
    if SAFE_PROJECT_RE.fullmatch(raw_name):
        return raw_name, "present"
    return None, "redacted"


def safe_version(raw_version: str | None) -> str | None:
    if not isinstance(raw_version, str):
        return None
    match = SAFE_CP2K_VERSION_RE.match(raw_version)
    if not match:
        return None
    return f"CP2K version {match[1]}"


def safe_run_type(raw_run_type: str | None) -> str | None:
    if not isinstance(raw_run_type, str):
        return None
    if SAFE_RUN_TYPE_RE.fullmatch(raw_run_type):
        return raw_run_type
    return None


def project_quantity(quantity: Any) -> dict[str, Any] | None:
    if quantity is None:
        return None
    if isinstance(quantity, dict):
        source = quantity["source"]
        return {
            "value": quantity["value"],
            "unit": quantity["unit"],
            "source": {"path": source["path"], "line": source["line"]},
        }
    return {
        "value": quantity.value,
        "unit": quantity.unit,
        "source": {"path": quantity.source.path, "line": quantity.source.line},
    }


def validate_object_arguments(
    arguments: Any,
    *,
    allowed_keys: frozenset[str],
    required_keys: frozenset[str],
) -> dict[str, Any]:
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        raise AgentToolError("invalid_argument", "Tool arguments must be a JSON object", {})
    unknown = sorted(key for key in arguments if key not in allowed_keys)
    if unknown:
        raise AgentToolError("invalid_argument", "Unknown tool argument", {"field": "arguments"})
    for key in sorted(required_keys):
        if key not in arguments:
            raise AgentToolError("invalid_argument", "Missing required tool argument", {"field": key})
    return arguments


def require_int(value: Any, *, field: str, minimum: int | None = None) -> int:
    if type(value) is not int:
        raise AgentToolError("invalid_argument", f"Expected integer for {field}", {"field": field})
    if minimum is not None and value < minimum:
        raise AgentToolError("invalid_argument", f"Integer for {field} is below minimum {minimum}", {"field": field})
    return value


def require_finite_number(value: Any, *, field: str, minimum: float | None = None) -> float:
    if type(value) not in (int, float):
        raise AgentToolError("invalid_argument", f"Expected finite number for {field}", {"field": field})
    try:
        numeric = float(value)
    except OverflowError as exc:
        raise AgentToolError("invalid_argument", f"Number out of range for {field}", {"field": field}) from exc
    if not math.isfinite(numeric):
        raise AgentToolError("invalid_argument", f"Expected finite number for {field}", {"field": field})
    if minimum is not None and numeric < minimum:
        raise AgentToolError("invalid_argument", f"Number for {field} is below minimum {minimum}", {"field": field})
    return numeric


def scrub_host_prefix(text: str, data_dir_path: str | None) -> str:
    if not data_dir_path:
        return text
    prefix = data_dir_path.rstrip("/")
    if prefix and prefix in text:
        return text.replace(prefix + "/", "").replace(prefix, "<cp2k_data_dir>")
    return text


def scrub_manifest_paths(obj: Any, data_dir_path: str | None) -> Any:
    """Recursively strip pinned host data_dir prefixes before serializing a workspace JSON sidecar."""
    if isinstance(obj, dict):
        cleaned = {}
        for k, v in obj.items():
            if k == "data_dir":
                cleaned[k] = None
            else:
                cleaned[k] = scrub_manifest_paths(v, data_dir_path)
        return cleaned
    if isinstance(obj, list):
        return [scrub_manifest_paths(item, data_dir_path) for item in obj]
    if isinstance(obj, str) and data_dir_path:
        return scrub_host_prefix(obj, data_dir_path)
    return obj


def bounded_warnings(
    warnings: list[str] | tuple[str, ...],
    *,
    max_warnings: int = MAX_WARNINGS,
) -> tuple[list[str], int]:
    items = list(warnings)
    if len(items) <= max_warnings:
        return items, 0
    return items[:max_warnings], len(items) - max_warnings
