"""SDK-free Agent tool contracts, validation, redacted projections, and guarded publication."""

from __future__ import annotations

import copy
import math
import re
from collections import Counter
from dataclasses import asdict, dataclass, replace
from pathlib import Path, PurePosixPath
from typing import Any

from . import __version__
from .agent_workspace import (
    MAX_CUBE_BYTES,
    MAX_CUBE_VALUES,
    MAX_LINE_BYTES,
    MAX_PATH_BYTES,
    AgentToolError,
    WorkspaceRoot,
    validate_relative_path,
)
from .cube import (
    DIALECTS,
    SCALAR_TYPES,
    SCALAR_UNITS,
    CubeOptions,
    CubeReader,
    Statistics,
    determinant,
)
from .density_workflow import DensityDifferencePlan, bundle_paths
from .discovery import classify_output_text
from .errors import KitError, ParseError
from .inputgen import (
    InputSettings,
    build_manifest,
    plan_output_files,
    prepare_input,
    render_input,
)
from .parser import parse_output_text
from .quality import quality_report
from .structure import read_structure_text, read_xyz_frames_text
from .vibration_results import AmbiguousVibration, parse_vibration_text

TOOL_CONTRACT_VERSION = "1.1.0"
MAX_SEGMENTS = 32
MAX_EVIDENCE_LINES = 24
MAX_AMBIGUOUS_CANDIDATES = 16
MAX_VIBRATION_MODES = 512
MAX_AMBIGUOUS_VIBRATION_CANDIDATES = 16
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

# Host-path or custom-library fields forbidden in untrusted MCP tool arguments.
FORBIDDEN_SETTINGS_FIELDS = frozenset({
    "data_dir",
    "basis_files",
    "potential_files",
    "aux_basis_files",
    "custom_basis_file",
    "custom_basis_name",
    "custom_potential_file",
    "custom_potential_name",
})

ALLOWED_SETTINGS_FIELDS = frozenset(InputSettings.__dataclass_fields__) - FORBIDDEN_SETTINGS_FIELDS

_KNOWN_CP2K_DATA_FILES = (
    "BASIS_MOLOPT",
    "BASIS_MOLOPT_UCL",
    "BASIS_MOLOPT_UZH",
    "BASIS_ADMM_UZH",
    "BASIS_SET",
    "EMSL_BASIS_SETS",
    "ALL_BASIS_SETS",
    "GTH_POTENTIALS",
    "POTENTIAL_UZH",
    "ALL_POTENTIALS",
    "POTENTIAL",
    "t_c_g.dat",
    "dftd3.dat",
    "rVV10_kernel_table.dat",
    "LMKLL_kernel_table.dat",
    "xTB_parameters",
    "xTB0_parameters",
    "xTB1_parameters",
)

_STRING_SETTINGS = frozenset({
    "run_type",
    "functional",
    "basis",
    "dispersion",
    "scf",
    "optimizer",
    "cp2k_version",
    "gapw_profile",
    "trajectory_format",
    "fixed_atoms",
    "fragment_a_indices",
    "method",
    "aux_basis",
    "ri_basis_size",
    "ri_metric",
    "admm_variant",
})
_NULLABLE_STRING_SETTINGS = frozenset({
    "project",
    "periodic",
    "poisson_solver",
    "ot_algorithm",
    "admm_purification",
})
_BOOL_SETTINGS = frozenset({
    "electron_density",
    "spin_density",
    "allow_pbe_potential",
    "libxc_available",
    "write_json",
    "density_difference",
    "tblite_available",
    "admm",
    "ri_hfx",
    "hartree_potential",
    "mo_cubes",
})
_INT_SETTINGS = frozenset({
    "charge",
    "max_outer_scf",
    "max_iter",
    "hf_memory",
    "ri_memory_cut",
    "mo_nhomo",
    "mo_nlumo",
})
_NULLABLE_INT_SETTINGS = frozenset({
    "multiplicity",
    "max_scf",
    "added_mos",
    "fragment_a_charge",
    "fragment_a_multiplicity",
    "fragment_b_charge",
    "fragment_b_multiplicity",
})
_FLOAT_SETTINGS = frozenset({
    "vacuum",
    "cutoff",
    "rel_cutoff",
    "pressure",
    "trust_radius",
    "xtb_accuracy",
    "hf_eps_schwarz",
    "ri_eps_filter",
})
_NULLABLE_FLOAT_SETTINGS = frozenset({
    "eps_scf",
    "smearing",
    "hf_cutoff_radius",
    "pbeh_fraction",
    "ri_cutoff_radius",
    "vibration_displacement_bohr",
})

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

_DATA_SOURCE_REF_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "key": {"type": "string", "minLength": 1},
        "path": {"type": "string", "minLength": 1},
        "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "size_bytes": {"type": "integer", "minimum": 0},
    },
    "required": ["key", "path", "sha256", "size_bytes"],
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

_INSPECT_STRUCTURE_INPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "path": {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_PATH_BYTES,
            "description": "Workspace-relative POSIX path to a supported structure file (.xyz, .extxyz, .restart, .gjf, .com, .cif, .vasp, .poscar, POSCAR, CONTCAR).",
        },
        "frame": {
            "type": "integer",
            "description": "Optional XYZ frame index (default -1 for the last frame; XYZ/extXYZ only).",
        },
    },
    "required": ["path"],
    "additionalProperties": False,
}

_PARSE_VIBRATION_INPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "path": {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_PATH_BYTES,
            "description": "Workspace-relative POSIX path to an explicit .out or .log CP2K vibration output file.",
        },
        "segment": {
            "type": "integer",
            "minimum": 1,
            "description": "Optional 1-based segment selector when multiple vibration analyses appear in one output.",
        },
        "block": {
            "type": "integer",
            "minimum": 1,
            "description": "Optional 1-based normal-mode block selector within the selected segment.",
        },
        "zero_threshold_cm_1": {
            "type": "number",
            "minimum": 0.0,
            "description": "Optional nonnegative near-zero frequency threshold in cm^-1 (default 0.0).",
        },
    },
    "required": ["path"],
    "additionalProperties": False,
}

_CHECK_CUBE_INPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "path": {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_PATH_BYTES,
            "description": "Workspace-relative POSIX path to an explicit .cube scalar volumetric file.",
        },
        "dialect": {
            "type": "string",
            "enum": list(DIALECTS),
            "description": "Optional CUBE producer dialect interpretation (default 'auto').",
        },
        "length_unit": {
            "type": ["string", "null"],
            "enum": ["bohr", "angstrom", None],
            "description": "Optional explicit spatial length unit assertion ('bohr' or 'angstrom').",
        },
        "scalar_type": {
            "type": "string",
            "enum": list(SCALAR_TYPES),
            "description": "Optional explicit scalar field meaning assertion (default 'auto').",
        },
        "scalar_unit": {
            "type": "string",
            "enum": list(SCALAR_UNITS),
            "description": "Optional explicit scalar field unit assertion (default 'auto').",
        },
    },
    "required": ["path"],
    "additionalProperties": False,
}


