"""Input settings parsing, preview, and guarded exclusive publication Agent tools."""

from __future__ import annotations

import copy
from dataclasses import asdict
from pathlib import Path, PurePosixPath
from typing import Any

from ._agent_common import (
    DEFAULT_BUDGETS,
    SHA256_HEX_RE,
    AgentBudgets,
    bounded_warnings,
    ok_envelope,
    require_finite_number,
    require_int,
    scrub_host_prefix,
    scrub_manifest_paths,
    validate_object_arguments,
)
from ._agent_schemas import (
    ALLOWED_SETTINGS_FIELDS,
    BOOL_SETTINGS,
    FLOAT_SETTINGS,
    FORBIDDEN_SETTINGS_FIELDS,
    INT_SETTINGS,
    NULLABLE_FLOAT_SETTINGS,
    NULLABLE_INT_SETTINGS,
    NULLABLE_STRING_SETTINGS,
    STRING_SETTINGS,
)
from .agent_workspace import AgentToolError, WorkspaceRoot, validate_relative_path
from .density_workflow import DensityDifferencePlan, bundle_paths
from .errors import KitError, ParseError
from .inputgen import (
    InputSettings,
    build_manifest,
    plan_output_files,
    prepare_input,
    render_input,
)
from .structure import read_structure_text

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


def parse_agent_settings(raw_settings: Any, *, data_dir_path: str | None) -> InputSettings:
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
        if key in STRING_SETTINGS:
            if type(value) is not str:
                raise AgentToolError("invalid_argument", f"Expected string for {field}", {"field": field})
            parsed[key] = value
        elif key in NULLABLE_STRING_SETTINGS:
            if value is not None and type(value) is not str:
                raise AgentToolError("invalid_argument", f"Expected string or null for {field}", {"field": field})
            if key == "wfn_restart_file" and value is not None:
                rel_wfn, _parts = validate_relative_path(value, field=field, allow_dot=False)
                parsed[key] = rel_wfn
            else:
                parsed[key] = value
        elif key in BOOL_SETTINGS:
            if type(value) is not bool:
                raise AgentToolError("invalid_argument", f"Expected boolean for {field}", {"field": field})
            parsed[key] = value
        elif key in INT_SETTINGS:
            parsed[key] = require_int(value, field=field)
        elif key in NULLABLE_INT_SETTINGS:
            parsed[key] = None if value is None else require_int(value, field=field)
        elif key in FLOAT_SETTINGS:
            parsed[key] = require_finite_number(value, field=field)
        elif key in NULLABLE_FLOAT_SETTINGS:
            parsed[key] = None if value is None else require_finite_number(value, field=field)
        elif key == "cell":
            if value is None:
                parsed[key] = None
            else:
                if not isinstance(value, list) or len(value) != 3:
                    raise AgentToolError("invalid_argument", "cell must be null or three numbers", {"field": field})
                parsed[key] = tuple(require_finite_number(item, field=field) for item in value)
        elif key == "kpoints":
            if not isinstance(value, list) or len(value) != 3:
                raise AgentToolError("invalid_argument", "kpoints must be three positive integers", {"field": field})
            parsed[key] = tuple(require_int(item, field=field, minimum=1) for item in value)
        elif key == "cube_stride":
            if value is None:
                parsed[key] = None
            else:
                if not isinstance(value, list) or len(value) != 3:
                    raise AgentToolError("invalid_argument", "cube_stride must be null or three positive integers", {"field": field})
                parsed[key] = tuple(require_int(item, field=field, minimum=1) for item in value)
        elif key == "dft_plus_u":
            if not isinstance(value, list):
                raise AgentToolError("invalid_argument", "dft_plus_u must be an array of [element, L, Ueff]", {"field": field})
            entries = []
            for item in value:
                if not isinstance(item, list) or len(item) != 3 or type(item[0]) is not str:
                    raise AgentToolError("invalid_argument", "Each dft_plus_u entry must be [element, L, Ueff]", {"field": field})
                entries.append((item[0], require_int(item[1], field=field), require_finite_number(item[2], field=field)))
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
                    entries.append((item[0], require_finite_number(item[1], field=field)))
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
        elif key == "center_point":
            if value is None:
                parsed[key] = None
            else:
                if not isinstance(value, list) or len(value) != 3:
                    raise AgentToolError("invalid_argument", "center_point must be null or three numbers", {"field": field})
                parsed[key] = tuple(require_finite_number(item, field=field) for item in value)
        elif key == "band_kpoint_sets":
            if value is None or not isinstance(value, (str, list)):
                raise AgentToolError("invalid_argument", "band_kpoint_sets must be a string or array", {"field": field})
            from .electronic_structure import parse_band_kpoint_sets
            try:
                parsed[key] = parse_band_kpoint_sets(value)
            except (KitError, ValueError) as exc:
                raise AgentToolError("invalid_argument", str(exc), {"field": field}) from exc
        else:
            raise AgentToolError("invalid_argument", "Unsupported input setting", {"field": field})

    if data_dir_path is not None:
        parsed["data_dir"] = data_dir_path

    try:
        return InputSettings.from_config(parsed)
    except (KitError, TypeError, ValueError) as exc:
        raise AgentToolError(
            "validation_error",
            scrub_host_prefix(str(exc), data_dir_path),
            {"field": "settings"},
        ) from exc


