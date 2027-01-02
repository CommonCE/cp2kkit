"""SDK-free Agent tool facade: public contracts, budgets, and tool dispatch."""

from __future__ import annotations

from typing import Any

from ._agent_analysis import (
    analyze_band_structure_tool,
    analyze_dos_tool,
    assess_quality_tool,
    check_cube_tool,
    compute_thermochemistry_tool,
    compute_work_function_tool,
    discover_tool,
    inspect_structure_tool,
    parse_output_tool,
    parse_populations_tool,
    parse_vibration_tool,
)
from ._agent_common import (
    ERROR_CODES,
    MAX_AMBIGUOUS_CANDIDATES,
    MAX_AMBIGUOUS_VIBRATION_CANDIDATES,
    MAX_BAND_KPOINTS,
    MAX_BAND_SETS,
    MAX_DOS_FILES,
    MAX_DOS_SAMPLE_POINTS,
    MAX_EVIDENCE_LINES,
    MAX_INLINE_INPUT_TEXT_BYTES,
    MAX_POPULATION_ATOMS,
    MAX_POPULATION_TABLES,
    MAX_SEGMENTS,
    MAX_VIBRATION_MODES,
    MAX_WARNINGS,
    MAX_WORK_FUNCTION_PLANES,
    SAFE_CP2K_VERSION_RE,
    SAFE_PROJECT_RE,
    SAFE_RUN_TYPE_RE,
    SHA256_HEX_RE,
    TOOL_CONTRACT_VERSION,
    AgentBudgets,
    error_envelope,
    ok_envelope,
)
from ._agent_input import preview_input_tool, publish_input_tool
from ._agent_schemas import (
    ALLOWED_SETTINGS_FIELDS,
    FORBIDDEN_SETTINGS_FIELDS,
    TOOL_SPEC_BY_NAME,
    TOOL_SPECS,
    ToolSpec,
    visible_tool_specs,
)
from .agent_workspace import MAX_CUBE_BYTES, MAX_CUBE_VALUES, AgentToolError, WorkspaceRoot

__all__ = [
    "ALLOWED_SETTINGS_FIELDS",
    "ERROR_CODES",
    "FORBIDDEN_SETTINGS_FIELDS",
    "MAX_AMBIGUOUS_CANDIDATES",
    "MAX_AMBIGUOUS_VIBRATION_CANDIDATES",
    "MAX_BAND_KPOINTS",
    "MAX_BAND_SETS",
    "MAX_CUBE_BYTES",
    "MAX_CUBE_VALUES",
    "MAX_DOS_FILES",
    "MAX_DOS_SAMPLE_POINTS",
    "MAX_EVIDENCE_LINES",
    "MAX_INLINE_INPUT_TEXT_BYTES",
    "MAX_POPULATION_ATOMS",
    "MAX_POPULATION_TABLES",
    "MAX_SEGMENTS",
    "MAX_VIBRATION_MODES",
    "MAX_WARNINGS",
    "MAX_WORK_FUNCTION_PLANES",
    "SAFE_CP2K_VERSION_RE",
    "SAFE_PROJECT_RE",
    "SAFE_RUN_TYPE_RE",
    "SHA256_HEX_RE",
    "TOOL_CONTRACT_VERSION",
    "TOOL_SPECS",
    "TOOL_SPEC_BY_NAME",
    "ToolSpec",
    "error_envelope",
    "execute_tool",
    "ok_envelope",
    "visible_tool_specs",
]


def _current_budgets() -> AgentBudgets:
    """Snapshot module-level budgets dynamically so tests patching cp2kkit.agent.MAX_* take effect."""
    return AgentBudgets(
        max_segments=MAX_SEGMENTS,
        max_evidence_lines=MAX_EVIDENCE_LINES,
        max_ambiguous_candidates=MAX_AMBIGUOUS_CANDIDATES,
        max_vibration_modes=MAX_VIBRATION_MODES,
        max_ambiguous_vibration_candidates=MAX_AMBIGUOUS_VIBRATION_CANDIDATES,
        max_population_atoms=MAX_POPULATION_ATOMS,
        max_population_tables=MAX_POPULATION_TABLES,
        max_dos_files=MAX_DOS_FILES,
        max_dos_sample_points=MAX_DOS_SAMPLE_POINTS,
        max_band_sets=MAX_BAND_SETS,
        max_band_kpoints=MAX_BAND_KPOINTS,
        max_work_function_planes=MAX_WORK_FUNCTION_PLANES,
        max_inline_input_text_bytes=MAX_INLINE_INPUT_TEXT_BYTES,
        max_warnings=MAX_WARNINGS,
        max_cube_bytes=MAX_CUBE_BYTES,
        max_cube_values=MAX_CUBE_VALUES,
    )


def execute_tool(
    workspace: WorkspaceRoot,
    tool_name: str,
    arguments: Any,
    *,
    allow_publish: bool = False,
    data_root: WorkspaceRoot | None = None,
) -> dict[str, Any]:
    """Execute one known Agent tool and return its structured envelope.

    Raises KeyError for unknown tool names so the protocol adapter can map them
    to a JSON-RPC protocol error instead of a tool execution error.
    """
    if tool_name not in TOOL_SPEC_BY_NAME:
        raise KeyError(tool_name)
    budgets = _current_budgets()
    try:
        if tool_name == "cp2kkit_discover":
            return discover_tool(workspace, arguments, budgets=budgets)
        if tool_name == "cp2kkit_parse_output":
            return parse_output_tool(workspace, arguments, budgets=budgets)
        if tool_name == "cp2kkit_assess_quality":
            return assess_quality_tool(workspace, arguments, budgets=budgets)
        if tool_name == "cp2kkit_inspect_structure":
            return inspect_structure_tool(workspace, arguments, budgets=budgets)
        if tool_name == "cp2kkit_parse_vibration":
            return parse_vibration_tool(workspace, arguments, budgets=budgets)
        if tool_name == "cp2kkit_check_cube":
            return check_cube_tool(workspace, arguments, budgets=budgets)
        if tool_name == "cp2kkit_parse_populations":
            return parse_populations_tool(workspace, arguments, budgets=budgets)
        if tool_name == "cp2kkit_compute_thermochemistry":
            return compute_thermochemistry_tool(workspace, arguments, budgets=budgets)
        if tool_name == "cp2kkit_analyze_dos":
            return analyze_dos_tool(workspace, arguments, budgets=budgets)
        if tool_name == "cp2kkit_analyze_band_structure":
            return analyze_band_structure_tool(workspace, arguments, budgets=budgets)
        if tool_name == "cp2kkit_compute_work_function":
            return compute_work_function_tool(workspace, arguments, budgets=budgets)
        if tool_name == "cp2kkit_preview_input":
            return preview_input_tool(workspace, arguments, data_root=data_root, budgets=budgets)
        if tool_name == "cp2kkit_publish_input":
            return publish_input_tool(
                workspace,
                arguments,
                allow_publish=allow_publish,
                data_root=data_root,
                budgets=budgets,
            )
        raise KeyError(tool_name)
    except AgentToolError as exc:
        return error_envelope(exc.code, exc.message, exc.details)