def _settings_input_schema() -> dict[str, Any]:
    props: dict[str, Any] = {}
    for key in sorted(_STRING_SETTINGS):
        props[key] = {"type": "string"}
    for key in sorted(_NULLABLE_STRING_SETTINGS):
        props[key] = {"type": ["string", "null"]}
    for key in sorted(_BOOL_SETTINGS):
        props[key] = {"type": "boolean"}
    for key in sorted(_INT_SETTINGS):
        props[key] = {"type": "integer"}
    for key in sorted(_NULLABLE_INT_SETTINGS):
        props[key] = {"type": ["integer", "null"]}
    for key in sorted(_FLOAT_SETTINGS):
        props[key] = {"type": "number"}
    for key in sorted(_NULLABLE_FLOAT_SETTINGS):
        props[key] = {"type": ["number", "null"]}
    props["cell"] = {
        "anyOf": [
            {"type": "null"},
            {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
        ]
    }
    props["kpoints"] = {
        "type": "array",
        "items": {"type": "integer", "minimum": 1},
        "minItems": 3,
        "maxItems": 3,
    }
    props["cube_stride"] = {
        "anyOf": [
            {"type": "null"},
            {"type": "array", "items": {"type": "integer", "minimum": 1}, "minItems": 3, "maxItems": 3},
        ]
    }
    props["dft_plus_u"] = {
        "type": "array",
        "items": {
            "type": "array",
            "minItems": 3,
            "maxItems": 3,
        },
    }
    props["magnetism"] = {
        "anyOf": [
            {"type": "null"},
            {
                "type": "array",
                "items": {
                    "type": "array",
                    "minItems": 2,
                    "maxItems": 2,
                },
            },
        ]
    }
    props["basis_overrides"] = {
        "type": "array",
        "items": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 2,
            "maxItems": 2,
        },
    }
    return {
        "type": "object",
        "properties": props,
        "additionalProperties": False,
        "description": "Semantic cp2kkit InputSettings fields (host filesystem path overrides are rejected).",
    }


_SETTINGS_INPUT_SCHEMA = _settings_input_schema()

_PREVIEW_INPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "structure_path": {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_PATH_BYTES,
            "description": "Workspace-relative POSIX path to the source structure file.",
        },
        "frame": {
            "type": "integer",
            "description": "Optional XYZ frame index (default -1; XYZ/extXYZ only).",
        },
        "settings": _SETTINGS_INPUT_SCHEMA,
        "output_path": {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_PATH_BYTES,
            "description": "Optional workspace-relative .inp target path for read-only planned file and collision preview.",
        },
        "include_input_text": {
            "type": "boolean",
            "description": "Include rendered primary CP2K input text in the response (default true, subject to wire budget).",
        },
    },
    "required": ["structure_path"],
    "additionalProperties": False,
}

_PUBLISH_INPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "structure_path": {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_PATH_BYTES,
            "description": "Workspace-relative POSIX path to the source structure file.",
        },
        "output_path": {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_PATH_BYTES,
            "description": "Workspace-relative .inp destination path inside an existing workspace directory; existing targets are refused.",
        },
        "frame": {
            "type": "integer",
            "description": "Optional XYZ frame index (default -1; XYZ/extXYZ only).",
        },
        "expected_source_sha256": {
            "type": "string",
            "pattern": "^[0-9a-f]{64}$",
            "description": "Optional SHA-256 precondition from a prior preview; publication fails with source_changed on mismatch.",
        },
        "settings": _SETTINGS_INPUT_SCHEMA,
    },
    "required": ["structure_path", "output_path"],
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

_VEC3_SCHEMA: dict[str, Any] = {
    "type": "array",
    "items": {"type": "number"},
    "minItems": 3,
    "maxItems": 3,
}

_MAT3_SCHEMA: dict[str, Any] = {
    "type": "array",
    "items": _VEC3_SCHEMA,
    "minItems": 3,
    "maxItems": 3,
}

_INSPECT_STRUCTURE_DATA_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "source": _SOURCE_REF_SCHEMA,
        "format": {"type": "string", "enum": ["xyz", "restart", "gjf", "cif", "poscar"]},
        "frame": {"type": ["integer", "null"]},
        "frame_count": {"type": ["integer", "null"]},
        "atom_count": {"type": "integer", "minimum": 1},
        "element_counts": {
            "type": "object",
            "additionalProperties": {"type": "integer", "minimum": 1},
        },
        "cell": {"anyOf": [{"type": "null"}, _MAT3_SCHEMA]},
        "cell_unit": {"const": "angstrom"},
        "pbc": {
            "anyOf": [
                {"type": "null"},
                {"type": "array", "items": {"type": "boolean"}, "minItems": 3, "maxItems": 3},
            ]
        },
        "cell_volume_angstrom3": {"type": ["number", "null"]},
        "bounding_box_angstrom": {
            "type": "object",
            "properties": {
                "min": _VEC3_SCHEMA,
                "max": _VEC3_SCHEMA,
                "span": _VEC3_SCHEMA,
            },
            "required": ["min", "max", "span"],
            "additionalProperties": False,
        },
        "coordinate_unit": {"const": "angstrom"},
        "has_selective_dynamics": {"type": "boolean"},
    },
    "required": [
        "source",
        "format",
        "frame",
        "frame_count",
        "atom_count",
        "element_counts",
        "cell",
        "cell_unit",
        "pbc",
        "cell_volume_angstrom3",
        "bounding_box_angstrom",
        "coordinate_unit",
        "has_selective_dynamics",
    ],
    "additionalProperties": False,
}

