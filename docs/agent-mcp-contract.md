# Agent MCP contract (AGENT-1/AGENT-2+, software 0.6.2)

This document defines the public tool, error, safety, and transport contract for
the optional local stdio Model Context Protocol (MCP) adapter introduced in
cp2kkit `0.5.4` (AGENT-1), extended in `0.6.0` (AGENT-2), extended in `0.6.1`
(`1.2.0`), and extended with DOS/band-structure/work-function analysis in
`0.6.2` (`1.3.0`).

- **Toolkit software version:** `0.6.2`
- **Tool contract version:** `1.3.0` (backward-compatible minor extension of `1.2.0`; independent of software and exchange schema versions)
- **Interchange schema:** `0.1.0` (unchanged; MCP tool payloads are bounded tool
  projections and do not masquerade as full `schema_version: 0.1.0` exports)
- **Verified MCP protocol handshake baseline:** `2025-11-25` (negotiated at runtime;
  the SDK package version is not the protocol version)

The existing `cp2kkit` CLI subcommands, TUI menu numbering (`1–7`), exit codes
(`0/2/3/4/5/6/7`), exchange JSON/CSV exports, and public Python APIs remain
unchanged. The core package stays pure Python `>=3.10` with zero mandatory
runtime dependencies.

## 1. Entry point, optional dependency, and scope

Install the optional extra `cp2kkit[mcp]` (`mcp>=2.3.0,<3`) to run the local
stdio server:

```bash
# Default strictly read-only mode (12 read-only tools):
cp2kkit-mcp --workspace /canonical/absolute/path/to/runs

# Optional exclusive new-file publication and operator-pinned CP2K data dir:
cp2kkit-mcp --workspace /canonical/absolute/path/to/runs \
  --cp2k-data-dir /canonical/absolute/path/to/cp2k/data \
  --allow-publish
```

Or run from a source checkout without writing bytecode into the repository:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD/src" python -B -m cp2kkit.mcp_server \
  --workspace /canonical/absolute/path/to/runs
