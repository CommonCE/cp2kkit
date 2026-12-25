"""SDK-free read-only Agent tool contracts, validation, and redacted projections."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from . import __version__
from .agent_workspace import (
    MAX_PATH_BYTES,
    AgentToolError,
    WorkspaceRoot,
)
from .discovery import classify_output_text
from .errors import ParseError
from .parser import parse_output_text
from .quality import quality_report

TOOL_CONTRACT_VERSION = "1.0.0"
MAX_SEGMENTS = 32
MAX_EVIDENCE_LINES = 24
MAX_AMBIGUOUS_CANDIDATES = 16

SAFE_PROJECT_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
SAFE_RUN_TYPE_RE = re.compile(r"^[A-Z0-9_]{1,32}$")
SAFE_CP2K_VERSION_RE = re.compile(
    r"^\s*CP2K\s+version\s+([0-9]+(?:\.[0-9]+){1,3})(?=\s|$|[(\[,;])",
    re.I,
)

ERROR_CODES = (
    "invalid_argument",
    "path_denied",
    "not_found",
    "io_error",
    "ambiguous_project",
    "parse_error",
    "source_changed",
    "limit_exceeded",
    "timeout",
    "busy",
)

_SOURCE_REF_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "path": {"type": "string", "minLength": 1},
        "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "size_bytes": {"type": "integer", "minimum": 0},
    },
    "required": ["path", "sha256", "size_bytes"],
    "additionalProperties": False,
}

_QUANTITY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "value": {"type": "number"},
        "unit": {"type": "string", "minLength": 1},
        "source": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "minLength": 1},
                "line": {"type": "integer", "minimum": 1},
            },
            "required": ["path", "line"],
            "additionalProperties": False,
        },
    },
    "required": ["value", "unit", "source"],
    "additionalProperties": False,
}

_ERROR_BRANCH_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "tool_contract_version": {"type": "string"},
        "toolkit_version": {"type": "string"},
        "ok": {"const": False},
        "error": {
            "type": "object",
            "properties": {
                "code": {"type": "string", "enum": list(ERROR_CODES)},
                "message": {"type": "string"},
                "details": {"type": "object"},
            },
            "required": ["code", "message", "details"],
            "additionalProperties": False,
        },
    },
    "required": ["tool_contract_version", "toolkit_version", "ok", "error"],
    "additionalProperties": False,
}


def _envelope_output_schema(data_schema: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "oneOf": [
            {
                "type": "object",
                "properties": {
                    "tool_contract_version": {"type": "string"},
                    "toolkit_version": {"type": "string"},
                    "ok": {"const": True},
                    "data": data_schema,
                },
                "required": ["tool_contract_version", "toolkit_version", "ok", "data"],
                "additionalProperties": False,
            },
            _ERROR_BRANCH_SCHEMA,
        ],
    }


_DISCOVER_INPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "directory": {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_PATH_BYTES,
            "description": "Workspace-relative POSIX directory path; omit or pass '.' for the workspace root.",
        }
    },
    "additionalProperties": False,
}

_FILE_INPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "path": {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_PATH_BYTES,
            "description": "Workspace-relative POSIX path to an explicit .out or .log CP2K output file.",
        }
    },
    "required": ["path"],
    "additionalProperties": False,
}

_DISCOVER_DATA_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "directory": {"type": "string", "minLength": 1},
        "projects": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": ["string", "null"]},
                    "name_status": {"type": "string", "enum": ["present", "missing", "redacted"]},
                    "outputs": {"type": "array", "items": _SOURCE_REF_SCHEMA},
                },
                "required": ["name", "name_status", "outputs"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["directory", "projects"],
    "additionalProperties": False,
}

_PARSE_DATA_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "source": _SOURCE_REF_SCHEMA,
        "software": {"const": "CP2K"},
        "software_version": {"type": ["string", "null"]},
        "project": {"type": ["string", "null"]},
        "project_status": {"type": "string", "enum": ["present", "missing", "redacted"]},
        "exit_status": {"type": "null"},
        "parser_warning_count": {"type": "integer", "minimum": 0},
        "segments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer", "minimum": 0},
                    "run_type": {"type": ["string", "null"]},
                    "started": {"type": "boolean"},
                    "completed": {"type": "boolean"},
                    "scf_converged": {"type": ["boolean", "null"]},
                    "geometry_converged": {"type": ["boolean", "null"]},
                    "energy_count": {"type": "integer", "minimum": 0},
                    "scf_record_count": {"type": "integer", "minimum": 0},
                    "optimization_step_count": {"type": "integer", "minimum": 0},
                    "last_observed_energy": {
                        "anyOf": [
                            {"type": "null"},
                            {
                                "type": "object",
                                "properties": {
                                    "index": {"type": "integer", "minimum": 1},
                                    "step": {"type": ["integer", "null"]},
                                    "quantity": _QUANTITY_SCHEMA,
                                    "scf_converged": {"type": ["boolean", "null"]},
                                    "scf_association": {
                                        "type": "string",
                                        "enum": ["preceding_summary", "ambiguous", "unknown"],
                                    },
                                },
                                "required": ["index", "step", "quantity", "scf_converged", "scf_association"],
                                "additionalProperties": False,
                            },
                        ]
                    },
                    "unparsed_energy_count": {"type": "integer", "minimum": 0},
                    "unparsed_optimization_count": {"type": "integer", "minimum": 0},
                },
                "required": [
                    "id",
                    "run_type",
                    "started",
                    "completed",
                    "scf_converged",
                    "geometry_converged",
                    "energy_count",
                    "scf_record_count",
                    "optimization_step_count",
                    "last_observed_energy",
                    "unparsed_energy_count",
                    "unparsed_optimization_count",
                ],
                "additionalProperties": False,
            },
        },
    },
    "required": [
        "source",
        "software",
        "software_version",
        "project",
        "project_status",
        "exit_status",
        "parser_warning_count",
        "segments",
    ],
    "additionalProperties": False,
}

_CRITERION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "value": {"type": ["number", "null"]},
        "limit": {"type": ["number", "null"]},
        "unit": {"type": ["string", "null"]},
        "converged": {"type": ["boolean", "null"]},
    },
    "required": ["value", "limit", "unit", "converged"],
    "additionalProperties": False,
}

_QUALITY_DATA_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "source": _SOURCE_REF_SCHEMA,
        "exit_status": {"type": "null"},
        "status": {"type": "string", "enum": ["passed", "not_passed"]},
        "parser_warning_count": {"type": "integer", "minimum": 0},
        "limitations": {"type": "array", "items": {"type": "string"}},
        "segments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "segment": {"type": "integer", "minimum": 0},
                    "run_type": {"type": ["string", "null"]},
                    "status": {"type": "string", "enum": ["passed", "failed", "incomplete_or_unknown"]},
                    "completed": {"type": "boolean"},
                    "electronic_converged": {"type": ["boolean", "null"]},
                    "geometry_converged": {"type": ["boolean", "null"]},
                    "geometry_required": {"type": "boolean"},
                    "energy_usable": {"type": "boolean"},
                    "reasons": {"type": "array", "items": {"type": "string"}},
                    "final_energy": {"anyOf": [{"type": "null"}, _QUANTITY_SCHEMA]},
                    "optimization_step_count": {"type": "integer", "minimum": 0},
                    "last_optimization_criteria": {
                        "anyOf": [
                            {"type": "null"},
                            {
                                "type": "object",
                                "properties": {
                                    "step": {"type": ["integer", "null"]},
                                    "all_cartesian_converged": {"type": ["boolean", "null"]},
                                    "all_observed_converged": {"type": ["boolean", "null"]},
                                    "criteria": {
                                        "type": "object",
                                        "additionalProperties": _CRITERION_SCHEMA,
                                    },
                                },
                                "required": [
                                    "step",
                                    "all_cartesian_converged",
                                    "all_observed_converged",
                                    "criteria",
                                ],
                                "additionalProperties": False,
                            },
                        ]
                    },
                    "evidence_lines": {"type": "array", "items": {"type": "integer", "minimum": 1}},
                    "evidence_lines_omitted": {"type": "integer", "minimum": 0},
                },
                "required": [
                    "segment",
                    "run_type",
                    "status",
                    "completed",
                    "electronic_converged",
                    "geometry_converged",
                    "geometry_required",
                    "energy_usable",
                    "reasons",
                    "final_energy",
                    "optimization_step_count",
                    "last_optimization_criteria",
                    "evidence_lines",
                    "evidence_lines_omitted",
                ],
                "additionalProperties": False,
            },
        },
    },
    "required": [
        "source",
        "exit_status",
        "status",
        "parser_warning_count",
        "limitations",
        "segments",
    ],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class ToolSpec:
    name: str
    title: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]


TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="cp2kkit_discover",
        title="Discover CP2K outputs",
        description=(
            "List readable CP2K .out/.log outputs in one workspace-relative directory level "
            "grouped deterministically by project name without selecting a winner."
        ),
        input_schema=_DISCOVER_INPUT_SCHEMA,
        output_schema=_envelope_output_schema(_DISCOVER_DATA_SCHEMA),
    ),
    ToolSpec(
        name="cp2kkit_parse_output",
        title="Parse CP2K output summary",
        description=(
            "Parse one explicit workspace-relative CP2K .out/.log file into bounded segmented "
            "observations with SHA-256 provenance, units, and line references."
        ),
        input_schema=_FILE_INPUT_SCHEMA,
        output_schema=_envelope_output_schema(_PARSE_DATA_SCHEMA),
    ),
    ToolSpec(
        name="cp2kkit_assess_quality",
        title="Assess CP2K output quality",
        description=(
            "Run conservative text-based completion, electronic, and geometry convergence checks "
            "on one explicit workspace-relative CP2K .out/.log file."
        ),
        input_schema=_FILE_INPUT_SCHEMA,
        output_schema=_envelope_output_schema(_QUALITY_DATA_SCHEMA),
    ),
)

TOOL_SPEC_BY_NAME: dict[str, ToolSpec] = {spec.name: spec for spec in TOOL_SPECS}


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


def _safe_project(raw_name: str | None) -> tuple[str | None, str]:
    if raw_name is None:
        return None, "missing"
    if SAFE_PROJECT_RE.fullmatch(raw_name):
        return raw_name, "present"
    return None, "redacted"


def _safe_version(raw_version: str | None) -> str | None:
    if not isinstance(raw_version, str):
        return None
    match = SAFE_CP2K_VERSION_RE.match(raw_version)
    if not match:
        return None
    return f"CP2K version {match[1]}"


def _safe_run_type(raw_run_type: str | None) -> str | None:
    if not isinstance(raw_run_type, str):
        return None
    if SAFE_RUN_TYPE_RE.fullmatch(raw_run_type):
        return raw_run_type
    return None


def _project_quantity(quantity: Any) -> dict[str, Any] | None:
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


def _validate_object_arguments(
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


def _discover_tool(workspace: WorkspaceRoot, arguments: Any) -> dict[str, Any]:
    args = _validate_object_arguments(arguments, allowed_keys=frozenset({"directory"}), required_keys=frozenset())
    raw_dir = args["directory"] if "directory" in args else "."
    rel_dir, snapshots = workspace.scan_output_directory(raw_dir, field="directory")
    groups: dict[str, list[dict[str, Any]]] = {}
    for snap in snapshots:
        classified = classify_output_text(snap.text, fallback_stem=PurePosixPath(snap.path).stem)
        if not classified.is_cp2k:
            continue
        if len(classified.project_names) > 1:
            safe_candidates: list[str] = []
            redacted_count = 0
            for candidate in classified.project_names:
                safe_name, status = _safe_project(candidate)
                if status == "present" and safe_name is not None:
                    safe_candidates.append(safe_name)
                else:
                    redacted_count += 1
            omitted_count = max(0, len(safe_candidates) - MAX_AMBIGUOUS_CANDIDATES)
            raise AgentToolError(
                "ambiguous_project",
                "Multiple project names found inside one output file",
                {
                    "path": snap.path,
                    "candidates": safe_candidates[:MAX_AMBIGUOUS_CANDIDATES],
                    "redacted_candidate_count": redacted_count,
                    "omitted_candidate_count": omitted_count,
                },
            )
        assert classified.project is not None
        groups.setdefault(classified.project, []).append(dict(snap.provenance))
    projects = []
    # Preserve distinct redacted project names by grouping on raw keys first.
    for raw_name in sorted(groups):
        safe_name, status = _safe_project(raw_name)
        projects.append({
            "name": safe_name,
            "name_status": status,
            "outputs": groups[raw_name],
        })
    return ok_envelope({"directory": rel_dir, "projects": projects})


def _parse_snapshot(workspace: WorkspaceRoot, arguments: Any):
    args = _validate_object_arguments(arguments, allowed_keys=frozenset({"path"}), required_keys=frozenset({"path"}))
    snapshot = workspace.read_output_file(args["path"], field="path")
    try:
        run = parse_output_text(snapshot.text, dict(snapshot.provenance))
    except ParseError as exc:
        details: dict[str, Any] = {"path": snapshot.path}
        if isinstance(exc.line, int) and exc.line >= 1:
            details["line"] = exc.line
        raise AgentToolError("parse_error", "Failed to parse CP2K output", details) from exc
    if len(run.segments) > MAX_SEGMENTS:
        raise AgentToolError(
            "limit_exceeded",
            "Parsed segment count exceeds fixed projection budget",
            {"path": snapshot.path, "limit": "max_segments", "budget": MAX_SEGMENTS},
        )
    return run


def _parse_output_tool(workspace: WorkspaceRoot, arguments: Any) -> dict[str, Any]:
    run = _parse_snapshot(workspace, arguments)
    safe_project, project_status = _safe_project(run.project)
    segments = []
    for seg in run.segments:
        last_energy = None
        if seg.last_observed_energy is not None:
            e = seg.last_observed_energy
            last_energy = {
                "index": e.index,
                "step": e.step,
                "quantity": _project_quantity(e.quantity),
                "scf_converged": e.scf_converged,
                "scf_association": e.scf_association,
            }
        segments.append({
            "id": seg.id,
            "run_type": _safe_run_type(seg.run_type),
            "started": seg.started,
            "completed": seg.completed,
            "scf_converged": seg.scf_converged,
            "geometry_converged": seg.geometry_converged,
            "energy_count": len(seg.energies),
            "scf_record_count": len(seg.scf_iterations),
            "optimization_step_count": len(seg.optimization_steps),
            "last_observed_energy": last_energy,
            "unparsed_energy_count": len(seg.unparsed_energy_records),
            "unparsed_optimization_count": len(seg.unparsed_optimization_records),
        })
    return ok_envelope({
        "source": dict(run.source),
        "software": run.software,
        "software_version": _safe_version(run.software_version),
        "project": safe_project,
        "project_status": project_status,
        "exit_status": run.exit_status,
        "parser_warning_count": len(run.parser_warnings),
        "segments": segments,
    })


def _assess_quality_tool(workspace: WorkspaceRoot, arguments: Any) -> dict[str, Any]:
    run = _parse_snapshot(workspace, arguments)
    report = quality_report(run)
    segments = []
    for seg in report["segments"]:
        unique_lines = sorted({
            item["line"]
            for item in seg["evidence"]
            if isinstance(item, dict) and type(item.get("line")) is int and item["line"] >= 1
        })
        evidence_lines = unique_lines[:MAX_EVIDENCE_LINES]
        omitted = max(0, len(unique_lines) - MAX_EVIDENCE_LINES)
        segments.append({
            "segment": seg["segment"],
            "run_type": _safe_run_type(seg["run_type"]),
            "status": seg["status"],
            "completed": seg["completed"],
            "electronic_converged": seg["electronic_converged"],
            "geometry_converged": seg["geometry_converged"],
            "geometry_required": seg["geometry_required"],
            "energy_usable": seg["energy_usable"],
            "reasons": list(seg["reasons"]),
            "final_energy": _project_quantity(seg["final_energy"]),
            "optimization_step_count": seg["optimization_step_count"],
            "last_optimization_criteria": seg["last_optimization_criteria"],
            "evidence_lines": evidence_lines,
            "evidence_lines_omitted": omitted,
        })
    return ok_envelope({
        "source": dict(report["source"]),
        "exit_status": report["exit_status"],
        "status": report["status"],
        "parser_warning_count": len(report["parser_warnings"]),
        "limitations": list(report["limitations"]),
        "segments": segments,
    })


_HANDLERS = {
    "cp2kkit_discover": _discover_tool,
    "cp2kkit_parse_output": _parse_output_tool,
    "cp2kkit_assess_quality": _assess_quality_tool,
}


def execute_tool(workspace: WorkspaceRoot, tool_name: str, arguments: Any) -> dict[str, Any]:
    """Execute one known read-only tool and return its structured envelope.

    Raises KeyError for unknown tool names so the protocol adapter can map them
    to a JSON-RPC protocol error instead of a tool execution error.
    """
    if tool_name not in _HANDLERS:
        raise KeyError(tool_name)
    try:
        return _HANDLERS[tool_name](workspace, arguments)
    except AgentToolError as exc:
        return error_envelope(exc.code, exc.message, exc.details)