_PARSE_VIBRATION_DATA_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "source": _SOURCE_REF_SCHEMA,
        "software": {"const": "CP2K"},
        "software_version": {"type": ["string", "null"]},
        "run_type": {"type": ["string", "null"]},
        "segment": {"type": "integer", "minimum": 1},
        "block": {"type": "integer", "minimum": 1},
        "status": {"type": "string", "enum": ["complete", "incomplete"]},
        "complete": {"type": "boolean"},
        "strict_passed": {"type": "boolean"},
        "exit_status": {"type": "null"},
        "electronic_converged": {"type": "null"},
        "stationary_point": {"type": "null"},
        "periodicity": {"type": ["string", "null"]},
        "rotovibrational_vectors": {"type": ["integer", "null"]},
        "zero_threshold_cm_1": {"type": "number", "minimum": 0.0},
        "frequency_unit": {"const": "cm^-1"},
        "counts": {
            "type": "object",
            "properties": {
                "observed": {"type": "integer", "minimum": 0},
                "raw_negative": {"type": "integer", "minimum": 0},
                "negative": {"type": "integer", "minimum": 0},
                "near_zero": {"type": "integer", "minimum": 0},
                "positive": {"type": "integer", "minimum": 0},
            },
            "required": ["observed", "raw_negative", "negative", "near_zero", "positive"],
            "additionalProperties": False,
        },
        "expected_mode_count_from_diagnostic": {"type": ["integer", "null"]},
        "displacement_atom_count": {"type": "integer", "minimum": 0},
        "scf_summaries": {
            "type": "object",
            "properties": {
                "converged": {"type": "integer", "minimum": 0},
                "not_converged": {"type": "integer", "minimum": 0},
            },
            "required": ["converged", "not_converged"],
            "additionalProperties": False,
        },
        "reference_electronic_energy": {"anyOf": [{"type": "null"}, _QUANTITY_SCHEMA]},
        "diagnostic_count": {"type": "integer", "minimum": 0},
        "warning_count": {"type": "integer", "minimum": 0},
        "modes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ordinal": {"type": "integer", "minimum": 1},
                    "mode_id": {"type": ["integer", "null"]},
                    "frequency_cm_1": {"type": "number"},
                    "classification": {"type": "string", "enum": ["negative", "near_zero", "positive"]},
                    "line": {"type": "integer", "minimum": 1},
                },
                "required": ["ordinal", "mode_id", "frequency_cm_1", "classification", "line"],
                "additionalProperties": False,
            },
        },
    },
    "required": [
        "source",
        "software",
        "software_version",
        "run_type",
        "segment",
        "block",
        "status",
        "complete",
        "strict_passed",
        "exit_status",
        "electronic_converged",
        "stationary_point",
        "periodicity",
        "rotovibrational_vectors",
        "zero_threshold_cm_1",
        "frequency_unit",
        "counts",
        "expected_mode_count_from_diagnostic",
        "displacement_atom_count",
        "scf_summaries",
        "reference_electronic_energy",
        "diagnostic_count",
        "warning_count",
        "modes",
    ],
    "additionalProperties": False,
}

_INTEGRAL_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "value": {"type": "number"},
        "unit": {"type": "string"},
        "quantity": {"type": "string"},
        "convention": {"type": "string"},
    },
    "required": ["value", "unit", "quantity", "convention"],
    "additionalProperties": False,
}

_CHECK_CUBE_DATA_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "source": _SOURCE_REF_SCHEMA,
        "dialect": {"type": "string"},
        "atom_count": {"type": "integer", "minimum": 0},
        "shape": {"type": "array", "items": {"type": "integer", "minimum": 1}, "minItems": 3, "maxItems": 3},
        "signed_counts": {"type": "array", "items": {"type": "integer"}, "minItems": 3, "maxItems": 3},
        "expected_value_count": {"type": "integer", "minimum": 1},
        "origin": _VEC3_SCHEMA,
        "vectors": _MAT3_SCHEMA,
        "length_unit": {"type": ["string", "null"]},
        "voxel_volume": {
            "type": "object",
            "properties": {
                "value": {"type": "number"},
                "unit": {"type": "string"},
            },
            "required": ["value", "unit"],
            "additionalProperties": False,
        },
        "scalar_type": {"type": "string"},
        "scalar_unit": {"type": "string"},
        "orbital_header": {"type": ["object", "null"]},
        "potential_convention": {"type": ["object", "null"]},
        "traversal": {"type": "string"},
        "statistics": {
            "type": "object",
            "properties": {
                "value_count": {"type": "integer", "minimum": 0},
                "minimum": {"type": ["number", "null"]},
                "maximum": {"type": ["number", "null"]},
                "sum": {"type": "number"},
                "sum_unit": {"type": "string"},
                "integral": _INTEGRAL_SCHEMA,
                "positive_integral": _INTEGRAL_SCHEMA,
                "negative_integral": _INTEGRAL_SCHEMA,
            },
            "required": [
                "value_count",
                "minimum",
                "maximum",
                "sum",
                "sum_unit",
                "integral",
                "positive_integral",
                "negative_integral",
            ],
            "additionalProperties": False,
        },
        "warning_count": {"type": "integer", "minimum": 0},
        "validation": {
            "type": "object",
            "properties": {
                "format_valid": {"const": True},
                "calculation_settings_verified": {"const": False},
                "real_cp2k_runtime_validated": {"const": False},
            },
            "required": [
                "format_valid",
                "calculation_settings_verified",
                "real_cp2k_runtime_validated",
            ],
            "additionalProperties": False,
        },
    },
    "required": [
        "source",
        "dialect",
        "atom_count",
        "shape",
        "signed_counts",
        "expected_value_count",
        "origin",
        "vectors",
        "length_unit",
        "voxel_volume",
        "scalar_type",
        "scalar_unit",
        "orbital_header",
        "potential_convention",
        "traversal",
        "statistics",
        "warning_count",
        "validation",
    ],
    "additionalProperties": False,
}

_PLANNED_FILE_PREVIEW_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "path": {"type": "string", "minLength": 1},
        "kind": {
            "type": "string",
            "enum": ["cp2k_input", "fragment_a_input", "fragment_b_input", "atom_map_csv", "manifest_json"],
        },
        "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "size_bytes": {"type": "integer", "minimum": 0},
        "exists": {"type": "boolean"},
        "parent_exists": {"type": "boolean"},
    },
    "required": ["path", "kind", "sha256", "size_bytes", "exists", "parent_exists"],
    "additionalProperties": False,
}

_PUBLISHED_FILE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "path": {"type": "string", "minLength": 1},
        "kind": {
            "type": "string",
            "enum": ["cp2k_input", "fragment_a_input", "fragment_b_input", "atom_map_csv", "manifest_json"],
        },
        "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "size_bytes": {"type": "integer", "minimum": 0},
    },
    "required": ["path", "kind", "sha256", "size_bytes"],
    "additionalProperties": False,
}

_PREVIEW_INPUT_DATA_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "source": _SOURCE_REF_SCHEMA,
        "data_dir_configured": {"type": "boolean"},
        "data_sources": {"type": "array", "items": _DATA_SOURCE_REF_SCHEMA},
        "plan_kind": {"type": "string", "enum": ["dft", "xtb", "density_difference"]},
        "method": {"type": "string"},
        "run_type": {"type": "string"},
        "target_software": {"const": "CP2K"},
        "target_version": {"type": "string"},
        "project": {"type": "string"},
        "data_validation": {"type": "string"},
        "runtime_validated": {"const": False},
        "input_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "input_size_bytes": {"type": "integer", "minimum": 0},
        "input_text": {"type": ["string", "null"]},
        "effective_settings": {"type": "object"},
        "emitted_data_files": {"type": "object"},
        "output_path": {"type": ["string", "null"]},
        "planned_files": {"type": "array", "items": _PLANNED_FILE_PREVIEW_SCHEMA},
        "warnings": {"type": "array", "items": {"type": "string"}},
        "warnings_omitted": {"type": "integer", "minimum": 0},
    },
    "required": [
        "source",
        "data_dir_configured",
        "data_sources",
        "plan_kind",
        "method",
        "run_type",
        "target_software",
        "target_version",
        "project",
        "data_validation",
        "runtime_validated",
        "input_sha256",
        "input_size_bytes",
        "input_text",
        "effective_settings",
        "emitted_data_files",
        "output_path",
        "planned_files",
        "warnings",
        "warnings_omitted",
    ],
    "additionalProperties": False,
}