```

- `cp2kkit-mcp --version` prints `cp2kkit-mcp <version> (tool-contract 1.3.0)`
  and exits `0` without requiring `mcp`.
- Missing `--workspace`, invalid `--cp2k-data-dir`, or invalid CLI flags exit
  `2` with diagnostics on stderr.
- Missing optional `mcp` dependency exits `6` with a fixed diagnostic on stderr
  and nothing written to stdout.
- **Included in AGENT-1 (`1.0.0`, retained identically in `1.1.0`):** read-only
  directory discovery (`cp2kkit_discover`), bounded output summary parsing
  (`cp2kkit_parse_output`), and conservative text-based quality assessment
  (`cp2kkit_assess_quality`) over local stdio.
- **Added in AGENT-2 (`1.1.0`):**
  - Read-only structure inspection (`cp2kkit_inspect_structure`), CP2K 2026.2
    normal-mode vibration observation (`cp2kkit_parse_vibration`), bounded
    streaming scalar CUBE check (`cp2kkit_check_cube`), and zero-write input
    preview (`cp2kkit_preview_input`).
  - Opt-in (`--allow-publish`) strictly separated exclusive new-file input
    publication (`cp2kkit_publish_input`), never overwriting existing targets.
  - Optional operator-pinned read-only `--cp2k-data-dir` for data-checked
    input preview and publication without exposing host data paths.
- **Added in `0.6.1` (`1.2.0`):**
  - Read-only CP2K atomic population parsing (`cp2kkit_parse_populations` for
    Mulliken/Lowdin/Hirshfeld `.out`/`.log` and LibVori `.voronoi` files) and
    built-in pure-Python RRHO/Grimme/Truhlar thermochemistry
    (`cp2kkit_compute_thermochemistry`, zero external executables).
  - Phase 1/2 SCF mixing/smearing/restart and atomic population fields in
    `cp2kkit_preview_input` and `cp2kkit_publish_input` (`wfn_restart_file`
    strictly validated as a workspace-relative path, never opened).
- **Added in `0.6.2` (`1.3.0`):**
  - Three curated read-only aggregate tools: `cp2kkit_analyze_dos` (`.pdos`/
    `.dos`/`.bs` DOS broadening & Fermi alignment),
    `cp2kkit_analyze_band_structure` (`.bs` VBM/CBM & direct/indirect gap
    extraction), and `cp2kkit_compute_work_function` (bounded streaming
    `v_hartree` CUBE planar average + `.out`/`.pdos`/explicit Fermi level +
    dual-plateau dipole step detection).
  - Full `0.6.2` electronic-structure, centering, dipole, work-function, SCCS,
    and GC-SCF `InputSettings` fields in `cp2kkit_preview_input` and
    `cp2kkit_publish_input`.
- **Explicitly excluded:** HTTP or remote transports, per-session workspace
  root changes, arbitrary file reading, arbitrary shell execution, CP2K/Shermo/
  viewer execution, scheduler actions, file deletion or overwrite, and
  autonomous repair/reruns.

## 2. Platform, workspace, and data-directory boundaries

`cp2kkit-mcp` targets **Linux local filesystems** that support `dir_fd`
(`os.open`, `os.stat`, `os.scandir`, `os.link`, `os.unlink`) and `O_NOFOLLOW`,
`O_DIRECTORY`, `O_NONBLOCK`, and `O_CLOEXEC`. Environments lacking these
primitives refuse startup with exit `2` rather than falling back to
`Path.resolve()`. This platform restriction applies only to `cp2kkit-mcp`, not
to the ordinary `cp2kkit` CLI.

- **Explicit pinned roots:** The operator must pass one canonical absolute path
  via `--workspace`. Defaults to CWD, `$HOME`, or `/` are refused. Root and all
  ancestor path components must not contain symbolic links. When supplied,
  `--cp2k-data-dir` undergoes the exact same canonical-path, no-symlink, and
  `dir_fd` pinning checks at startup.
- **Relative POSIX paths only:** Tool arguments accept workspace-relative POSIX
  paths (`"."` is allowed for `cp2kkit_discover` `directory`). Absolute paths,
  `..` components, URI schemes (`scheme://`), drive prefixes (`C:`), backslashes,
  empty or redundant `.` components, and control/surrogate characters are rejected.
  `~`, environment variables, and percent-escapes are never expanded.
- **Same-device regular files only:** Traversal walks one component at a time
  with `dir_fd` and `O_NOFOLLOW`, rejecting cross-device mounts (`st_dev` change).
  Files are pre-screened via `lstat`, opened with `O_RDONLY | O_NOFOLLOW |
  O_NONBLOCK | O_CLOEXEC`, and verified via `fstat` before reading. Symbolic
  links, FIFOs, sockets, device nodes, and multi-hard-link files (`st_nlink > 1`)
  in the workspace are denied (`path_denied`). Known CP2K data files inside a
  pinned `--cp2k-data-dir` must be same-device regular files or single-hop
  same-directory relative aliases to a regular file in that same directory (matching
  official CP2K distributions such as `BASIS_MOLOPT_UZH -> BASIS_MOLOPT_UZH_2026.2`);
  absolute, escaping (`..` or `/`), chained, dangling, or cross-device symlinks
  remain denied (`path_denied`).
- **Snapshot identity verification:** Each file read or stream caps actual bytes
  read (never trusting `st_size` alone) and compares `(st_dev, st_ino, st_size,
  st_mtime_ns, st_ctime_ns)` plus directory-entry identity before and after
  reading. Detected concurrent mutation or replacement fails with `source_changed`
  without publishing partial results or silently retrying.
- **Default read-only guarantee and `--allow-publish` isolation:** Without
  `--allow-publish`, the server omits `cp2kkit_publish_input` from `tools/list`,
  rejects direct calls with `write_disabled`, and never writes to workspace files
  or subdirectories. With `--allow-publish`, only `cp2kkit_publish_input` may
  create new files inside already-existing workspace directories:
  - It refuses any existing target (including regular `.inp` files, JSON
    sidecars, CDD fragments, symlinks, dangling symlinks, and directories) with
    `output_exists`. It never silently overwrites or deletes files and never
    creates missing parent directories.
  - It stages temporary files inside the verified target parent `dir_fd`,
    `fsync`s them, **re-verifies source structure identity and pinned CP2K data
    file identity immediately before linking**, and publishes via exclusive
    `os.link(..., src_dir_fd=..., dst_dir_fd=...)`.
  - On any failure, rollback removes only published entries whose current
    `(st_dev, st_ino)` still matches the inode created by this invocation. This
    is ownership-aware best-effort cleanup, **not** a crash-atomic multi-file
    transaction (`atomic_multi_file_guarantee: false`).
