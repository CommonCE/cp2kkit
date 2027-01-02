"""Read-only observation and inspection Agent tool implementations."""

from __future__ import annotations

import copy
import re
from collections import Counter
from pathlib import PurePosixPath
from typing import Any

from ._agent_common import (
    DEFAULT_BUDGETS,
    AgentBudgets,
    bounded_warnings,
    ok_envelope,
    project_quantity,
    require_finite_number,
    require_int,
    safe_project,
    safe_run_type,
    safe_version,
    validate_object_arguments,
)
from .agent_workspace import MAX_DISCOVER_TOTAL_BYTES, MAX_LINE_BYTES, AgentToolError, WorkspaceRoot
from .cube import (
    DIALECTS,
    SCALAR_TYPES,
    SCALAR_UNITS,
    CubeOptions,
    CubeReader,
    Statistics,
    determinant,
)
from .discovery import classify_output_text
from .errors import AmbiguousProject, KitError, ParseError
from .parser import parse_output_text
from .population_results import POPULATION_METHODS, parse_population_text
from .quality import quality_report
from .structure import read_structure_text, read_xyz_frames_text
from .band_results import BAND_ENERGY_ZEROS, parse_band_structure_text
from .dos_results import DOS_ENERGY_ZEROS, DOS_LINESHAPES, analyze_dos_texts
from .thermo_builtin import LOW_FREQUENCY_TREATMENTS, run_builtin_thermochemistry_from_texts
from .vibration_results import AmbiguousVibration, parse_vibration_text
from .workfunction import (
    WF_CONVENTIONS,
    compute_work_function_from_reader,
    extract_fermi_from_text,
)


def discover_tool(
    workspace: WorkspaceRoot,
    arguments: Any,
    *,
    budgets: AgentBudgets = DEFAULT_BUDGETS,
) -> dict[str, Any]:
    args = validate_object_arguments(arguments, allowed_keys=frozenset({"directory"}), required_keys=frozenset())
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
                safe_name, status = safe_project(candidate)
                if status == "present" and safe_name is not None:
                    safe_candidates.append(safe_name)
                else:
                    redacted_count += 1
            omitted_count = max(0, len(safe_candidates) - budgets.max_ambiguous_candidates)
            raise AgentToolError(
                "ambiguous_project",
                "Multiple project names found inside one output file",
                {
                    "path": snap.path,
                    "candidates": safe_candidates[: budgets.max_ambiguous_candidates],
                    "redacted_candidate_count": redacted_count,
                    "omitted_candidate_count": omitted_count,
                },
            )
        assert classified.project is not None
        groups.setdefault(classified.project, []).append(dict(snap.provenance))
    projects = []
    # Preserve distinct redacted project names by grouping on raw keys first.
    for raw_name in sorted(groups):
        safe_name, status = safe_project(raw_name)
        projects.append({
            "name": safe_name,
            "name_status": status,
            "outputs": groups[raw_name],
        })
    return ok_envelope({"directory": rel_dir, "projects": projects})


def _parse_snapshot(
    workspace: WorkspaceRoot,
    arguments: Any,
    *,
    budgets: AgentBudgets = DEFAULT_BUDGETS,
):
    args = validate_object_arguments(arguments, allowed_keys=frozenset({"path"}), required_keys=frozenset({"path"}))
    snapshot = workspace.read_output_file(args["path"], field="path")
    try:
        run = parse_output_text(snapshot.text, dict(snapshot.provenance))
    except ParseError as exc:
        details: dict[str, Any] = {"path": snapshot.path}
        if isinstance(exc.line, int) and exc.line >= 1:
            details["line"] = exc.line
        raise AgentToolError("parse_error", "Failed to parse CP2K output", details) from exc
    if len(run.segments) > budgets.max_segments:
        raise AgentToolError(
            "limit_exceeded",
            "Parsed segment count exceeds fixed projection budget",
            {"path": snapshot.path, "limit": "max_segments", "budget": budgets.max_segments},
        )
    return run


def parse_output_tool(
    workspace: WorkspaceRoot,
    arguments: Any,
    *,
    budgets: AgentBudgets = DEFAULT_BUDGETS,
) -> dict[str, Any]:
    run = _parse_snapshot(workspace, arguments, budgets=budgets)
    safe_proj, project_status = safe_project(run.project)
    segments = []
    for seg in run.segments:
        last_energy = None
        if seg.last_observed_energy is not None:
            e = seg.last_observed_energy
            last_energy = {
                "index": e.index,
                "step": e.step,
                "quantity": project_quantity(e.quantity),
                "scf_converged": e.scf_converged,
                "scf_association": e.scf_association,
            }
        segments.append({
            "id": seg.id,
            "run_type": safe_run_type(seg.run_type),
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
        "software_version": safe_version(run.software_version),
        "project": safe_proj,
        "project_status": project_status,
        "exit_status": run.exit_status,
        "parser_warning_count": len(run.parser_warnings),
        "segments": segments,
    })