_PUBLISH_INPUT_DATA_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "source": _SOURCE_REF_SCHEMA,
        "data_dir_configured": {"type": "boolean"},
        "data_sources": {"type": "array", "items": _DATA_SOURCE_REF_SCHEMA},
        "plan_kind": {"type": "string", "enum": ["dft", "xtb", "density_difference"]},
        "method": {"type": "string"},
        "run_type": {"type": "string"},
        "target_software": {"const": "CP2K"},
        "target_version": {"type": "string"},
        "project": {"type": "string"},
        "data_validation": {"type": "string"},
        "runtime_validated": {"const": False},
        "input_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "published_files": {"type": "array", "items": _PUBLISHED_FILE_SCHEMA},
        "atomic_multi_file_guarantee": {"const": False},
        "warnings": {"type": "array", "items": {"type": "string"}},
        "warnings_omitted": {"type": "integer", "minimum": 0},
    },
    "required": [
        "source",
        "data_dir_configured",
        "data_sources",
        "plan_kind",
        "method",
        "run_type",
        "target_software",
        "target_version",
        "project",
        "data_validation",
        "runtime_validated",
        "input_sha256",
        "published_files",
        "atomic_multi_file_guarantee",
        "warnings",
        "warnings_omitted",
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
    read_only: bool = True
    destructive: bool = False
    idempotent: bool = True
    open_world: bool = False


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
    ToolSpec(
        name="cp2kkit_inspect_structure",
        title="Inspect structure summary",
        description=(
            "Inspect one workspace-relative structure file (.xyz, .extxyz, .restart, .gjf, .com, "
            ".cif, .vasp, .poscar, POSCAR, CONTCAR) and return bounded stoichiometry, cell, and PBC metadata."
        ),
        input_schema=_INSPECT_STRUCTURE_INPUT_SCHEMA,
        output_schema=_envelope_output_schema(_INSPECT_STRUCTURE_DATA_SCHEMA),
    ),
    ToolSpec(
        name="cp2kkit_parse_vibration",
        title="Parse CP2K vibration table",
        description=(
            "Observe CP2K 2026.2 Cartesian normal-mode frequencies, completeness, and counts "
            "from one explicit workspace-relative .out/.log file."
        ),
        input_schema=_PARSE_VIBRATION_INPUT_SCHEMA,
        output_schema=_envelope_output_schema(_PARSE_VIBRATION_DATA_SCHEMA),
    ),
    ToolSpec(
        name="cp2kkit_check_cube",
        title="Check scalar CUBE metadata and statistics",
        description=(
            "Stream-validate one workspace-relative .cube file under fixed byte and voxel budgets, "
            "returning redacted grid metadata, unit/sign interpretation, and compensated statistics."
        ),
        input_schema=_CHECK_CUBE_INPUT_SCHEMA,
        output_schema=_envelope_output_schema(_CHECK_CUBE_DATA_SCHEMA),
    ),
    ToolSpec(
        name="cp2kkit_preview_input",
        title="Preview CP2K input without writing",
        description=(
            "Validate settings and render a deterministic CP2K input preview from a workspace structure "
            "with zero filesystem writes, optionally pre-checking target paths."
        ),
        input_schema=_PREVIEW_INPUT_SCHEMA,
        output_schema=_envelope_output_schema(_PREVIEW_INPUT_DATA_SCHEMA),
    ),
    ToolSpec(
        name="cp2kkit_publish_input",
        title="Publish new CP2K input files exclusively",
        description=(
            "Validate, render, and exclusively publish new CP2K input files (never overwriting existing "
            "targets) after re-verifying source identity. Requires --allow-publish on server startup."
        ),
        input_schema=_PUBLISH_INPUT_SCHEMA,
        output_schema=_envelope_output_schema(_PUBLISH_INPUT_DATA_SCHEMA),
        read_only=False,
        destructive=False,
        idempotent=False,
        open_world=False,
    ),
)

TOOL_SPEC_BY_NAME: dict[str, ToolSpec] = {spec.name: spec for spec in TOOL_SPECS}


def visible_tool_specs(*, allow_publish: bool = False) -> tuple[ToolSpec, ...]:
    """Return tools advertised in tools/list for the active server permission mode."""
    if allow_publish:
        return TOOL_SPECS
    return tuple(spec for spec in TOOL_SPECS if spec.read_only)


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


def _require_int(value: Any, *, field: str, minimum: int | None = None) -> int:
    if type(value) is not int:
        raise AgentToolError("invalid_argument", f"Expected integer for {field}", {"field": field})
    if minimum is not None and value < minimum:
        raise AgentToolError("invalid_argument", f"Integer for {field} is below minimum {minimum}", {"field": field})
    return value


def _require_finite_number(value: Any, *, field: str, minimum: float | None = None) -> float:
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


def _scrub_host_prefix(text: str, data_dir_path: str | None) -> str:
    if not data_dir_path:
        return text
    prefix = data_dir_path.rstrip("/")
    if prefix and prefix in text:
        return text.replace(prefix + "/", "").replace(prefix, "<cp2k_data_dir>")
    return text


def _scrub_manifest_paths(obj: Any, data_dir_path: str | None) -> Any:
    """Recursively strip pinned host data_dir prefixes before serializing a workspace JSON sidecar."""
    if isinstance(obj, dict):
        cleaned = {}
        for k, v in obj.items():
            if k == "data_dir":
                cleaned[k] = None
            else:
                cleaned[k] = _scrub_manifest_paths(v, data_dir_path)
        return cleaned
    if isinstance(obj, list):
        return [_scrub_manifest_paths(item, data_dir_path) for item in obj]
    if isinstance(obj, str) and data_dir_path:
        return _scrub_host_prefix(obj, data_dir_path)
    return obj