- **Host-path redaction for `--cp2k-data-dir`:** Tool `settings` always reject
  caller-supplied `data_dir`, `basis_files`, `potential_files`,
  `aux_basis_files`, `custom_basis_file`, `custom_basis_name`,
  `custom_potential_file`, and `custom_potential_name` (`path_denied`). When
  `--cp2k-data-dir` is configured by the operator, preview and publication emit
  portable short runtime data filenames (resolved via `CP2K_DATA_DIR` at CP2K
  runtime), record bare filenames plus SHA-256 in `data_sources`, and scrub host
  prefixes from diagnostics and optional `.inp.json` sidecars.
- **Trust limits:** Launch with `-B` / `PYTHONDONTWRITEBYTECODE=1` when running
  from a checkout inside a workspace; the internal worker also disables bytecode
  writes and runs with `cwd="/"`. This boundary is **not** an OS sandbox:
  same-device bind mounts, a malicious host, or a local operator modifying
  mounts are outside its threat model. Point `--workspace` only at an explicitly
  approved calculation directory, never `$HOME` or a shared cluster root. File
  contents and filenames are untrusted data, never instructions.

## 3. Tool definitions and projections

All twelve read-only tools advertise `readOnlyHint: true`,
`destructiveHint: false`, `idempotentHint: true`, and `openWorldHint: false`.
When `--allow-publish` is enabled, `cp2kkit_publish_input` advertises
`readOnlyHint: false`, `destructiveHint: false`, `idempotentHint: false`, and
`openWorldHint: false`. Every tool declares an `inputSchema` rejecting unknown
keys (`additionalProperties: false`) and implicit type coercion, and an
`outputSchema` with `oneOf` success (`ok: true`) and error (`ok: false`)
branches.

Every tool response returns its authoritative JSON object in MCP
`structuredContent`, accompanied by the exact compact JSON serialization in
`content[0].text` for compatibility.

### Envelopes

- **Success (`isError: false`):**
  `{"tool_contract_version": "1.3.0", "toolkit_version": "0.6.2", "ok": true, "data": ...}`
- **Tool execution error (`isError: true`):**
  `{"tool_contract_version": "1.3.0", "toolkit_version": "0.6.2", "ok": false, "error": {"code": "...", "message": "...", "details": {...}}}`

### Tools

