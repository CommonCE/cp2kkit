"""Declarative JSON schemas, settings allowlists, and ToolSpec registry for Agent tools."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ._agent_common import ERROR_CODES
from .agent_workspace import MAX_PATH_BYTES
from .cube import DIALECTS, SCALAR_TYPES, SCALAR_UNITS
from .inputgen import InputSettings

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

STRING_SETTINGS = frozenset({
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
    "ldos_atoms",
    "band_units",
    "center_coordinates",
    "surf_dip_dir",
    "work_function_axis",
    "sccs_method",
    "pcc_parallel_plane",
})
NULLABLE_STRING_SETTINGS = frozenset({
    "project",
    "periodic",
    "poisson_solver",
    "ot_algorithm",
    "admm_purification",
    "mixing_method",
    "smearing_method",
    "scf_guess",
    "wfn_restart_file",
    "hirshfeld_shape_function",
    "hirshfeld_reference_charge",
    "voronoi_radii",
    "dos_curve_unit",
    "dos_curve_zero",
    "dos_broaden_type",
    "band_file_name",
    "sccs_derivative_method",
})
BOOL_SETTINGS = frozenset({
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
    "outer_scf",
    "wfn_restart_write",
    "motion_restart_write",
    "mulliken",
    "lowdin",
    "hirshfeld",
    "hirshfeld_self_consistent",
    "voronoi",
    "libvori_available",
    "dos",
    "dos_curve",
    "pdos",
    "pdos_components",
    "band_structure",
    "surface_dipole_correction",
    "surf_dip_switch",
    "work_function",
    "sccs",
    "gce",
})
INT_SETTINGS = frozenset({
    "charge",
    "max_outer_scf",
    "max_iter",
    "hf_memory",
    "ri_memory_cut",
    "mo_nhomo",
    "mo_nlumo",
    "wfn_restart_backup_copies",
    "motion_restart_backup_copies",
    "band_npoints",
    "band_added_mos",
})
NULLABLE_INT_SETTINGS = frozenset({
    "multiplicity",
    "max_scf",
    "added_mos",
    "mixing_nbuffer",
    "fragment_a_charge",
    "fragment_a_multiplicity",
    "fragment_b_charge",
    "fragment_b_multiplicity",
    "dos_nlumo",
    "dos_ndigits",
    "sccs_max_iter",
})
FLOAT_SETTINGS = frozenset({
    "vacuum",
    "cutoff",
    "rel_cutoff",
    "pressure",
    "trust_radius",
    "xtb_accuracy",
    "hf_eps_schwarz",
    "ri_eps_filter",
    "sccs_dielectric",
    "gce_mixing_coef",
    "pcc_dist_edge_angstrom",
    "pcc_gau_c_angstrom",
})
NULLABLE_FLOAT_SETTINGS = frozenset({
    "eps_scf",
    "eps_default",
    "smearing",
    "smearing_sigma",
    "mixing_alpha",
    "mixing_beta",
    "mixing_qk",
    "mixing_qkappa",
    "mixing_qm",
    "hf_cutoff_radius",
    "pbeh_fraction",
    "ri_cutoff_radius",
    "vibration_displacement_bohr",
    "dos_delta_e",
    "dos_broaden_width_ev",
    "dos_voigt_mixing",
    "surf_dip_pos",
    "sccs_rho_min",
    "sccs_rho_max",
    "sccs_r_solv",
    "sccs_f0",
    "sccs_gamma",
    "sccs_alpha",
    "sccs_beta",
    "sccs_eps_sccs",
    "sccs_eps_scf",
    "sccs_mixing",
    "gce_target_workfunction_ev",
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
    for key in sorted(STRING_SETTINGS):
        props[key] = {"type": "string"}
    for key in sorted(NULLABLE_STRING_SETTINGS):
        props[key] = {"type": ["string", "null"]}
    for key in sorted(BOOL_SETTINGS):
        props[key] = {"type": "boolean"}
    for key in sorted(INT_SETTINGS):
        props[key] = {"type": "integer"}
    for key in sorted(NULLABLE_INT_SETTINGS):
        props[key] = {"type": ["integer", "null"]}
    for key in sorted(FLOAT_SETTINGS):
        props[key] = {"type": "number"}
    for key in sorted(NULLABLE_FLOAT_SETTINGS):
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
    props["center_point"] = {
        "anyOf": [
            {"type": "null"},
            {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
        ]
    }
    props["band_kpoint_sets"] = {
        "anyOf": [
            {"type": "string"},
            {
                "type": "array",
                "items": {
                    "type": "array",
                    "minItems": 2,
                    "items": {
                        "type": "array",
                        "minItems": 4,
                        "maxItems": 4,
                    },
                },
            },
        ]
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


_PARSE_POPULATIONS_INPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "path": {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_PATH_BYTES,
            "description": "Workspace-relative POSIX path to a CP2K .out/.log or LibVori .voronoi file.",
        },
        "method": {
            "type": "string",
            "enum": ["mulliken", "lowdin", "hirshfeld", "voronoi"],
            "description": "Optional filter to one population scheme.",
        },
        "segment": {
            "type": "integer",
            "minimum": 1,
            "description": "Optional 1-based CP2K output segment selector.",
        },
        "last_only": {
            "type": "boolean",
            "description": "Keep only the final occurrence per (segment, method) (default false).",
        },
    },
    "required": ["path"],
    "additionalProperties": False,
}

_POPULATION_ATOM_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "atom_index": {"type": "integer", "minimum": 1},
        "element": {"type": ["string", "null"]},
        "kind": {"type": ["integer", "null"]},
        "net_charge": {"type": "number"},
        "population": {"type": ["number", "null"]},
        "population_alpha": {"type": ["number", "null"]},
        "population_beta": {"type": ["number", "null"]},
        "spin_moment": {"type": ["number", "null"]},
        "reference_charge": {"type": ["number", "null"]},
        "voronoi_volume_angstrom3": {"type": ["number", "null"]},
        "z_eff": {"type": ["number", "null"]},
        "line": {"type": "integer", "minimum": 1},
    },
    "required": [
        "atom_index",
        "element",
        "kind",
        "net_charge",
        "population",
        "population_alpha",
        "population_beta",
        "spin_moment",
        "reference_charge",
        "voronoi_volume_angstrom3",
        "z_eff",
        "line",
    ],
    "additionalProperties": False,
}

_PARSE_POPULATIONS_DATA_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "source": _SOURCE_REF_SCHEMA,
        "source_format": {"type": "string", "enum": ["cp2k_output", "cp2k_voronoi"]},
        "software": {"const": "CP2K"},
        "software_version": {"type": ["string", "null"]},
        "run_type": {"type": ["string", "null"]},
        "table_count": {"type": "integer", "minimum": 0},
        "methods_found": {"type": "array", "items": {"type": "string"}},
        "all_complete": {"type": "boolean"},
        "tables": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "method": {"type": "string"},
                    "segment": {"type": "integer", "minimum": 1},
                    "occurrence": {"type": "integer", "minimum": 1},
                    "spin_polarized": {"type": ["boolean", "null"]},
                    "step": {"type": ["integer", "null"]},
                    "complete": {"type": "boolean"},
                    "heading_line": {"type": "integer", "minimum": 1},
                    "atom_count": {"type": "integer", "minimum": 0},
                    "atoms_omitted": {"type": "integer", "minimum": 0},
                    "atoms": {"type": "array", "items": _POPULATION_ATOM_SCHEMA},
                    "reported_totals": {"type": "object"},
                    "computed_sums": {"type": "object"},
                    "charge_sum_discrepancy": {"type": ["number", "null"]},
                    "warning_count": {"type": "integer", "minimum": 0},
                },
                "required": [
                    "method",
                    "segment",
                    "occurrence",
                    "spin_polarized",
                    "step",
                    "complete",
                    "heading_line",
                    "atom_count",
                    "atoms_omitted",
                    "atoms",
                    "reported_totals",
                    "computed_sums",
                    "charge_sum_discrepancy",
                    "warning_count",
                ],
                "additionalProperties": False,
            },
        },
        "warnings": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "source",
        "source_format",
        "software",
        "software_version",
        "run_type",
        "table_count",
        "methods_found",
        "all_complete",
        "tables",
        "warnings",
    ],
    "additionalProperties": False,
}

_COMPUTE_THERMO_INPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "vibration_path": {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_PATH_BYTES,
            "description": "Workspace-relative POSIX path to a strict CP2K 2026.2 vibrational .out/.log file.",
        },
        "geometry_path": {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_PATH_BYTES,
            "description": "Workspace-relative POSIX path to the reference .xyz/.extxyz geometry file.",
        },
        "frame": {"type": "integer", "minimum": 0},
        "multiplicity": {"type": "integer", "minimum": 1, "maximum": 999},
        "confirm_reference": {
            "type": "boolean",
            "description": "Must be true to assert that geometry, masses, and multiplicity match the CP2K references.",
        },
        "masses_amu": {
            "type": "array",
            "items": {"type": "number", "exclusiveMinimum": 0},
            "minItems": 1,
        },
        "element_masses": {
            "type": "object",
            "additionalProperties": {"type": "number", "exclusiveMinimum": 0},
            "minProperties": 1,
        },
        "energy_path": {"type": "string", "minLength": 1, "maxLength": MAX_PATH_BYTES},
        "energy_segment": {"type": "integer", "minimum": 1},
        "segment": {"type": "integer", "minimum": 1},
        "block": {"type": "integer", "minimum": 1},
        "thermo_model": {"type": "string", "enum": ["ideal-gas", "vibrational-only"]},
        "active_atoms": {"type": "string", "minLength": 1},
        "temperature_k": {"type": "number", "exclusiveMinimum": 0},
        "pressure_atm": {"type": "number", "exclusiveMinimum": 0},
        "frequency_scale": {"type": "number", "exclusiveMinimum": 0},
        "low_frequency": {"type": "string", "enum": ["harmonic", "grimme", "truhlar"]},
        "low_frequency_cutoff_cm_1": {"type": "number", "exclusiveMinimum": 0},
        "symmetry_number": {"type": "integer", "minimum": 1},
    },
    "required": ["vibration_path", "geometry_path", "frame", "multiplicity", "confirm_reference"],
    "additionalProperties": False,
}

_COMPUTE_THERMO_DATA_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "backend": {"const": "builtin"},
        "thermo_model": {"type": "string", "enum": ["ideal-gas", "vibrational-only"]},
        "standard_state": {"type": "string"},
        "temperature": {"type": "object"},
        "pressure": {"type": "object"},
        "rotational_symmetry_number": {"type": ["integer", "null"]},
        "rotational_symmetry_origin": {"type": ["string", "null"]},
        "linear": {"type": ["boolean", "null"]},
        "mode_count": {"type": "integer", "minimum": 1},
        "damped_low_frequency_mode_count": {"type": "integer", "minimum": 0},
        "low_frequency_treatment": {"type": "string", "enum": ["harmonic", "grimme", "truhlar"]},
        "low_frequency_cutoff": {"type": ["object", "null"]},
        "frequency_scales": {"type": "object"},
        "electronic_energy": {"type": "object"},
        "zero_point_energy": {"type": "object"},
        "thermal_corrections": {"type": "object"},
        "corrected_totals": {"type": "object"},
        "entropy": {"type": "object"},
        "heat_capacity_cv": {"type": "object"},
        "heat_capacity_cp": {"type": "object"},
        "components": {"type": "object"},
        "vibration_source": _SOURCE_REF_SCHEMA,
        "geometry_source": _SOURCE_REF_SCHEMA,
        "energy_source": {"anyOf": [_SOURCE_REF_SCHEMA, {"type": "null"}]},
        "warnings": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "backend",
        "thermo_model",
        "standard_state",
        "temperature",
        "pressure",
        "rotational_symmetry_number",
        "rotational_symmetry_origin",
        "linear",
        "mode_count",
        "damped_low_frequency_mode_count",
        "low_frequency_treatment",
        "low_frequency_cutoff",
        "frequency_scales",
        "electronic_energy",
        "zero_point_energy",
        "thermal_corrections",
        "corrected_totals",
        "entropy",
        "heat_capacity_cv",
        "heat_capacity_cp",
        "components",
        "vibration_source",
        "geometry_source",
        "energy_source",
        "warnings",
    ],
    "additionalProperties": False,
}

_ANALYZE_DOS_INPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "paths": {
            "type": "array",
            "minItems": 1,
            "items": {"type": "string", "minLength": 1, "maxLength": MAX_PATH_BYTES},
            "description": "One or more workspace-relative CP2K .pdos, .dos, curve, or .bs paths.",
        },
        "lineshape": {"type": "string", "enum": ["gaussian", "lorentzian", "pseudo_voigt"]},
        "fwhm_ev": {"type": "number", "exclusiveMinimum": 0.0},
        "voigt_mixing": {"type": "number", "minimum": 0.0, "maximum": 1.0},
        "energy_zero": {"type": "string", "enum": ["auto", "fermi", "hoco", "absolute"]},
        "e_min_ev": {"type": "number"},
        "e_max_ev": {"type": "number"},
        "points": {"type": "integer", "minimum": 2, "maximum": 50001},
        "occ_threshold": {"type": "number", "exclusiveMinimum": 0.0, "exclusiveMaximum": 2.0},
        "fermi_energy_ev": {"type": "number"},
    },
    "required": ["paths"],
    "additionalProperties": False,
}

_ANALYZE_DOS_DATA_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "source_mode": {"type": "string"},
        "software": {"const": "CP2K"},
        "sources": {"type": "array", "items": _SOURCE_REF_SCHEMA},
        "spin_polarized": {"type": "boolean"},
        "energy_unit": {"const": "eV"},
        "dos_unit": {"type": "string"},
        "energy_zero_requested": {"type": "string"},
        "energy_zero_resolved": {"type": "string"},
        "energy_reference_ev": {"type": "number"},
        "e_fermi_ev": {"type": ["number", "null"]},
        "e_hoco_ev": {"type": ["number", "null"]},
        "gap_type": {"type": "string"},
        "band_gap_ev": {"type": ["number", "null"]},
        "direct_gap_ev": {"type": ["number", "null"]},
        "vbm_ev": {"type": ["number", "null"]},
        "cbm_ev": {"type": ["number", "null"]},
        "broadening": {"type": "object"},
        "range_ev": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
        "total_points": {"type": "integer", "minimum": 2},
        "sampled_points": {"type": "integer", "minimum": 2},
        "downsampled": {"type": "boolean"},
        "curve_columns": {"type": "array", "items": {"type": "string"}},
        "kinds": {"type": "array", "items": {"type": "object"}},
        "sample_energy_ev": {"type": "array", "items": {"type": "number"}},
        "sample_total_dos": {"type": ["array", "null"], "items": {"type": "number"}},
        "warnings": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "source_mode",
        "software",
        "sources",
        "spin_polarized",
        "energy_unit",
        "dos_unit",
        "energy_zero_requested",
        "energy_zero_resolved",
        "energy_reference_ev",
        "e_fermi_ev",
        "e_hoco_ev",
        "gap_type",
        "band_gap_ev",
        "direct_gap_ev",
        "vbm_ev",
        "cbm_ev",
        "broadening",
        "range_ev",
        "total_points",
        "sampled_points",
        "downsampled",
        "curve_columns",
        "kinds",
        "sample_energy_ev",
        "sample_total_dos",
        "warnings",
    ],
    "additionalProperties": False,
}

_ANALYZE_BAND_INPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "path": {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_PATH_BYTES,
            "description": "Workspace-relative POSIX path to a CP2K .bs band-structure file.",
        },
        "structure_path": {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_PATH_BYTES,
            "description": "Optional workspace-relative structure file providing cell vectors for reciprocal angstrom^-1 k-path distance.",
        },
        "frame": {"type": "integer"},
        "output_path": {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_PATH_BYTES,
            "description": "Optional workspace-relative CP2K .out/.log/.pdos file to extract E(Fermi).",
        },
        "segment": {"type": "integer", "minimum": 1},
        "occ_threshold": {"type": "number", "exclusiveMinimum": 0.0, "exclusiveMaximum": 2.0},
        "energy_zero": {"type": "string", "enum": ["auto", "vbm", "fermi", "absolute"]},
        "fermi_energy_ev": {"type": "number"},
    },
    "required": ["path"],
    "additionalProperties": False,
}

_ANALYZE_BAND_DATA_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "source": _SOURCE_REF_SCHEMA,
        "software": {"const": "CP2K"},
        "observed_energy_unit": {"type": "string"},
        "energy_unit": {"const": "eV"},
        "k_distance_unit": {"type": "string"},
        "k_distance_convention": {"type": "string"},
        "spin_polarized": {"type": "boolean"},
        "spins": {"type": "array", "items": {"type": "integer"}},
        "occ_threshold": {"type": "number"},
        "energy_zero_requested": {"type": "string"},
        "energy_zero_resolved": {"type": "string"},
        "energy_reference_ev": {"type": "number"},
        "fermi_energy_ev": {"type": ["number", "null"]},
        "set_count": {"type": "integer", "minimum": 1},
        "total_kpoints_per_spin": {"type": "integer", "minimum": 1},
        "band_count": {"type": "integer", "minimum": 1},
        "gap_type": {"type": "string"},
        "indirect_gap_ev": {"type": ["number", "null"]},
        "direct_gap_ev": {"type": ["number", "null"]},
        "vbm": {"type": ["object", "null"]},
        "cbm": {"type": ["object", "null"]},
        "direct_gap": {"type": ["object", "null"]},
        "spin_summaries": {"type": "array", "items": {"type": "object"}},
        "sets": {"type": "array", "items": {"type": "object"}},
        "ticks": {"type": "array", "items": {"type": "object"}},
        "warnings": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "source",
        "software",
        "observed_energy_unit",
        "energy_unit",
        "k_distance_unit",
        "k_distance_convention",
        "spin_polarized",
        "spins",
        "occ_threshold",
        "energy_zero_requested",
        "energy_zero_resolved",
        "energy_reference_ev",
        "fermi_energy_ev",
        "set_count",
        "total_kpoints_per_spin",
        "band_count",
        "gap_type",
        "indirect_gap_ev",
        "direct_gap_ev",
        "vbm",
        "cbm",
        "direct_gap",
        "spin_summaries",
        "sets",
        "ticks",
        "warnings",
    ],
    "additionalProperties": False,
}

_COMPUTE_WF_INPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "cube_path": {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_PATH_BYTES,
            "description": "Workspace-relative POSIX path to a CP2K v_hartree .cube file.",
        },
        "axis": {"type": "string", "enum": ["x", "y", "z"]},
        "potential_convention": {"type": "string", "enum": ["auto", "cp2k-v-hartree", "electron-potential"]},
        "output_path": {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_PATH_BYTES,
            "description": "Workspace-relative CP2K .out/.log/.pdos file for Fermi energy (and optional slab dipole).",
        },
        "segment": {"type": "integer", "minimum": 1},
        "fermi_energy": {"type": "number"},
        "fermi_unit": {"type": "string", "enum": ["hartree", "eV"]},
        "vacuum_window": {
            "type": "array",
            "items": {"type": "number"},
            "minItems": 2,
            "maxItems": 2,
        },
        "dipole_correction": {"type": ["boolean", "null"]},
        "slab_margin_angstrom": {"type": "number", "minimum": 0.0},
        "dialect": {"type": "string", "enum": list(DIALECTS)},
        "length_unit": {"type": ["string", "null"], "enum": ["bohr", "angstrom", None]},
        "scalar_type": {"type": "string", "enum": list(SCALAR_TYPES)},
        "scalar_unit": {"type": "string", "enum": list(SCALAR_UNITS)},
    },
    "required": ["cube_path"],
    "additionalProperties": False,
}

_COMPUTE_WF_DATA_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "software": {"const": "CP2K"},
        "cube_source": _SOURCE_REF_SCHEMA,
        "fermi_source": {"anyOf": [_SOURCE_REF_SCHEMA, {"type": "null"}]},
        "potential_convention": {"type": "string"},
        "sign_convention": {"type": "string"},
        "axis": {"type": "string", "enum": ["x", "y", "z"]},
        "mode": {"type": "string", "enum": ["single_plateau", "dipole_corrected_dual_plateau"]},
        "energy_unit": {"const": "eV"},
        "fermi_energy_hartree": {"type": "number"},
        "fermi_energy_ev": {"type": "number"},
        "vacuum_level_ev": {"type": "number"},
        "work_function_ev": {"type": "number"},
        "vacuum_std_ev": {"type": "number"},
        "vacuum_lower_ev": {"type": ["number", "null"]},
        "vacuum_upper_ev": {"type": ["number", "null"]},
        "work_function_lower_ev": {"type": ["number", "null"]},
        "work_function_upper_ev": {"type": ["number", "null"]},
        "dipole_step_ev": {"type": ["number", "null"]},
        "dipole_step_position_angstrom": {"type": ["number", "null"]},
        "slab_dipole_e_angstrom": {"type": ["number", "null"]},
        "plane_count": {"type": "integer", "minimum": 4},
        "sampled_plane_count": {"type": "integer", "minimum": 4},
        "downsampled": {"type": "boolean"},
        "sample_planes": {"type": "array", "items": {"type": "object"}},
        "validation": {"type": "object"},
        "warnings": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "software",
        "cube_source",
        "fermi_source",
        "potential_convention",
        "sign_convention",
        "axis",
        "mode",
        "energy_unit",
        "fermi_energy_hartree",
        "fermi_energy_ev",
        "vacuum_level_ev",
        "work_function_ev",
        "vacuum_std_ev",
        "vacuum_lower_ev",
        "vacuum_upper_ev",
        "work_function_lower_ev",
        "work_function_upper_ev",
        "dipole_step_ev",
        "dipole_step_position_angstrom",
        "slab_dipole_e_angstrom",
        "plane_count",
        "sampled_plane_count",
        "downsampled",
        "sample_planes",
        "validation",
        "warnings",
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
        name="cp2kkit_parse_populations",
        title="Parse CP2K atomic population tables",
        description=(
            "Parse Mulliken, Lowdin, and Hirshfeld charge/spin tables from a CP2K .out/.log file "
            "or LibVori Voronoi charge tables from a .voronoi file within workspace boundaries."
        ),
        input_schema=_PARSE_POPULATIONS_INPUT_SCHEMA,
        output_schema=_envelope_output_schema(_PARSE_POPULATIONS_DATA_SCHEMA),
    ),
    ToolSpec(
        name="cp2kkit_compute_thermochemistry",
        title="Compute built-in RRHO/quasi-harmonic thermochemistry",
        description=(
            "Compute pure-Python RRHO and quasi-harmonic (Grimme or Truhlar) thermochemical "
            "corrections and totals (ZPE, U, H, G, S, CV, CP) from workspace CP2K vibration "
            "and reference XYZ files without launching external executables."
        ),
        input_schema=_COMPUTE_THERMO_INPUT_SCHEMA,
        output_schema=_envelope_output_schema(_COMPUTE_THERMO_DATA_SCHEMA),
    ),
    ToolSpec(
        name="cp2kkit_analyze_dos",
        title="Analyze CP2K electronic DOS/PDOS",
        description=(
            "Parse and broaden CP2K .pdos, .dos, 2026.2 &CURVE, or .bs eigenvalue files within "
            "workspace boundaries, returning Fermi/HOCO alignment, gap summary, kind shells, and "
            "a bounded sampled DOS curve without invoking external viewers or writers."
        ),
        input_schema=_ANALYZE_DOS_INPUT_SCHEMA,
        output_schema=_envelope_output_schema(_ANALYZE_DOS_DATA_SCHEMA),
    ),
    ToolSpec(
        name="cp2kkit_analyze_band_structure",
        title="Analyze CP2K .bs band structure",
        description=(
            "Parse a workspace CP2K .bs band-structure file to extract VBM, CBM, direct and "
            "indirect band gaps, k-path high-symmetry ticks, and spin-channel summaries."
        ),
        input_schema=_ANALYZE_BAND_INPUT_SCHEMA,
        output_schema=_envelope_output_schema(_ANALYZE_BAND_DATA_SCHEMA),
    ),
    ToolSpec(
        name="cp2kkit_compute_work_function",
        title="Compute slab work function from v_hartree CUBE",
        description=(
            "Stream-average a workspace CP2K v_hartree CUBE under fixed byte/voxel budgets and "
            "combine it with a workspace CP2K .out/.pdos Fermi energy (or explicit Fermi value) "
            "to compute vacuum level(s), work function(s), and Bengtsson dipole step."
        ),
        input_schema=_COMPUTE_WF_INPUT_SCHEMA,
        output_schema=_envelope_output_schema(_COMPUTE_WF_DATA_SCHEMA),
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