def _parse_agent_settings(raw_settings: Any, *, data_dir_path: str | None) -> InputSettings:
    if raw_settings is None:
        raw_settings = {}
    if not isinstance(raw_settings, dict):
        raise AgentToolError("invalid_argument", "settings must be a JSON object", {"field": "settings"})
    for key in sorted(raw_settings):
        if key in FORBIDDEN_SETTINGS_FIELDS:
            raise AgentToolError(
                "path_denied",
                "Host filesystem data or custom-library path overrides are not allowed in MCP settings",
                {"field": f"settings.{key}"},
            )
        if key not in ALLOWED_SETTINGS_FIELDS:
            raise AgentToolError("invalid_argument", "Unknown input setting", {"field": "settings"})

    parsed: dict[str, Any] = {}
    for key, value in raw_settings.items():
        field = f"settings.{key}"
        if key in _STRING_SETTINGS:
            if type(value) is not str:
                raise AgentToolError("invalid_argument", f"Expected string for {field}", {"field": field})
            parsed[key] = value
        elif key in _NULLABLE_STRING_SETTINGS:
            if value is not None and type(value) is not str:
                raise AgentToolError("invalid_argument", f"Expected string or null for {field}", {"field": field})
            parsed[key] = value
        elif key in _BOOL_SETTINGS:
            if type(value) is not bool:
                raise AgentToolError("invalid_argument", f"Expected boolean for {field}", {"field": field})
            parsed[key] = value
        elif key in _INT_SETTINGS:
            parsed[key] = _require_int(value, field=field)
        elif key in _NULLABLE_INT_SETTINGS:
            parsed[key] = None if value is None else _require_int(value, field=field)
        elif key in _FLOAT_SETTINGS:
            parsed[key] = _require_finite_number(value, field=field)
        elif key in _NULLABLE_FLOAT_SETTINGS:
            parsed[key] = None if value is None else _require_finite_number(value, field=field)
        elif key == "cell":
            if value is None:
                parsed[key] = None
            else:
                if not isinstance(value, list) or len(value) != 3:
                    raise AgentToolError("invalid_argument", "cell must be null or three numbers", {"field": field})
                parsed[key] = tuple(_require_finite_number(item, field=field) for item in value)
        elif key == "kpoints":
            if not isinstance(value, list) or len(value) != 3:
                raise AgentToolError("invalid_argument", "kpoints must be three positive integers", {"field": field})
            parsed[key] = tuple(_require_int(item, field=field, minimum=1) for item in value)
        elif key == "cube_stride":
            if value is None:
                parsed[key] = None
            else:
                if not isinstance(value, list) or len(value) != 3:
                    raise AgentToolError("invalid_argument", "cube_stride must be null or three positive integers", {"field": field})
                parsed[key] = tuple(_require_int(item, field=field, minimum=1) for item in value)
        elif key == "dft_plus_u":
            if not isinstance(value, list):
                raise AgentToolError("invalid_argument", "dft_plus_u must be an array of [element, L, Ueff]", {"field": field})
            entries = []
            for item in value:
                if not isinstance(item, list) or len(item) != 3 or type(item[0]) is not str:
                    raise AgentToolError("invalid_argument", "Each dft_plus_u entry must be [element, L, Ueff]", {"field": field})
                entries.append((item[0], _require_int(item[1], field=field), _require_finite_number(item[2], field=field)))
            parsed[key] = tuple(entries)
        elif key == "magnetism":
            if value is None:
                parsed[key] = None
            else:
                if not isinstance(value, list):
                    raise AgentToolError("invalid_argument", "magnetism must be null or an array of [selector, moment]", {"field": field})
                entries = []
                for item in value:
                    if not isinstance(item, list) or len(item) != 2 or type(item[0]) is not str:
                        raise AgentToolError("invalid_argument", "Each magnetism entry must be [selector, moment]", {"field": field})
                    entries.append((item[0], _require_finite_number(item[1], field=field)))
                parsed[key] = tuple(entries)
        elif key == "basis_overrides":
            if not isinstance(value, list):
                raise AgentToolError("invalid_argument", "basis_overrides must be an array of [element, basis_id]", {"field": field})
            entries = []
            for item in value:
                if not isinstance(item, list) or len(item) != 2 or type(item[0]) is not str or type(item[1]) is not str:
                    raise AgentToolError("invalid_argument", "Each basis_overrides entry must be [element, basis_id]", {"field": field})
                entries.append((item[0], item[1]))
            parsed[key] = tuple(entries)
        else:
            raise AgentToolError("invalid_argument", "Unsupported input setting", {"field": field})

    if data_dir_path is not None:
        parsed["data_dir"] = data_dir_path

    try:
        return InputSettings.from_config(parsed)
    except (KitError, TypeError, ValueError) as exc:
        raise AgentToolError(
            "validation_error",
            _scrub_host_prefix(str(exc), data_dir_path),
            {"field": "settings"},
        ) from exc


def _collect_and_verify_data_sources(
    plan: Any,
    data_root: WorkspaceRoot | None,
    data_dir_path: str | None,
) -> tuple[list[dict[str, Any]], list[tuple[str, str, tuple[int, int, int, int, int]]]]:
    """Verify every pinned CP2K data file used by a plan and return redacted source refs."""
    subplans = (plan.whole, plan.fragment_a, plan.fragment_b) if isinstance(plan, DensityDifferencePlan) else (plan,)
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    verified_records: list[tuple[str, str, tuple[int, int, int, int, int]]] = []
    verified_names: set[str] = set()
    for subplan in subplans:
        for key, src in sorted(subplan.data_sources.items()):
            if not isinstance(src, dict) or not src.get("path"):
                continue
            raw_path = str(src["path"])
            sha256 = str(src["sha256"])
            size_bytes = int(src["size_bytes"])
            basename = Path(raw_path).name
            if data_root is not None:
                if data_dir_path is not None and Path(raw_path).resolve().parent != Path(data_dir_path).resolve():
                    raise AgentToolError(
                        "path_denied",
                        "Data source resolved outside operator-pinned CP2K data directory",
                        {"field": "settings"},
                    )
                if basename not in verified_names:
                    identity = data_root.verify_data_file(basename, expected_sha256=sha256, field="settings")
                    verified_records.append((basename, sha256, identity))
                    verified_names.add(basename)
            display_path = basename if data_root is not None else _scrub_host_prefix(raw_path, data_dir_path)
            seen[(key, display_path)] = {
                "key": key,
                "path": display_path,
                "sha256": sha256,
                "size_bytes": size_bytes,
            }
    refs = [seen[k] for k in sorted(seen)]
    return refs, verified_records


def _redacted_effective_settings(settings: InputSettings) -> dict[str, Any]:
    raw = asdict(settings)
    for forbidden in FORBIDDEN_SETTINGS_FIELDS:
        raw.pop(forbidden, None)
    return raw


def _data_validation_status(manifest: dict[str, Any]) -> str:
    if manifest.get("electron_count_model") == "xtb_reference_occupation":
        return str(manifest["method_profile"]["data_validation"])
    return str(manifest["basis_validation"]["status"])


def _bounded_warnings(warnings: list[str] | tuple[str, ...]) -> tuple[list[str], int]:
    items = list(warnings)
    if len(items) <= MAX_WARNINGS:
        return items, 0
    return items[:MAX_WARNINGS], len(items) - MAX_WARNINGS