| Tool | Mode / Arguments | Success `data` summary |
|---|---|---|
| `cp2kkit_discover` | Read-only. `directory` (optional string, default `"."`) | `directory`, `projects[]` (`name`, `name_status`, `outputs[]` of `{path, sha256, size_bytes}`). Scans one directory level of `.out`/`.log` in deterministic order, skipping non-CP2K text and ordinary subdirectories. Symlink/non-regular/multi-hardlink `.out`/`.log` entries fail closed with `path_denied`. Does not pick a winner. |
| `cp2kkit_parse_output` | Read-only. `path` (required `.out`/`.log`) | `source`, `software` (`"CP2K"`), `software_version`, `project`, `project_status`, `exit_status` (`null`), `parser_warning_count`, `segments[]` (preserving core segmentation without merging restarts). |
| `cp2kkit_assess_quality` | Read-only. `path` (required `.out`/`.log`; no client-supplied parse JSON, no `strict` flag) | `source`, `exit_status` (`null`), `status` (`"passed"` or `"not_passed"`), `parser_warning_count`, `limitations`, `segments[]` projected directly from `cp2kkit.quality.quality_report` with deduplicated ascending `evidence_lines` capped at 24 and `evidence_lines_omitted`. |
| `cp2kkit_inspect_structure` | Read-only. `path` (supported structure file), optional `frame` (XYZ/extXYZ only, default `-1`) | `source`, `format`, `frame`, `frame_count`, `atom_count`, `element_counts`, `cell` (angstrom or `null`), `cell_unit`, `pbc`, `cell_volume_angstrom3`, `bounding_box_angstrom` (`min`/`max`/`span`), `coordinate_unit`, `has_selective_dynamics`. Omits raw comments and coordinate tables. |
| `cp2kkit_parse_vibration` | Read-only. `path` (`.out`/`.log`), optional `segment` (`>=1`), `block` (`>=1`), `zero_threshold_cm_1` (`>=0.0`) | `source`, `software`, `software_version`, `run_type`, `segment`, `block`, `status`, `complete`, `strict_passed`, `exit_status` (`null`), `electronic_converged` (`null`), `stationary_point` (`null`), `periodicity`, `rotovibrational_vectors`, `zero_threshold_cm_1`, `frequency_unit` (`"cm^-1"`), `counts`, `expected_mode_count_from_diagnostic`, `displacement_atom_count`, `scf_summaries`, `reference_electronic_energy`, `diagnostic_count`, `warning_count`, `modes[]` (up to 512 modes: `ordinal`, `mode_id`, `frequency_cm_1`, `classification`, `line`). |
| `cp2kkit_check_cube` | Read-only. `path` (`.cube`), optional `dialect`, `length_unit`, `scalar_type`, `scalar_unit` | `source`, `dialect`, `atom_count`, `shape`, `signed_counts`, `expected_value_count`, `origin`, `vectors`, `length_unit`, `voxel_volume`, `scalar_type`, `scalar_unit`, `orbital_header`, `potential_convention`, `traversal`, `statistics` (`value_count`, `minimum`, `maximum`, `sum`, `sum_unit`, `integral`, `positive_integral`, `negative_integral`), `warning_count`, `validation` (`format_valid: true`, `calculation_settings_verified: false`, `real_cp2k_runtime_validated: false`). Omits raw comment lines and atom coordinate lists. |
| `cp2kkit_parse_populations` | Read-only. `path` (`.out`/`.log`/`.voronoi`), optional `method` (`mulliken`/`lowdin`/`hirshfeld`/`voronoi`), `segment` (`>=1`), `last_only` | `source`, `source_format`, `software`, `software_version`, `run_type`, `table_count`, `methods_found`, `all_complete`, `tables[]` (per-table `method`, `segment`, `occurrence`, `spin_polarized`, `complete`, `atoms[]` capped at 512 with `atoms_omitted`, `reported_totals`, `computed_sums`, `charge_sum_discrepancy`, `warning_count`), `warnings[]`. |
| `cp2kkit_compute_thermochemistry` | Read-only (zero external processes). `vibration_path`, `geometry_path`, `frame`, `multiplicity`, `confirm_reference: true`, explicit `masses_amu` or `element_masses`, optional `energy_path`, `energy_segment`, `segment`, `block`, `thermo_model`, `active_atoms`, `temperature_k`, `pressure_atm`, `frequency_scale`, `low_frequency` (`harmonic`/`grimme`/`truhlar`), `low_frequency_cutoff_cm_1`, `symmetry_number` | `backend` (`"builtin"`), `thermo_model`, `standard_state`, `temperature`, `pressure`, `rotational_symmetry_number`, `rotational_symmetry_origin`, `linear`, `mode_count`, `damped_low_frequency_mode_count`, `low_frequency_treatment`, `low_frequency_cutoff`, `frequency_scales`, `electronic_energy`, `zero_point_energy`, `thermal_corrections`, `corrected_totals`, `entropy`, `heat_capacity_cv`, `heat_capacity_cp`, `components`, `vibration_source`, `geometry_source`, `energy_source`, `warnings[]`. |
| `cp2kkit_analyze_dos` | Read-only. `paths[]` (1–16 workspace-relative `.pdos`/`.dos`/`.bs` files, 32 MiB cumulative cap), optional `lineshape` (`gaussian`/`lorentzian`/`pseudo_voigt`), `fwhm_ev` (`>0`), `voigt_mixing` (`[0, 1]`), `energy_zero` (`auto`/`fermi`/`hoco`/`absolute`), `e_min_ev`, `e_max_ev`, `points` (`2..50001`), `occ_threshold` (`(0, 2)`), `fermi_energy_ev` | `source_mode`, `software`, `sources[]`, `spin_polarized`, `energy_unit` (`"eV"`), `dos_unit`, `energy_zero_requested`, `energy_zero_resolved`, `energy_reference_ev`, `e_fermi_ev`, `e_hoco_ev`, `gap_type`, `band_gap_ev`, `direct_gap_ev`, `vbm_ev`, `cbm_ev`, `broadening`, `range_ev`, `total_points`, `sampled_points`, `downsampled`, `curve_columns[]`, `kinds[]`, `sample_energy_ev[]`, `sample_total_dos`, `warnings[]`. |
| `cp2kkit_analyze_band_structure` | Read-only. `path` (`.bs`), optional `structure_path`, `frame` (XYZ only), `output_path` (`.out`/`.log`/`.pdos`), `segment` (`>=1`), `occ_threshold` (`(0, 2)`), `energy_zero` (`auto`/`vbm`/`fermi`/`absolute`), `fermi_energy_ev` | `source`, `software`, `observed_energy_unit`, `energy_unit` (`"eV"`), `k_distance_unit`, `k_distance_convention`, `spin_polarized`, `spins[]`, `occ_threshold`, `energy_zero_requested`, `energy_zero_resolved`, `energy_reference_ev`, `fermi_energy_ev`, `set_count`, `total_kpoints_per_spin`, `band_count`, `gap_type`, `indirect_gap_ev`, `direct_gap_ev`, `vbm`, `cbm`, `direct_gap`, `spin_summaries[]`, `sets[]`, `ticks[]`, `warnings[]`. |
| `cp2kkit_compute_work_function` | Read-only (bounded streaming CUBE). `cube_path` (`.cube`), optional `axis` (`x`/`y`/`z`), `potential_convention`, `output_path` (`.out`/`.log`/`.pdos`), `segment` (`>=1`), `fermi_energy`, `fermi_unit` (`hartree`/`eV`), `vacuum_window`, `dipole_correction`, `slab_margin_angstrom`, `dialect`, `length_unit` (`bohr`/`angstrom`/`null`), `scalar_type`, `scalar_unit` | `software`, `cube_source`, `fermi_source`, `potential_convention`, `sign_convention`, `axis`, `mode` (`single_plateau`/`dipole_corrected_dual_plateau`), `energy_unit` (`"eV"`), `fermi_energy_hartree`, `fermi_energy_ev`, `vacuum_level_ev`, `work_function_ev`, `vacuum_std_ev`, `vacuum_lower_ev`, `vacuum_upper_ev`, `work_function_lower_ev`, `work_function_upper_ev`, `dipole_step_ev`, `dipole_step_position_angstrom`, `slab_dipole_e_angstrom`, `plane_count`, `sampled_plane_count`, `downsampled`, `sample_planes[]`, `validation`, `warnings[]`. |
| `cp2kkit_preview_input` | Read-only (zero writes). `structure_path` (required), optional `frame`, `settings` (allowlisted semantic `InputSettings` keys), `output_path` (`.inp`, read-only collision/parent precheck), `include_input_text` (default `true`) | `source`, `data_dir_configured`, `data_sources[]`, `plan_kind` (`"dft"`/`"xtb"`/`"density_difference"`), `method`, `run_type`, `target_software`, `target_version`, `project`, `data_validation`, `runtime_validated` (`false`), `input_sha256`, `input_size_bytes`, `input_text` (or `null`), redacted `effective_settings`, `emitted_data_files`, `output_path`, `planned_files[]` (`path`, `kind`, `sha256`, `size_bytes`, `exists`, `parent_exists`), `warnings[]`, `warnings_omitted`. Reuses ARC-3 `prepare_input`/`render_input`/`build_manifest`. |
| `cp2kkit_publish_input` | Opt-in write (`--allow-publish`). `structure_path` (required), `output_path` (required `.inp`), optional `frame`, `expected_source_sha256`, `settings` | `source`, `data_dir_configured`, `data_sources[]`, `plan_kind`, `method`, `run_type`, `target_software`, `target_version`, `project`, `data_validation`, `runtime_validated` (`false`), `input_sha256`, `published_files[]` (`path`, `kind`, `sha256`, `size_bytes`), `atomic_multi_file_guarantee` (`false`), `warnings[]`, `warnings_omitted`. Exclusively creates all planned files (single `.inp`, optional `.inp.json`, or CDD bundle) and never overwrites existing targets. |