def assess_quality_tool(
    workspace: WorkspaceRoot,
    arguments: Any,
    *,
    budgets: AgentBudgets = DEFAULT_BUDGETS,
) -> dict[str, Any]:
    run = _parse_snapshot(workspace, arguments, budgets=budgets)
    report = quality_report(run)
    segments = []
    for seg in report["segments"]:
        unique_lines = sorted({
            item["line"]
            for item in seg["evidence"]
            if isinstance(item, dict) and type(item.get("line")) is int and item["line"] >= 1
        })
        evidence_lines = unique_lines[: budgets.max_evidence_lines]
        omitted = max(0, len(unique_lines) - budgets.max_evidence_lines)
        segments.append({
            "segment": seg["segment"],
            "run_type": safe_run_type(seg["run_type"]),
            "status": seg["status"],
            "completed": seg["completed"],
            "electronic_converged": seg["electronic_converged"],
            "geometry_converged": seg["geometry_converged"],
            "geometry_required": seg["geometry_required"],
            "energy_usable": seg["energy_usable"],
            "reasons": list(seg["reasons"]),
            "final_energy": project_quantity(seg["final_energy"]),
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


def inspect_structure_tool(
    workspace: WorkspaceRoot,
    arguments: Any,
    *,
    budgets: AgentBudgets = DEFAULT_BUDGETS,
) -> dict[str, Any]:
    del budgets
    args = validate_object_arguments(
        arguments,
        allowed_keys=frozenset({"path", "frame"}),
        required_keys=frozenset({"path"}),
    )
    snapshot, fmt = workspace.read_structure_file(args["path"], field="path")
    has_frame = "frame" in args
    frame_arg = require_int(args["frame"], field="frame") if has_frame else -1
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


def parse_vibration_tool(
    workspace: WorkspaceRoot,
    arguments: Any,
    *,
    budgets: AgentBudgets = DEFAULT_BUDGETS,
) -> dict[str, Any]:
    args = validate_object_arguments(
        arguments,
        allowed_keys=frozenset({"path", "segment", "block", "zero_threshold_cm_1"}),
        required_keys=frozenset({"path"}),
    )
    segment = require_int(args["segment"], field="segment", minimum=1) if "segment" in args else None
    block = require_int(args["block"], field="block", minimum=1) if "block" in args else None
    threshold = (
        require_finite_number(args["zero_threshold_cm_1"], field="zero_threshold_cm_1", minimum=0.0)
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
            for s, b, line in exc.choices[: budgets.max_ambiguous_vibration_candidates]
        ]
        omitted = max(0, len(exc.choices) - budgets.max_ambiguous_vibration_candidates)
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

    if len(report.modes) > budgets.max_vibration_modes:
        raise AgentToolError(
            "limit_exceeded",
            "Observed normal-mode count exceeds fixed projection budget",
            {"path": snapshot.path, "limit": "max_vibration_modes", "budget": budgets.max_vibration_modes},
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
        "software_version": safe_version(report.software_version),
        "run_type": safe_run_type(report.run_type),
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
        "reference_electronic_energy": project_quantity(report.reference_electronic_energy),
        "diagnostic_count": len(report.diagnostics),
        "warning_count": len(report.warnings),
        "modes": modes,
    })


def check_cube_tool(
    workspace: WorkspaceRoot,
    arguments: Any,
    *,
    budgets: AgentBudgets = DEFAULT_BUDGETS,
) -> dict[str, Any]:
    args = validate_object_arguments(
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
        max_bytes=budgets.max_cube_bytes,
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
                if cube.expected_count > budgets.max_cube_values:
                    raise AgentToolError(
                        "limit_exceeded",
                        "CUBE voxel count exceeds fixed streaming budget",
                        {"path": rel_path, "limit": "max_cube_values", "budget": budgets.max_cube_values},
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


def parse_populations_tool(
    workspace: WorkspaceRoot,
    arguments: Any,
    *,
    budgets: AgentBudgets = DEFAULT_BUDGETS,
) -> dict[str, Any]:
    args = validate_object_arguments(
        arguments,
        allowed_keys=frozenset({"path", "method", "segment", "last_only"}),
        required_keys=frozenset({"path"}),
    )
    method = args.get("method", None)
    if method is not None and (type(method) is not str or method not in POPULATION_METHODS):
        raise AgentToolError("invalid_argument", "Unsupported population method", {"field": "method"})
    segment = require_int(args["segment"], field="segment", minimum=1) if "segment" in args else None
    last_only = args.get("last_only", False)
    if type(last_only) is not bool:
        raise AgentToolError("invalid_argument", "last_only must be boolean", {"field": "last_only"})

    snapshot = workspace.read_population_file(args["path"], field="path")
    try:
        report = parse_population_text(
            snapshot.text,
            dict(snapshot.provenance),
            method=method,
            segment=segment,
            last_only=last_only,
        )
    except ParseError as exc:
        raise AgentToolError("parse_error", str(exc), {"path": snapshot.path}) from exc
    except KitError as exc:
        raise AgentToolError("validation_error", str(exc), {"path": snapshot.path}) from exc

    if len(report.tables) > budgets.max_population_tables:
        raise AgentToolError(
            "limit_exceeded",
            "Population table count exceeds fixed projection budget; filter with last_only=true, method, or segment",
            {"path": snapshot.path, "limit": "max_population_tables", "budget": budgets.max_population_tables},
        )

    projected_tables = []
    for tbl in report.tables:
        shown = tbl.atoms[: budgets.max_population_atoms]
        omitted = max(0, len(tbl.atoms) - len(shown))
        projected_tables.append({
            "method": tbl.method,
            "segment": tbl.segment,
            "occurrence": tbl.occurrence,
            "spin_polarized": tbl.spin_polarized,
            "step": tbl.step,
            "complete": tbl.complete,
            "heading_line": tbl.heading.line,
            "atom_count": len(tbl.atoms),
            "atoms_omitted": omitted,
            "atoms": [
                {
                    "atom_index": a.atom_index,
                    "element": a.element,
                    "kind": a.kind,
                    "net_charge": a.net_charge,
                    "population": a.population,
                    "population_alpha": a.population_alpha,
                    "population_beta": a.population_beta,
                    "spin_moment": a.spin_moment,
                    "reference_charge": a.reference_charge,
                    "voronoi_volume_angstrom3": a.voronoi_volume_angstrom3,
                    "z_eff": a.z_eff,
                    "line": a.line,
                }
                for a in shown
            ],
            "reported_totals": dict(tbl.reported_totals),
            "computed_sums": dict(tbl.computed_sums),
            "charge_sum_discrepancy": tbl.charge_sum_discrepancy,
            "warning_count": len(tbl.warnings),
        })

    return ok_envelope({
        "source": dict(report.source),
        "source_format": report.source_format,
        "software": "CP2K",
        "software_version": safe_version(report.software_version),
        "run_type": safe_run_type(report.run_type),
        "table_count": len(projected_tables),
        "methods_found": report.methods_found,
        "all_complete": report.all_complete,
        "tables": projected_tables,
        "warnings": list(report.warnings),
    })


def compute_thermochemistry_tool(
    workspace: WorkspaceRoot,
    arguments: Any,
    *,
    budgets: AgentBudgets = DEFAULT_BUDGETS,
) -> dict[str, Any]:
    _ = budgets
    args = validate_object_arguments(
        arguments,
        allowed_keys=frozenset({
            "vibration_path", "geometry_path", "frame", "multiplicity", "confirm_reference",
            "masses_amu", "element_masses", "energy_path", "energy_segment", "segment", "block",
            "thermo_model", "active_atoms", "temperature_k", "pressure_atm", "frequency_scale",
            "low_frequency", "low_frequency_cutoff_cm_1", "symmetry_number",
        }),
        required_keys=frozenset({"vibration_path", "geometry_path", "frame", "multiplicity", "confirm_reference"}),
    )
    frame = require_int(args["frame"], field="frame", minimum=0)
    multiplicity = require_int(args["multiplicity"], field="multiplicity", minimum=1)
    confirm_reference = args["confirm_reference"]
    if type(confirm_reference) is not bool:
        raise AgentToolError("invalid_argument", "confirm_reference must be boolean", {"field": "confirm_reference"})

    masses_amu = args.get("masses_amu", None)
    if masses_amu is not None:
        if not isinstance(masses_amu, list) or not masses_amu:
            raise AgentToolError("invalid_argument", "masses_amu must be a nonempty array of numbers", {"field": "masses_amu"})
        masses_amu = [require_finite_number(v, field="masses_amu", minimum=0.0) for v in masses_amu]

    element_masses = args.get("element_masses", None)
    if element_masses is not None:
        if not isinstance(element_masses, dict) or not element_masses:
            raise AgentToolError("invalid_argument", "element_masses must be a nonempty object", {"field": "element_masses"})
        element_masses = {
            k: require_finite_number(v, field=f"element_masses.{k}", minimum=0.0)
            for k, v in element_masses.items()
        }

    segment = require_int(args["segment"], field="segment", minimum=1) if "segment" in args else None
    block = require_int(args["block"], field="block", minimum=1) if "block" in args else None
    energy_segment = require_int(args["energy_segment"], field="energy_segment", minimum=1) if "energy_segment" in args else None
    thermo_model = args.get("thermo_model", "ideal-gas")
    if type(thermo_model) is not str or thermo_model not in {"ideal-gas", "vibrational-only"}:
        raise AgentToolError("invalid_argument", "Unsupported thermo_model", {"field": "thermo_model"})
    active_atoms = args.get("active_atoms", None)
    if active_atoms is not None and type(active_atoms) is not str:
        raise AgentToolError("invalid_argument", "active_atoms must be a string", {"field": "active_atoms"})
    temperature_k = (
        require_finite_number(args["temperature_k"], field="temperature_k", minimum=0.0)
        if "temperature_k" in args else 298.15
    )
    pressure_atm = (
        require_finite_number(args["pressure_atm"], field="pressure_atm", minimum=0.0)
        if "pressure_atm" in args else 1.0
    )
    frequency_scale = (
        require_finite_number(args["frequency_scale"], field="frequency_scale", minimum=0.0)
        if "frequency_scale" in args else 1.0
    )
    low_frequency = args.get("low_frequency", None)
    if low_frequency is not None and (type(low_frequency) is not str or low_frequency not in LOW_FREQUENCY_TREATMENTS):
        raise AgentToolError("invalid_argument", "Unsupported low_frequency treatment", {"field": "low_frequency"})
    low_cutoff = (
        require_finite_number(args["low_frequency_cutoff_cm_1"], field="low_frequency_cutoff_cm_1", minimum=0.0)
        if "low_frequency_cutoff_cm_1" in args else 100.0
    )
    symmetry_number = (
        require_int(args["symmetry_number"], field="symmetry_number", minimum=1)
        if "symmetry_number" in args else None
    )

    vib_snap = workspace.read_output_file(args["vibration_path"], field="vibration_path")
    geom_snap, geom_fmt = workspace.read_structure_file(args["geometry_path"], field="geometry_path")
    if geom_fmt != "xyz":
        raise AgentToolError("invalid_argument", "geometry_path must be an .xyz or .extxyz file", {"field": "geometry_path"})

    energy_snap = None
    if "energy_path" in args:
        energy_snap = workspace.read_output_file(args["energy_path"], field="energy_path")

    try:
        result = run_builtin_thermochemistry_from_texts(
            vib_snap.text,
            dict(vib_snap.provenance),
            geom_snap.text,
            dict(geom_snap.provenance),
            frame=frame,
            masses_amu=masses_amu,
            element_masses=element_masses,
            multiplicity=multiplicity,
            temperature=temperature_k,
            pressure=pressure_atm,
            scale=frequency_scale,
            low_frequency=low_frequency,
            low_frequency_cutoff_cm_1=low_cutoff,
            symmetry_number=symmetry_number,
            confirm_reference=confirm_reference,
            segment=segment,
            block=block,
            energy_text=energy_snap.text if energy_snap is not None else None,
            energy_source=dict(energy_snap.provenance) if energy_snap is not None else None,
            energy_segment=energy_segment,
            thermo_model=thermo_model,
            active_atoms=active_atoms,
        )
    except AmbiguousVibration as exc:
        raise AgentToolError("ambiguous_vibration", str(exc), {"path": vib_snap.path}) from exc
    except AmbiguousProject as exc:
        raise AgentToolError("ambiguous_project", str(exc), {"path": energy_snap.path if energy_snap else vib_snap.path}) from exc
    except ParseError as exc:
        raise AgentToolError("parse_error", str(exc), {"path": vib_snap.path}) from exc
    except KitError as exc:
        raise AgentToolError("validation_error", str(exc), {"path": vib_snap.path}) from exc

    return ok_envelope({
        "backend": "builtin",
        "thermo_model": result["thermo_model"],
        "standard_state": result["standard_state"],
        "temperature": result["temperature"],
        "pressure": result["pressure"],
        "rotational_symmetry_number": result["rotational_symmetry_number"],
        "rotational_symmetry_origin": result["rotational_symmetry_origin"],
        "linear": result["linear"],
        "mode_count": result["mode_count"],
        "damped_low_frequency_mode_count": result["damped_low_frequency_mode_count"],
        "low_frequency_treatment": result["low_frequency_treatment"],
        "low_frequency_cutoff": result["low_frequency_cutoff"],
        "frequency_scales": result["frequency_scales"],
        "electronic_energy": result["electronic_energy"],
        "zero_point_energy": result["zero_point_energy"],
        "thermal_corrections": result["thermal_corrections"],
        "corrected_totals": result["corrected_totals"],
        "entropy": result["entropy"],
        "heat_capacity_cv": result["heat_capacity_cv"],
        "heat_capacity_cp": result["heat_capacity_cp"],
        "components": result["components"],
        "vibration_source": dict(vib_snap.provenance),
        "geometry_source": dict(geom_snap.provenance),
        "energy_source": dict(energy_snap.provenance) if energy_snap is not None else None,
        "warnings": list(result["warnings"]),
    })


def _downsample_indices(total: int, limit: int) -> list[int]:
    if total <= limit:
        return list(range(total))
    if limit <= 1:
        return [0]
    return [round(i * (total - 1) / (limit - 1)) for i in range(limit)]


_SAFE_LABEL_TOKEN_RE = re.compile(r"^[A-Za-z0-9_./+:'\[\]-]{1,64}$")
_SAFE_ENERGY_ZERO_TOKENS = frozenset({
    "auto", "fermi", "hoco", "vbm", "absolute", "none", "unknown", "cp2k_curve_native",
})
_MCP_FERMI_UNITS = frozenset({"hartree", "eV"})


def _safe_label(raw: Any, fallback: str = "<redacted>") -> str:
    if isinstance(raw, str) and _SAFE_LABEL_TOKEN_RE.fullmatch(raw):
        return raw
    return fallback


def _safe_energy_zero(raw: Any) -> str:
    if isinstance(raw, str):
        cleaned = raw.strip()
        if cleaned.lower() in _SAFE_ENERGY_ZERO_TOKENS:
            return cleaned
        if _SAFE_LABEL_TOKEN_RE.fullmatch(cleaned) and len(cleaned) <= 32:
            return cleaned
    return "redacted"


def _parse_error_details(path: str | None, exc: ParseError) -> dict[str, Any]:
    details: dict[str, Any] = {}
    if path:
        details["path"] = path
    line = getattr(exc, "line", None)
    if isinstance(line, int) and line >= 1:
        details["line"] = line
    return details


def _sanitize_dos_kinds(kinds: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sanitized: list[dict[str, Any]] = []
    for entry in kinds:
        item = dict(entry)
        if "kind" in item:
            item["kind"] = _safe_label(item["kind"])
        if "raw_columns" in item and isinstance(item["raw_columns"], list):
            item["raw_columns"] = [_safe_label(c) for c in item["raw_columns"]]
        if "shells" in item and isinstance(item["shells"], list):
            item["shells"] = [_safe_label(s) for s in item["shells"]]
        sanitized.append(item)
    return sanitized


def _sanitize_band_sets(sets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sanitized: list[dict[str, Any]] = []
    for s_info in sets:
        item = dict(s_info)
        if "special_points" in item and isinstance(item["special_points"], list):
            item["special_points"] = [
                {**pt, "label": _safe_label(pt.get("label"))}
                for pt in item["special_points"]
            ]
        sanitized.append(item)
    return sanitized


def _sanitize_band_ticks(ticks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**tk, "label": _safe_label(tk.get("label"))} for tk in ticks]


def analyze_dos_tool(
    workspace: WorkspaceRoot,
    arguments: Any,
    *,
    budgets: AgentBudgets = DEFAULT_BUDGETS,
) -> dict[str, Any]:
    args = validate_object_arguments(
        arguments,
        allowed_keys=frozenset({
            "paths", "lineshape", "fwhm_ev", "voigt_mixing", "energy_zero",
            "e_min_ev", "e_max_ev", "points", "occ_threshold", "fermi_energy_ev",
        }),
        required_keys=frozenset({"paths"}),
    )
    raw_paths = args["paths"]
    if not isinstance(raw_paths, list) or not raw_paths:
        raise AgentToolError("invalid_argument", "paths must be a nonempty array of workspace paths", {"field": "paths"})
    if len(raw_paths) > budgets.max_dos_files:
        raise AgentToolError(
            "limit_exceeded",
            "Number of DOS/PDOS files exceeds fixed budget",
            {"limit": "max_dos_files", "budget": budgets.max_dos_files},
        )
    lineshape = args.get("lineshape", "gaussian")
    if type(lineshape) is not str or lineshape not in DOS_LINESHAPES:
        raise AgentToolError("invalid_argument", "Unsupported lineshape", {"field": "lineshape"})
    fwhm_ev = require_finite_number(args["fwhm_ev"], field="fwhm_ev", minimum=0.0) if "fwhm_ev" in args else 0.1
    if fwhm_ev <= 0.0:
        raise AgentToolError("invalid_argument", "fwhm_ev must be strictly positive", {"field": "fwhm_ev"})
    voigt_mixing = require_finite_number(args["voigt_mixing"], field="voigt_mixing", minimum=0.0) if "voigt_mixing" in args else 0.5
    if voigt_mixing > 1.0:
        raise AgentToolError("invalid_argument", "voigt_mixing must be in [0, 1]", {"field": "voigt_mixing"})
    energy_zero = args.get("energy_zero", "auto")
    if type(energy_zero) is not str or energy_zero not in DOS_ENERGY_ZEROS:
        raise AgentToolError("invalid_argument", "Unsupported energy_zero", {"field": "energy_zero"})
    e_min_ev = require_finite_number(args["e_min_ev"], field="e_min_ev") if "e_min_ev" in args else None
    e_max_ev = require_finite_number(args["e_max_ev"], field="e_max_ev") if "e_max_ev" in args else None
    points = require_int(args["points"], field="points", minimum=2) if "points" in args else 1001
    if points > 50001:
        raise AgentToolError("invalid_argument", "points must be <= 50001", {"field": "points"})
    occ_threshold = require_finite_number(args["occ_threshold"], field="occ_threshold", minimum=0.0) if "occ_threshold" in args else 0.5
    if not 0.0 < occ_threshold < 2.0:
        raise AgentToolError("invalid_argument", "occ_threshold must be strictly between 0 and 2", {"field": "occ_threshold"})
    fermi_ev = require_finite_number(args["fermi_energy_ev"], field="fermi_energy_ev") if "fermi_energy_ev" in args else None

    items = []
    remaining_bytes = MAX_DISCOVER_TOTAL_BYTES
    for raw_p in raw_paths:
        snap = workspace.read_dos_file(raw_p, field="paths", remaining_total_bytes=remaining_bytes)
        remaining_bytes = max(0, remaining_bytes - int(snap.provenance["size_bytes"]))
        items.append((snap.text, dict(snap.provenance)))
    try:
        report = analyze_dos_texts(
            items,
            lineshape=lineshape,
            fwhm_ev=fwhm_ev,
            voigt_mixing=voigt_mixing,
            energy_zero=energy_zero,
            e_min_ev=e_min_ev,
            e_max_ev=e_max_ev,
            points=points,
            occ_threshold=occ_threshold,
            fermi_energy_ev=fermi_ev,
        )
    except ParseError as exc:
        err_path = getattr(exc, "source_path", None)
        if err_path is None and len(items) == 1:
            err_path = items[0][1]["path"]
        raise AgentToolError(
            "parse_error",
            "Failed to parse DOS/PDOS input file",
            _parse_error_details(err_path, exc),
        ) from exc
    except KitError as exc:
        details = {"path": items[0][1]["path"]} if len(items) == 1 else {}
        raise AgentToolError("validation_error", str(exc), details) from exc

    total_pts = len(report["energy_ev"])
    idxs = _downsample_indices(total_pts, budgets.max_dos_sample_points)
    sample_e = [report["energy_ev"][i] for i in idxs]
    total_curve = report["curves"].get("total")
    sample_total = [total_curve[i] for i in idxs] if total_curve is not None else None
    safe_warnings, _ = bounded_warnings(report["warnings"], max_warnings=budgets.max_warnings)
    return ok_envelope({
        "source_mode": report["source_mode"],
        "software": "CP2K",
        "sources": list(report["sources"]),
        "spin_polarized": report["spin_polarized"],
        "energy_unit": "eV",
        "dos_unit": report["dos_unit"],
        "energy_zero_requested": report["energy_zero_requested"],
        "energy_zero_resolved": _safe_energy_zero(report["energy_zero_resolved"]),
        "energy_reference_ev": report["energy_reference_ev"],
        "e_fermi_ev": report["e_fermi_ev"],
        "e_hoco_ev": report["e_hoco_ev"],
        "gap_type": report["gap_type"],
        "band_gap_ev": report["band_gap_ev"],
        "direct_gap_ev": report["direct_gap_ev"],
        "vbm_ev": report["vbm_ev"],
        "cbm_ev": report["cbm_ev"],
        "broadening": dict(report["broadening"]),
        "range_ev": list(report["range_ev"]),
        "total_points": total_pts,
        "sampled_points": len(idxs),
        "downsampled": total_pts > len(idxs),
        "curve_columns": [_safe_label(k) for k in report["curves"].keys()],
        "kinds": _sanitize_dos_kinds(report["kinds"]),
        "sample_energy_ev": sample_e,
        "sample_total_dos": sample_total,
        "warnings": safe_warnings,
    })


def analyze_band_structure_tool(
    workspace: WorkspaceRoot,
    arguments: Any,
    *,
    budgets: AgentBudgets = DEFAULT_BUDGETS,
) -> dict[str, Any]:
    args = validate_object_arguments(
        arguments,
        allowed_keys=frozenset({
            "path", "structure_path", "frame", "output_path", "segment",
            "occ_threshold", "energy_zero", "fermi_energy_ev",
        }),
        required_keys=frozenset({"path"}),
    )
    if "frame" in args and "structure_path" not in args:
        raise AgentToolError("invalid_argument", "frame requires structure_path", {"field": "frame"})
    if "segment" in args and "output_path" not in args:
        raise AgentToolError("invalid_argument", "segment requires output_path", {"field": "segment"})
    frame = require_int(args["frame"], field="frame") if "frame" in args else -1
    segment = require_int(args["segment"], field="segment", minimum=1) if "segment" in args else None
    occ_threshold = require_finite_number(args["occ_threshold"], field="occ_threshold", minimum=0.0) if "occ_threshold" in args else 0.5
    if not 0.0 < occ_threshold < 2.0:
        raise AgentToolError("invalid_argument", "occ_threshold must be strictly between 0 and 2", {"field": "occ_threshold"})
    energy_zero = args.get("energy_zero", "auto")
    if type(energy_zero) is not str or energy_zero not in BAND_ENERGY_ZEROS:
        raise AgentToolError("invalid_argument", "Unsupported energy_zero", {"field": "energy_zero"})
    fermi_ev = require_finite_number(args["fermi_energy_ev"], field="fermi_energy_ev") if "fermi_energy_ev" in args else None
    if fermi_ev is not None and "output_path" in args:
        raise AgentToolError("invalid_argument", "Specify either fermi_energy_ev or output_path, not both", {"field": "output_path"})

    bs_snap = workspace.read_band_file(args["path"], field="path")
    cell_angstrom = None
    if "structure_path" in args:
        st_snap, st_fmt = workspace.read_structure_file(args["structure_path"], field="structure_path")
        if st_fmt != "xyz" and "frame" in args and frame != -1:
            raise AgentToolError("invalid_argument", "frame applies only to XYZ/extXYZ files", {"field": "frame"})
        try:
            st = read_structure_text(st_snap.text, dict(st_snap.provenance), st_fmt, frame=frame)
        except ParseError as exc:
            raise AgentToolError(
                "parse_error",
                "Failed to parse structure file",
                _parse_error_details(st_snap.path, exc),
            ) from exc
        except KitError as exc:
            raise AgentToolError("validation_error", str(exc), {"path": st_snap.path}) from exc
        if st.cell is None:
            raise AgentToolError("validation_error", "Supplied structure has no cell vectors", {"path": st_snap.path})
        cell_angstrom = st.cell

    fermi_src = None
    if "output_path" in args:
        f_snap = workspace.read_fermi_file(args["output_path"], field="output_path")
        try:
            finfo = extract_fermi_from_text(f_snap.text, dict(f_snap.provenance), segment=segment)
        except ParseError as exc:
            raise AgentToolError(
                "parse_error",
                "Failed to parse Fermi output file",
                _parse_error_details(f_snap.path, exc),
            ) from exc
        except KitError as exc:
            raise AgentToolError("validation_error", str(exc), {"path": f_snap.path}) from exc
        fermi_ev = finfo["fermi_ev"]
        fermi_src = finfo["source"]

    try:
        report = parse_band_structure_text(
            bs_snap.text,
            dict(bs_snap.provenance),
            cell_angstrom=cell_angstrom,
            occ_threshold=occ_threshold,
            energy_zero=energy_zero,
            fermi_energy_ev=fermi_ev,
            fermi_source=fermi_src,
        )
    except ParseError as exc:
        raise AgentToolError(
            "parse_error",
            "Failed to parse CP2K band-structure file",
            _parse_error_details(bs_snap.path, exc),
        ) from exc
    except KitError as exc:
        raise AgentToolError("validation_error", str(exc), {"path": bs_snap.path}) from exc

    if report["set_count"] > budgets.max_band_sets:
        raise AgentToolError(
            "limit_exceeded",
            "Band-structure set count exceeds fixed budget",
            {"path": bs_snap.path, "limit": "max_band_sets", "budget": budgets.max_band_sets},
        )
    if report["total_kpoints_per_spin"] > budgets.max_band_kpoints:
        raise AgentToolError(
            "limit_exceeded",
            "Band-structure k-point count exceeds fixed budget",
            {"path": bs_snap.path, "limit": "max_band_kpoints", "budget": budgets.max_band_kpoints},
        )

    safe_warnings, _ = bounded_warnings(report["warnings"], max_warnings=budgets.max_warnings)
    return ok_envelope({
        "source": dict(report["source"]),
        "software": "CP2K",
        "observed_energy_unit": report["observed_energy_unit"],
        "energy_unit": "eV",
        "k_distance_unit": report["k_distance_unit"],
        "k_distance_convention": report["k_distance_convention"],
        "spin_polarized": report["spin_polarized"],
        "spins": list(report["spins"]),
        "occ_threshold": report["occ_threshold"],
        "energy_zero_requested": report["energy_zero_requested"],
        "energy_zero_resolved": report["energy_zero_resolved"],
        "energy_reference_ev": report["energy_reference_ev"],
        "fermi_energy_ev": report["fermi_energy_ev"],
        "set_count": report["set_count"],
        "total_kpoints_per_spin": report["total_kpoints_per_spin"],
        "band_count": report["band_count"],
        "gap_type": report["gap_type"],
        "indirect_gap_ev": report["indirect_gap_ev"],
        "direct_gap_ev": report["direct_gap_ev"],
        "vbm": report["vbm"],
        "cbm": report["cbm"],
        "direct_gap": report["direct_gap"],
        "spin_summaries": list(report["spin_summaries"]),
        "sets": _sanitize_band_sets(report["sets"]),
        "ticks": _sanitize_band_ticks(report["ticks"]),
        "warnings": safe_warnings,
    })


def compute_work_function_tool(
    workspace: WorkspaceRoot,
    arguments: Any,
    *,
    budgets: AgentBudgets = DEFAULT_BUDGETS,
) -> dict[str, Any]:
    args = validate_object_arguments(
        arguments,
        allowed_keys=frozenset({
            "cube_path", "axis", "potential_convention", "output_path", "segment",
            "fermi_energy", "fermi_unit", "vacuum_window", "dipole_correction",
            "slab_margin_angstrom", "dialect", "length_unit", "scalar_type", "scalar_unit",
        }),
        required_keys=frozenset({"cube_path"}),
    )
    if "segment" in args and "output_path" not in args:
        raise AgentToolError("invalid_argument", "segment requires output_path", {"field": "segment"})
    axis = args.get("axis", "z")
    if type(axis) is not str or axis not in {"x", "y", "z"}:
        raise AgentToolError("invalid_argument", "axis must be x, y, or z", {"field": "axis"})
    potential_convention = args.get("potential_convention", "auto")
    if type(potential_convention) is not str or potential_convention not in WF_CONVENTIONS:
        raise AgentToolError("invalid_argument", "Unsupported potential_convention", {"field": "potential_convention"})
    segment = require_int(args["segment"], field="segment", minimum=1) if "segment" in args else None
    fermi_energy = require_finite_number(args["fermi_energy"], field="fermi_energy") if "fermi_energy" in args else None
    fermi_unit = args.get("fermi_unit", "hartree")
    if type(fermi_unit) is not str or fermi_unit not in _MCP_FERMI_UNITS:
        raise AgentToolError("invalid_argument", "Unsupported fermi_unit (expected hartree or eV)", {"field": "fermi_unit"})
    vacuum_window = None
    if "vacuum_window" in args:
        vw = args["vacuum_window"]
        if not isinstance(vw, list) or len(vw) != 2:
            raise AgentToolError("invalid_argument", "vacuum_window must be [low, high]", {"field": "vacuum_window"})
        vacuum_window = (
            require_finite_number(vw[0], field="vacuum_window"),
            require_finite_number(vw[1], field="vacuum_window"),
        )
    dipole_correction = args.get("dipole_correction", None)
    if dipole_correction is not None and type(dipole_correction) is not bool:
        raise AgentToolError("invalid_argument", "dipole_correction must be boolean or null", {"field": "dipole_correction"})
    slab_margin = (
        require_finite_number(args["slab_margin_angstrom"], field="slab_margin_angstrom", minimum=0.0)
        if "slab_margin_angstrom" in args else 2.5
    )

    dialect = args.get("dialect", "auto")
    length_unit = args.get("length_unit", None)
    scalar_type = args.get("scalar_type", "auto")
    scalar_unit = args.get("scalar_unit", "auto")
    for key, val, allowed in (
        ("dialect", dialect, DIALECTS),
        ("scalar_type", scalar_type, SCALAR_TYPES),
        ("scalar_unit", scalar_unit, SCALAR_UNITS),
    ):
        if type(val) is not str or val not in allowed:
            raise AgentToolError("invalid_argument", f"Unsupported {key}", {"field": key})
    if length_unit is not None and (type(length_unit) is not str or length_unit not in {"bohr", "angstrom"}):
        raise AgentToolError("invalid_argument", "Unsupported length_unit", {"field": "length_unit"})

    fermi_info = None
    fermi_source = None
    if "output_path" in args:
        f_snap = workspace.read_fermi_file(args["output_path"], field="output_path")
        try:
            fermi_info = extract_fermi_from_text(f_snap.text, dict(f_snap.provenance), segment=segment)
        except ParseError as exc:
            raise AgentToolError(
                "parse_error",
                "Failed to parse Fermi output file",
                _parse_error_details(f_snap.path, exc),
            ) from exc
        except KitError as exc:
            raise AgentToolError("validation_error", str(exc), {"path": f_snap.path}) from exc
        fermi_source = dict(f_snap.provenance)

    options = CubeOptions(dialect=dialect, length_unit=length_unit, scalar_type=scalar_type, scalar_unit=scalar_unit)
    with workspace.open_regular_stream(
        args["cube_path"],
        field="cube_path",
        allowed_suffixes=frozenset({".cube"}),
        max_bytes=budgets.max_cube_bytes,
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
                if cube.expected_count > budgets.max_cube_values:
                    raise AgentToolError(
                        "limit_exceeded",
                        "CUBE voxel count exceeds fixed streaming budget",
                        {"path": rel_path, "limit": "max_cube_values", "budget": budgets.max_cube_values},
                    )
                report = compute_work_function_from_reader(
                    cube,
                    axis=axis,
                    potential_convention=potential_convention,
                    fermi_info=fermi_info,
                    fermi_energy=fermi_energy,
                    fermi_unit=fermi_unit,
                    vacuum_window=vacuum_window,
                    dipole_correction=dipole_correction,
                    slab_margin_angstrom=slab_margin,
                )
        except AgentToolError:
            raise
        except ParseError as exc:
            details: dict[str, Any] = {"path": rel_path}
            if reader is not None and reader.line_no >= 1:
                details["line"] = reader.line_no
            raise AgentToolError("parse_error", "Failed to parse CUBE file", details) from exc
        except KitError as exc:
            raise AgentToolError("validation_error", str(exc), {"path": rel_path}) from exc

    planes = report["planes"]
    idxs = _downsample_indices(len(planes), budgets.max_work_function_planes)
    sampled = [
        {
            "index": planes[i]["index"],
            "distance_angstrom": planes[i]["distance_angstrom"],
            "mean_potential_ev": planes[i]["mean_potential_ev"],
        }
        for i in idxs
    ]
    return ok_envelope({
        "software": "CP2K",
        "cube_source": dict(report["potential_cube"]["source"]),
        "fermi_source": fermi_source,
        "potential_convention": report["potential_convention"],
        "sign_convention": report["sign_convention"],
        "axis": report["axis"],
        "mode": report["mode"],
        "energy_unit": "eV",
        "fermi_energy_hartree": report["fermi_energy_hartree"],
        "fermi_energy_ev": report["fermi_energy_ev"],
        "vacuum_level_ev": report["vacuum_level_ev"],
        "work_function_ev": report["work_function_ev"],
        "vacuum_std_ev": report["vacuum_std_ev"],
        "vacuum_lower_ev": report["vacuum_lower_ev"],
        "vacuum_upper_ev": report["vacuum_upper_ev"],
        "work_function_lower_ev": report["work_function_lower_ev"],
        "work_function_upper_ev": report["work_function_upper_ev"],
        "dipole_step_ev": report["dipole_step_ev"],
        "dipole_step_position_angstrom": report["dipole_step_position_angstrom"],
        "slab_dipole_e_angstrom": report["fermi_provenance"].get("slab_dipole_e_angstrom"),
        "plane_count": len(planes),
        "sampled_plane_count": len(sampled),
        "downsampled": len(planes) > len(sampled),
        "sample_planes": sampled,
        "validation": dict(report["validation"]),
        "warnings": bounded_warnings(report["warnings"], max_warnings=budgets.max_warnings)[0],
    })