def _prepare_structure_and_plan(
    workspace: WorkspaceRoot,
    *,
    raw_structure_path: Any,
    raw_frame: Any,
    has_frame: bool,
    raw_settings: Any,
    data_root: WorkspaceRoot | None,
):
    snapshot, fmt = workspace.read_structure_file(raw_structure_path, field="structure_path")
    frame = -1
    if has_frame:
        frame = _require_int(raw_frame, field="frame")
        if fmt != "xyz" and frame != -1:
            raise AgentToolError("invalid_argument", "frame applies only to XYZ/extXYZ structures", {"field": "frame"})
    try:
        structure = read_structure_text(snapshot.text, dict(snapshot.provenance), fmt, frame=frame)
    except ParseError as exc:
        raise AgentToolError("parse_error", "Failed to parse structure file", {"path": snapshot.path}) from exc

    data_dir_path: str | None = None
    if data_root is not None:
        data_root.preflight_data_files(_KNOWN_CP2K_DATA_FILES, field="settings")
        data_dir_path = data_root.resolved_proc_path()

    settings = _parse_agent_settings(raw_settings, data_dir_path=data_dir_path)
    try:
        plan = prepare_input(structure, settings, _portable_data_names=data_root is not None)
    except (KitError, ParseError) as exc:
        raise AgentToolError(
            "validation_error",
            _scrub_host_prefix(str(exc), data_dir_path),
            {"field": "settings"},
        ) from exc

    data_source_refs, verified_data = _collect_and_verify_data_sources(plan, data_root, data_dir_path)
    return snapshot, plan, data_dir_path, data_source_refs, verified_data


def _validate_inp_output_path(raw_output_path: Any, *, field: str = "output_path") -> str:
    rel_out, _parts = validate_relative_path(raw_output_path, field=field, allow_dot=False)
    if PurePosixPath(rel_out).suffix.lower() != ".inp":
        raise AgentToolError("invalid_argument", "Output path must use the .inp suffix", {"field": field})
    return rel_out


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


def _inspect_structure_tool(workspace: WorkspaceRoot, arguments: Any) -> dict[str, Any]:
    args = _validate_object_arguments(
        arguments,
        allowed_keys=frozenset({"path", "frame"}),
        required_keys=frozenset({"path"}),
    )
    snapshot, fmt = workspace.read_structure_file(args["path"], field="path")
    has_frame = "frame" in args
    frame_arg = _require_int(args["frame"], field="frame") if has_frame else -1
    if fmt != "xyz" and has_frame and frame_arg != -1:
        raise AgentToolError("invalid_argument", "frame applies only to XYZ/extXYZ structures", {"field": "frame"})

    frame_count: int | None = None
    try:
        if fmt == "xyz":
            frames = read_xyz_frames_text(snapshot.text, dict(snapshot.provenance))
            frame_count = len(frames)
            if not -frame_count <= frame_arg < frame_count:
                raise AgentToolError("invalid_argument", "Requested XYZ frame is out of range", {"field": "frame"})
            structure = frames[frame_arg][0]
        else:
            structure = read_structure_text(snapshot.text, dict(snapshot.provenance), fmt, frame=-1)
    except ParseError as exc:
        raise AgentToolError("parse_error", "Failed to parse structure file", {"path": snapshot.path}) from exc

    counts = dict(sorted(Counter(structure.symbols).items()))
    mins = [min(pos[axis] for pos in structure.positions) for axis in range(3)]
    maxs = [max(pos[axis] for pos in structure.positions) for axis in range(3)]
    spans = [maxs[axis] - mins[axis] for axis in range(3)]
    cell_volume = abs(determinant(structure.cell)) if structure.cell is not None else None
    has_selective = bool(structure.source.get("selective_dynamics"))

    return ok_envelope({
        "source": dict(snapshot.provenance),
        "format": fmt,
        "frame": structure.frame if fmt == "xyz" else None,
        "frame_count": frame_count,
        "atom_count": len(structure.symbols),
        "element_counts": counts,
        "cell": [list(row) for row in structure.cell] if structure.cell is not None else None,
        "cell_unit": "angstrom",
        "pbc": list(structure.pbc) if structure.pbc is not None else None,
        "cell_volume_angstrom3": cell_volume,
        "bounding_box_angstrom": {"min": mins, "max": maxs, "span": spans},
        "coordinate_unit": "angstrom",
        "has_selective_dynamics": has_selective,
    })


def _parse_vibration_tool(workspace: WorkspaceRoot, arguments: Any) -> dict[str, Any]:
    args = _validate_object_arguments(
        arguments,
        allowed_keys=frozenset({"path", "segment", "block", "zero_threshold_cm_1"}),
        required_keys=frozenset({"path"}),
    )
    segment = _require_int(args["segment"], field="segment", minimum=1) if "segment" in args else None
    block = _require_int(args["block"], field="block", minimum=1) if "block" in args else None
    threshold = (
        _require_finite_number(args["zero_threshold_cm_1"], field="zero_threshold_cm_1", minimum=0.0)
        if "zero_threshold_cm_1" in args
        else 0.0
    )
    snapshot = workspace.read_output_file(args["path"], field="path")
    try:
        report = parse_vibration_text(
            snapshot.text,
            dict(snapshot.provenance),
            segment=segment,
            block=block,
            zero_threshold_cm_1=threshold,
        )
    except AmbiguousVibration as exc:
        candidates = [
            {"segment": s, "block": b, "line": line}
            for s, b, line in exc.choices[:MAX_AMBIGUOUS_VIBRATION_CANDIDATES]
        ]
        omitted = max(0, len(exc.choices) - MAX_AMBIGUOUS_VIBRATION_CANDIDATES)
        raise AgentToolError(
            "ambiguous_vibration",
            "Multiple normal-mode blocks found; specify segment and block explicitly",
            {
                "path": snapshot.path,
                "candidates": candidates,
                "omitted_candidate_count": omitted,
            },
        ) from exc
    except ParseError as exc:
        raise AgentToolError("parse_error", "Failed to parse CP2K vibration output", {"path": snapshot.path}) from exc
    except KitError as exc:
        raise AgentToolError("validation_error", str(exc), {"path": snapshot.path}) from exc

    if len(report.modes) > MAX_VIBRATION_MODES:
        raise AgentToolError(
            "limit_exceeded",
            "Observed normal-mode count exceeds fixed projection budget",
            {"path": snapshot.path, "limit": "max_vibration_modes", "budget": MAX_VIBRATION_MODES},
        )

    modes = [
        {
            "ordinal": mode.ordinal,
            "mode_id": mode.mode_id,
            "frequency_cm_1": mode.frequency.value,
            "classification": mode.classification,
            "line": mode.frequency.source.line,
        }
        for mode in report.modes
    ]
    return ok_envelope({
        "source": dict(report.source),
        "software": "CP2K",
        "software_version": _safe_version(report.software_version),
        "run_type": _safe_run_type(report.run_type),
        "segment": report.segment,
        "block": report.block,
        "status": report.status,
        "complete": report.complete,
        "strict_passed": report.strict_passed,
        "exit_status": None,
        "electronic_converged": None,
        "stationary_point": None,
        "periodicity": report.periodicity,
        "rotovibrational_vectors": report.rotovibrational_vectors,
        "zero_threshold_cm_1": report.zero_threshold_cm_1,
        "frequency_unit": "cm^-1",
        "counts": dict(report.counts),
        "expected_mode_count_from_diagnostic": report.expected_mode_count_from_diagnostic,
        "displacement_atom_count": len(report.displacement_atoms),
        "scf_summaries": dict(report.scf_summaries),
        "reference_electronic_energy": _project_quantity(report.reference_electronic_energy),
        "diagnostic_count": len(report.diagnostics),
        "warning_count": len(report.warnings),
        "modes": modes,
    })