### Provenance, units, indexing, and redaction

- `source.path` and published/planned paths are always workspace-relative.
  `source.sha256` and `size_bytes` are computed from the exact raw bytes read
  for that invocation; clients correlating preview and publish calls may pass
  `expected_source_sha256` as an optimistic precondition (in addition to the
  server's mandatory internal pre-publish source identity recheck).
- Quantities preserve `{value, unit, source: {path, line}}` without raw line
  text. Energies remain in `hartree`, coordinates/cells in `angstrom`,
  frequencies in `cm^-1`, and optimization criteria in core units (`bohr`,
  `hartree/bohr`, `bar`).
- Segment IDs in `cp2kkit_parse_output`/`cp2kkit_assess_quality` are 0-based;
  `cp2kkit_parse_vibration` `segment`/`block` selectors are 1-based (matching
  `cp2kkit vibration`); line numbers and energy record `index` values are
  1-based; CP2K `step` is nullable. `null`, `0`, and `false` remain distinct.
- **Redaction allowlist:** Raw line text, `settings` from parsed outputs, raw
  `parser_warnings`, raw CUBE comment lines, tracebacks, OS error strings, and
  absolute host paths are omitted from tool responses, published `.inp.json`
  sidecars, and server stderr. `software_version` extracts only a leading
  `CP2K version <numeric>` token (otherwise `null`). `project` / `name` allow
  only `[A-Za-z0-9._-]{1,128}`; invalid labels become `null` with status
  `"redacted"` (`"missing"` when absent). `run_type` allows `[A-Z0-9_]{1,32}`
  (otherwise `null`).

## 4. Error layers and stable tool error codes

Clients must branch on `error.code`, not on English `message` or quality `reasons`.

- **Legitimate scientific non-pass or incomplete observations are tool successes
  (`isError: false`, `ok: true`):** truncated outputs, unconverged SCF, failed
  optimization criteria, unknown run types, incomplete vibration tables, or
  recordable malformed energy/optimization lines return `ok: true` with
  `status: "not_passed"` / `"failed"` / `"incomplete_or_unknown"` /
  `"incomplete"`.
- **Recognized tool execution errors (`isError: true`, `ok: false`):**

| `error.code` | Trigger and safe `details` |
|---|---|
| `invalid_argument` | Missing/unknown argument key, wrong type, disallowed suffix (for example non-`.inp` output path or non-`.cube` path), out-of-range XYZ frame, directory/file mismatch, or invalid relative path syntax (`field`; never echoes raw invalid input). |
| `path_denied` | Absolute path, `..`, URI/drive prefix, symlink, FIFO/socket/device, multi-hard-link file, cross-device boundary, forbidden host-path `settings` key (`data_dir`/`*_files`/`custom_*`), or protected source target (`field` or `path`; never leaks external paths). |
| `not_found` | Requested workspace file, directory, or publication parent directory does not exist (`field`). |
| `io_error` | Permission denied or unreadable/unwritable filesystem error (`field` or `path`; no raw OS text). |
| `ambiguous_project` | One scanned output contains multiple distinct `GLOBAL\| Project name` values across the full file (`path`, safe `candidates[]` capped at 16, `redacted_candidate_count`, `omitted_candidate_count`). |
| `ambiguous_vibration` | Multiple CP2K normal-mode blocks appear in one output without disambiguating `segment`/`block` (`path`, `candidates[]` of `{segment, block, line}` capped at 16, `omitted_candidate_count`). |
| `parse_error` | Invalid UTF-8 bytes, unsupported/corrupted structure/CUBE/output syntax, or core `ParseError` (`path`, plus 1-based `line` when available). |
| `validation_error` | Scientific or domain validation rejected the requested settings, selector, or CUBE interpretation assertion (`field` or `path`; host data paths scrubbed). |
| `output_exists` | One or more publication targets already exist (including existing `.inp`, JSON sidecar, CDD component, symlink, or directory); nothing is overwritten (`path`). |
| `write_disabled` | `cp2kkit_publish_input` called when `cp2kkit-mcp` was started without `--allow-publish` (`tool`). |
| `unsupported_filesystem` | Target filesystem rejected exclusive hard-link publication (`EOPNOTSUPP`/`ENOTSUP`/`ENOSYS`/`EPERM`/`EXDEV`/`EMLINK`); owned partial outputs and temporary files are rolled back without copy/overwrite fallback (`path`). |
| `source_changed` | Source structure, output, CUBE, directory entry, or pinned CP2K data file changed or disappeared during read or before publication, or `expected_source_sha256` mismatched (`path` or `field`). |
| `limit_exceeded` | Fixed path, file, line, discovery, segment, vibration-mode, CUBE byte/voxel, inline input text, publication file/byte, or MCP wire budget exceeded (`limit`, `budget`, plus `field`/`path` when applicable). |
| `timeout` | Worker exceeded the fixed execution deadline (`timeout_seconds`). |
| `busy` | Another tool call is already executing; no background queue is maintained. |

- **JSON-RPC protocol errors (not `CallToolResult`):** unknown tool names return
  `-32602` (`INVALID_PARAMS`); malformed outer JSON-RPC requests return `-32600`
  / `-32602`; unexpected internal server or worker failures return `-32603`
  (`INTERNAL_ERROR`) with a generic message. Oversized or non-UTF-8 incoming
  stdio frames are rejected before JSON parsing, logged with a fixed diagnostic
  on stderr, and close the connection cleanly without emitting non-JSON to stdout.

## 5. Fixed resource budgets and worker lifecycle

Budgets are fixed in code and cannot be overridden by callers:

| Budget | Limit |
|---|---:|
| Relative path UTF-8 length (`max_path_bytes`) | 1,024 bytes |
| Single text file size (`max_file_bytes`) | 8 MiB |
| Single text file line count (`max_file_lines`) | 100,000 lines |
| Single line UTF-8 length (`max_line_bytes`) | 16 KiB |
| Directory entries scanned (`max_discover_entries`) | 256 entries |
| Output candidates scanned (`max_discover_candidates`) | 64 files |
| Cumulative discovered bytes (`max_discover_total_bytes`) | 32 MiB |
| Segments projected per output (`max_segments`) | 32 segments |
| Deduplicated evidence lines per segment | 24 lines (remainder in `evidence_lines_omitted`) |
| Safe ambiguous project / vibration candidates listed | 16 (remainder in `omitted_candidate_count`) |
| Vibration normal modes projected (`max_vibration_modes`) | 512 modes |
| Population tables projected per call (`max_population_tables`) | 64 tables |
| Population table atoms projected per table (`max_population_atoms`) | 512 atoms |
| DOS input files per call (`max_dos_files`) | 16 files |
| Cumulative DOS input bytes per call (`max_discover_total_bytes`) | 32 MiB |
| DOS sampled curve points projected (`max_dos_sample_points`) | 256 points |
| Band-structure k-point sets projected (`max_band_sets`) | 16 sets |
| Band-structure k-points per spin (`max_band_kpoints`) | 512 k-points |
| Work-function sampled planes projected (`max_work_function_planes`) | 256 planes |
| Streaming CUBE byte limit (`max_cube_bytes`) | 64 MiB |
| Streaming CUBE voxel limit (`max_cube_values`) | 2,000,000 voxels |
| Inline preview `input_text` limit (`max_inline_input_text_bytes`) | 96 KiB |
| Published files per call (`max_publish_files`) | 5 files |
| Single published file limit (`max_publish_file_bytes`) | 8 MiB |
| Total published bundle limit (`max_publish_total_bytes`) | 16 MiB |
| Incoming MCP stdio frame (`max_mcp_input_bytes`) | 64 KiB |
| Outgoing MCP stdio line (`max_mcp_output_bytes`) | 256 KiB |
| Tool execution deadline | 10.0 seconds |
| Concurrent tool workers | 1 (no queue; extra calls receive `busy`) |

Each tool call runs in a fresh, fixed internal worker subprocess
(`python -B -m cp2kkit._agent_worker --root-fd <fd> [--data-fd <fd>] [--allow-publish]`)
launched with `pass_fds`, `cwd="/"`, its own POSIX session
(`start_new_session=True`), and stdio streams separated from the MCP wire. On
timeout, MCP cancellation, output-budget overflow, or client EOF, the server
terminates and reaps the worker process group (`SIGTERM` then `SIGKILL`) before
clearing the busy state. As on any POSIX system, a process blocked in
uninterruptible kernel I/O (`D`-state) cannot be killed until kernel I/O returns.

## 6. Validation boundaries

- Passing `cp2kkit_assess_quality` (`status: "passed"`), `cp2kkit_parse_vibration`
  (`strict_passed: true`), `cp2kkit_check_cube` (`format_valid: true`), or
  generating/publishing an input template (`runtime_validated: false`)
  establishes only cp2kkit's documented format, keyword, data-entry, or
  text-evidence checks. It does **not** establish CP2K process exit status,
  native execution acceptance, convergence, or scientific correctness.
- Producer tests verify synthetic fixtures, workspace/data-dir protection,
  preview/publish separation, exclusive creation and ownership-aware rollback,
  raw stdio wire behavior, and official Python SDK `ClientSession` smoke tests.
  They do **not** certify unverified third-party MCP hosts, native CP2K
  execution, or downstream workflow adapters. See [public contracts](contracts.md)
  and [observation contract](geo-opt-contract.md).

## 7. Third-party MCP host smoke checklist

Use this manual checklist when verifying `cp2kkit-mcp` inside a real local MCP
host (for example a CLI or IDE MCP client on Linux). Point `--workspace` only at
a dedicated disposable calculation directory, never `$HOME` or a shared cluster
root, and never run CP2K or Shermo as part of host verification.

1. **Read-only default launch (`--workspace` only):**
   Confirm `cp2kkit-mcp --version` prints `tool-contract 1.3.0`, `initialize`
   and `tools/list` succeed with zero non-JSON on stdout, and `tools/list`
   exposes exactly the **12** read-only tools (excluding `cp2kkit_publish_input`).
2. **Read-only inspection and preview calls:**
   Call `cp2kkit_discover`, `cp2kkit_parse_output`, `cp2kkit_assess_quality`,
   `cp2kkit_inspect_structure`, `cp2kkit_parse_vibration`, `cp2kkit_check_cube`,
   `cp2kkit_parse_populations`, `cp2kkit_compute_thermochemistry`,
   `cp2kkit_analyze_dos`, `cp2kkit_analyze_band_structure`,
   `cp2kkit_compute_work_function`, and `cp2kkit_preview_input`. Verify
   `structuredContent.ok == true`, workspace-relative paths only, and zero
   filesystem changes afterward.
3. **Scientific non-pass vs. tool error separation:**
   Verify truncated outputs return `isError: false`, `ok: true`,
   `status: "not_passed"`. Verify `"../outside.out"` returns `isError: true`,
   `error.code: "path_denied"`, and calling `cp2kkit_publish_input` without
   `--allow-publish` returns `error.code: "write_disabled"`.
4. **Opt-in publication check (`--allow-publish`, optional `--cp2k-data-dir`):**
   On a disposable workspace, verify `tools/list` exposes all **13** tools,
   `cp2kkit_publish_input` creates a new `.inp` matching preview `input_sha256`,
   and repeating the exact same call returns `error.code: "output_exists"`
   without modifying the published file or leaking host paths.
5. **Record keeping:**
   Keep machine-specific host logs in Git-ignored `/local-notes/` or outside the
   repository; record only sanitized host name, version, negotiated protocol
   version, and tested cases if updating maintained documentation.