def collect_and_verify_data_sources(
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
            display_path = basename if data_root is not None else scrub_host_prefix(raw_path, data_dir_path)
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
        frame = require_int(raw_frame, field="frame")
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

    settings = parse_agent_settings(raw_settings, data_dir_path=data_dir_path)
    try:
        plan = prepare_input(structure, settings, _portable_data_names=data_root is not None)
    except (KitError, ParseError) as exc:
        raise AgentToolError(
            "validation_error",
            scrub_host_prefix(str(exc), data_dir_path),
            {"field": "settings"},
        ) from exc

    data_source_refs, verified_data = collect_and_verify_data_sources(plan, data_root, data_dir_path)
    return snapshot, plan, data_dir_path, data_source_refs, verified_data


def _validate_inp_output_path(raw_output_path: Any, *, field: str = "output_path") -> str:
    rel_out, _parts = validate_relative_path(raw_output_path, field=field, allow_dot=False)
    if PurePosixPath(rel_out).suffix.lower() != ".inp":
        raise AgentToolError("invalid_argument", "Output path must use the .inp suffix", {"field": field})
    return rel_out


def preview_input_tool(
    workspace: WorkspaceRoot,
    arguments: Any,
    *,
    data_root: WorkspaceRoot | None = None,
    budgets: AgentBudgets = DEFAULT_BUDGETS,
) -> dict[str, Any]:
    args = validate_object_arguments(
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
    manifest = scrub_manifest_paths(build_manifest(plan, text), data_dir_path)
    text_bytes = text.encode("utf-8")
    if include_text and len(text_bytes) > budgets.max_inline_input_text_bytes:
        raise AgentToolError(
            "limit_exceeded",
            "Rendered input text exceeds inline preview byte budget; retry with include_input_text=false",
            {"limit": "max_inline_input_text_bytes", "budget": budgets.max_inline_input_text_bytes},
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

    warnings, omitted = bounded_warnings(manifest["warnings"], max_warnings=budgets.max_warnings)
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


def publish_input_tool(
    workspace: WorkspaceRoot,
    arguments: Any,
    *,
    allow_publish: bool = False,
    data_root: WorkspaceRoot | None = None,
    budgets: AgentBudgets = DEFAULT_BUDGETS,
) -> dict[str, Any]:
    if not allow_publish:
        raise AgentToolError(
            "write_disabled",
            "Input publication is disabled; start cp2kkit-mcp with --allow-publish to enable exclusive file creation",
            {"tool": "cp2kkit_publish_input"},
        )
    args = validate_object_arguments(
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
    manifest = scrub_manifest_paths(build_manifest(plan, text), data_dir_path)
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
    warnings, omitted = bounded_warnings(all_warnings, max_warnings=budgets.max_warnings)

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