def _check_cube_tool(workspace: WorkspaceRoot, arguments: Any) -> dict[str, Any]:
    args = _validate_object_arguments(
        arguments,
        allowed_keys=frozenset({"path", "dialect", "length_unit", "scalar_type", "scalar_unit"}),
        required_keys=frozenset({"path"}),
    )
    dialect = args.get("dialect", "auto")
    if type(dialect) is not str or dialect not in DIALECTS:
        raise AgentToolError("invalid_argument", "Unsupported CUBE dialect", {"field": "dialect"})
    length_unit = args.get("length_unit", None)
    if length_unit is not None and (type(length_unit) is not str or length_unit not in {"bohr", "angstrom"}):
        raise AgentToolError("invalid_argument", "Unsupported CUBE length_unit", {"field": "length_unit"})
    scalar_type = args.get("scalar_type", "auto")
    if type(scalar_type) is not str or scalar_type not in SCALAR_TYPES:
        raise AgentToolError("invalid_argument", "Unsupported CUBE scalar_type", {"field": "scalar_type"})
    scalar_unit = args.get("scalar_unit", "auto")
    if type(scalar_unit) is not str or scalar_unit not in SCALAR_UNITS:
        raise AgentToolError("invalid_argument", "Unsupported CUBE scalar_unit", {"field": "scalar_unit"})

    options = CubeOptions(
        dialect=dialect,
        length_unit=length_unit,
        scalar_type=scalar_type,
        scalar_unit=scalar_unit,
    )
    with workspace.open_regular_stream(
        args["path"],
        field="path",
        allowed_suffixes=frozenset({".cube"}),
        max_bytes=MAX_CUBE_BYTES,
        limit_name="max_cube_bytes",
    ) as (rel_path, stream):
        reader: CubeReader | None = None
        try:
            with CubeReader(
                rel_path,
                options,
                stream=stream,
                source_path=rel_path,
                max_line_bytes=MAX_LINE_BYTES,
                skip_path_stat=True,
            ) as cube:
                reader = cube
                if cube.expected_count > MAX_CUBE_VALUES:
                    raise AgentToolError(
                        "limit_exceeded",
                        "CUBE voxel count exceeds fixed streaming budget",
                        {"path": rel_path, "limit": "max_cube_values", "budget": MAX_CUBE_VALUES},
                    )
                stats = Statistics()
                for value in cube.values():
                    stats.add(value)
                full_report = cube.report(stats)
        except AgentToolError:
            raise
        except ParseError as exc:
            details: dict[str, Any] = {"path": rel_path}
            if reader is not None and reader.line_no >= 1:
                details["line"] = reader.line_no
            raise AgentToolError("parse_error", "Failed to parse CUBE file", details) from exc
        except KitError as exc:
            raise AgentToolError("validation_error", str(exc), {"path": rel_path}) from exc

    return ok_envelope({
        "source": dict(full_report["source"]),
        "dialect": full_report["dialect"],
        "atom_count": full_report["atom_count"],
        "shape": list(full_report["shape"]),
        "signed_counts": list(full_report["signed_counts"]),
        "expected_value_count": full_report["expected_value_count"],
        "origin": list(full_report["origin"]),
        "vectors": [list(row) for row in full_report["vectors"]],
        "length_unit": full_report["length_unit"],
        "voxel_volume": dict(full_report["voxel_volume"]),
        "scalar_type": full_report["scalar_type"],
        "scalar_unit": full_report["scalar_unit"],
        "orbital_header": copy.deepcopy(full_report["orbital_header"]),
        "potential_convention": copy.deepcopy(full_report["potential_convention"]),
        "traversal": full_report["traversal"],
        "statistics": copy.deepcopy(full_report["statistics"]),
        "warning_count": len(full_report["warnings"]),
        "validation": dict(full_report["validation"]),
    })


def _preview_input_tool(
    workspace: WorkspaceRoot,
    arguments: Any,
    *,
    data_root: WorkspaceRoot | None = None,
) -> dict[str, Any]:
    args = _validate_object_arguments(
        arguments,
        allowed_keys=frozenset({"structure_path", "frame", "settings", "output_path", "include_input_text"}),
        required_keys=frozenset({"structure_path"}),
    )
    include_text = args.get("include_input_text", True)
    if type(include_text) is not bool:
        raise AgentToolError("invalid_argument", "include_input_text must be a boolean", {"field": "include_input_text"})

    rel_out: str | None = None
    if "output_path" in args:
        rel_out = _validate_inp_output_path(args["output_path"], field="output_path")

    snapshot, plan, data_dir_path, data_source_refs, _verified_data = _prepare_structure_and_plan(
        workspace,
        raw_structure_path=args["structure_path"],
        raw_frame=args.get("frame"),
        has_frame="frame" in args,
        raw_settings=args.get("settings"),
        data_root=data_root,
    )

    text = render_input(plan)
    manifest = _scrub_manifest_paths(build_manifest(plan, text), data_dir_path)
    text_bytes = text.encode("utf-8")
    if include_text and len(text_bytes) > MAX_INLINE_INPUT_TEXT_BYTES:
        raise AgentToolError(
            "limit_exceeded",
            "Rendered input text exceeds inline preview byte budget; retry with include_input_text=false",
            {"limit": "max_inline_input_text_bytes", "budget": MAX_INLINE_INPUT_TEXT_BYTES},
        )

    planned_entries: list[dict[str, Any]] = []
    if rel_out is not None:
        raw_rel_paths = [p.as_posix() for p in bundle_paths(plan.settings, PurePosixPath(rel_out))]
        planned_files, _ = plan_output_files(
            plan,
            PurePosixPath(rel_out),
            text=text,
            manifest=manifest,
            recorded_output_paths=raw_rel_paths,
        )
        availability = workspace.check_target_availability(tuple(raw_rel_paths), field="output_path")
        for item, rel_target in zip(planned_files, raw_rel_paths):
            parent_exists, target_exists = availability[rel_target]
            planned_entries.append({
                "path": rel_target,
                "kind": item.kind,
                "sha256": item.sha256,
                "size_bytes": item.size_bytes,
                "exists": target_exists,
                "parent_exists": parent_exists,
            })

    warnings, omitted = _bounded_warnings(manifest["warnings"])
    return ok_envelope({
        "source": dict(snapshot.provenance),
        "data_dir_configured": data_root is not None,
        "data_sources": data_source_refs,
        "plan_kind": plan.kind,
        "method": plan.settings.method,
        "run_type": plan.settings.run_type,
        "target_software": "CP2K",
        "target_version": plan.settings.cp2k_version,
        "project": plan.settings.project,
        "data_validation": _data_validation_status(manifest),
        "runtime_validated": False,
        "input_sha256": manifest["input_sha256"],
        "input_size_bytes": len(text_bytes),
        "input_text": text if include_text else None,
        "effective_settings": _redacted_effective_settings(plan.settings),
        "emitted_data_files": copy.deepcopy(manifest["emitted_data_files"]),
        "output_path": rel_out,
        "planned_files": planned_entries,
        "warnings": warnings,
        "warnings_omitted": omitted,
    })


def _publish_input_tool(
    workspace: WorkspaceRoot,
    arguments: Any,
    *,
    allow_publish: bool = False,
    data_root: WorkspaceRoot | None = None,
) -> dict[str, Any]:
    if not allow_publish:
        raise AgentToolError(
            "write_disabled",
            "Input publication is disabled; start cp2kkit-mcp with --allow-publish to enable exclusive file creation",
            {"tool": "cp2kkit_publish_input"},
        )
    args = _validate_object_arguments(
        arguments,
        allowed_keys=frozenset({"structure_path", "output_path", "frame", "expected_source_sha256", "settings"}),
        required_keys=frozenset({"structure_path", "output_path"}),
    )
    rel_out = _validate_inp_output_path(args["output_path"], field="output_path")
    expected_sha: str | None = None
    if "expected_source_sha256" in args:
        raw_sha = args["expected_source_sha256"]
        if type(raw_sha) is not str or not SHA256_HEX_RE.fullmatch(raw_sha):
            raise AgentToolError(
                "invalid_argument",
                "expected_source_sha256 must be a 64-character lowercase hexadecimal SHA-256 digest",
                {"field": "expected_source_sha256"},
            )
        expected_sha = raw_sha

    snapshot, plan, data_dir_path, data_source_refs, verified_data = _prepare_structure_and_plan(
        workspace,
        raw_structure_path=args["structure_path"],
        raw_frame=args.get("frame"),
        has_frame="frame" in args,
        raw_settings=args.get("settings"),
        data_root=data_root,
    )
    if expected_sha is not None and snapshot.provenance["sha256"] != expected_sha:
        raise AgentToolError(
            "source_changed",
            "Source structure SHA-256 does not match expected_source_sha256",
            {"path": snapshot.path},
        )

    text = render_input(plan)
    manifest = _scrub_manifest_paths(build_manifest(plan, text), data_dir_path)
    raw_rel_paths = [p.as_posix() for p in bundle_paths(plan.settings, PurePosixPath(rel_out))]
    planned_files, _ = plan_output_files(
        plan,
        PurePosixPath(rel_out),
        text=text,
        manifest=manifest,
        recorded_output_paths=raw_rel_paths,
    )

    protected_ids: set[tuple[int, int]] = set()
    if snapshot.identity is not None:
        protected_ids.add((snapshot.identity[0], snapshot.identity[1]))
    for _name, _sha, identity in verified_data:
        protected_ids.add((identity[0], identity[1]))

    def _verify_all_sources() -> None:
        workspace.verify_snapshot_unchanged(snapshot, field="structure_path")
        if data_root is not None:
            for name, sha, prev_identity in verified_data:
                cur_identity = data_root.verify_data_file(name, expected_sha256=sha, field="settings")
                if cur_identity != prev_identity:
                    raise AgentToolError(
                        "source_changed",
                        "Pinned CP2K data file changed before publication",
                        {"path": name},
                    )

    targets = [(rel_target, item.content.encode("utf-8")) for rel_target, item in zip(raw_rel_paths, planned_files)]
    published_raw = workspace.publish_exclusive_files(
        targets,
        verify_sources=_verify_all_sources,
        protected_rel_paths=frozenset({snapshot.path}),
        protected_identities=frozenset(protected_ids),
        field="output_path",
    )

    published_files = [
        {
            "path": pub["path"],
            "kind": item.kind,
            "sha256": pub["sha256"],
            "size_bytes": pub["size_bytes"],
        }
        for pub, item in zip(published_raw, planned_files)
    ]

    all_warnings = list(manifest["warnings"])
    if not plan.settings.write_json:
        sidecar_rel = rel_out + ".json"
        sidecar_status = workspace.check_target_availability((sidecar_rel,), field="output_path")
        if sidecar_status.get(sidecar_rel, (False, False))[1]:
            all_warnings.append("Existing JSON sidecar was not updated or deleted; it may describe an earlier input.")
    warnings, omitted = _bounded_warnings(all_warnings)

    return ok_envelope({
        "source": dict(snapshot.provenance),
        "data_dir_configured": data_root is not None,
        "data_sources": data_source_refs,
        "plan_kind": plan.kind,
        "method": plan.settings.method,
        "run_type": plan.settings.run_type,
        "target_software": "CP2K",
        "target_version": plan.settings.cp2k_version,
        "project": plan.settings.project,
        "data_validation": _data_validation_status(manifest),
        "runtime_validated": False,
        "input_sha256": manifest["input_sha256"],
        "published_files": published_files,
        "atomic_multi_file_guarantee": False,
        "warnings": warnings,
        "warnings_omitted": omitted,
    })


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
    try:
        if tool_name == "cp2kkit_discover":
            return _discover_tool(workspace, arguments)
        if tool_name == "cp2kkit_parse_output":
            return _parse_output_tool(workspace, arguments)
        if tool_name == "cp2kkit_assess_quality":
            return _assess_quality_tool(workspace, arguments)
        if tool_name == "cp2kkit_inspect_structure":
            return _inspect_structure_tool(workspace, arguments)
        if tool_name == "cp2kkit_parse_vibration":
            return _parse_vibration_tool(workspace, arguments)
        if tool_name == "cp2kkit_check_cube":
            return _check_cube_tool(workspace, arguments)
        if tool_name == "cp2kkit_preview_input":
            return _preview_input_tool(workspace, arguments, data_root=data_root)
        if tool_name == "cp2kkit_publish_input":
            return _publish_input_tool(workspace, arguments, allow_publish=allow_publish, data_root=data_root)
        raise KeyError(tool_name)
    except AgentToolError as exc:
        return error_envelope(exc.code, exc.message, exc.details)
