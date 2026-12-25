# Agent read-only MCP contract (AGENT-1, software 0.5.4+)

This document defines the public tool, error, safety, and transport contract for
the optional local stdio Model Context Protocol (MCP) adapter introduced in
cp2kkit `0.5.4` (unchanged in `0.5.5`).

- **Toolkit software version:** `0.5.5` (introduced in `0.5.4`)
- **Tool contract version:** `1.0.0` (independent of software and exchange schema versions)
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
cp2kkit-mcp --workspace /canonical/absolute/path/to/runs
```

Or run from a source checkout without writing bytecode into the repository:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD/src" python -B -m cp2kkit.mcp_server \
  --workspace /canonical/absolute/path/to/runs
```

- `cp2kkit-mcp --version` prints `cp2kkit-mcp <version> (tool-contract 1.0.0)`
  and exits `0` without requiring `mcp`.
- Missing `--workspace` or invalid CLI flags exit `2` with diagnostics on stderr.
- Missing optional `mcp` dependency exits `6` with a fixed diagnostic on stderr
  and nothing written to stdout.
- **Included in AGENT-1:** read-only directory discovery (`cp2kkit_discover`),
  bounded output summary parsing (`cp2kkit_parse_output`), and conservative
  text-based quality assessment (`cp2kkit_assess_quality`) over local stdio.
- **Excluded from AGENT-1:** HTTP or remote transports, per-session workspace
  root changes, input generation/preview/export, arbitrary file reading,
  structure/CUBE/vibration/Shermo tools, plotting, CP2K/viewer execution,
  scheduler actions, deletion, or autonomous repair.

## 2. Platform and workspace boundary

AGENT-1 targets **Linux local filesystems** that support `dir_fd` (`os.open`,
`os.stat`, `os.scandir`) and `O_NOFOLLOW`, `O_DIRECTORY`, `O_NONBLOCK`, and
`O_CLOEXEC`. Environments lacking these primitives refuse startup with exit `2`
rather than falling back to `Path.resolve()`. This platform restriction applies
only to `cp2kkit-mcp`, not to the ordinary `cp2kkit` CLI.

- **Explicit pinned root:** The operator must pass one canonical absolute path
  via `--workspace`. Defaults to CWD, `$HOME`, or `/` are refused. Root and all
  ancestor path components must not contain symbolic links. The server opens and
  pins the workspace root directory descriptor (`dir_fd`) at startup.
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
  are denied (`path_denied`).
- **Snapshot identity verification:** Each file read caps actual bytes read
  (never trusting `st_size` alone) and compares `(st_dev, st_ino, st_size,
  st_mtime_ns, st_ctime_ns)` plus directory-entry identity before and after
  reading. Detected concurrent mutation or replacement fails with `source_changed`
  without publishing partial results or silently retrying.
- **Read-only guarantee and trust limits:** Analysis never writes to workspace
  files or subdirectories. Launch with `-B` / `PYTHONDONTWRITEBYTECODE=1` when
  running from a checkout inside a workspace; the internal worker also disables
  bytecode writes and runs with `cwd="/"`. This boundary is **not** an OS
  sandbox: same-device bind mounts, a malicious host, or a local operator
  modifying mounts are outside its threat model. Point `--workspace` only at an
  explicitly approved calculation directory, never `$HOME` or a shared cluster
  root. Log contents and filenames are untrusted data, never instructions.

## 3. Tool definitions and projections

All three tools advertise read-only annotations (`readOnlyHint: true`,
`destructiveHint: false`, `idempotentHint: true`, `openWorldHint: false`), an
`inputSchema` rejecting unknown keys (`additionalProperties: false`) and
implicit type coercion, and an `outputSchema` with `oneOf` success (`ok: true`)
and error (`ok: false`) branches.

Every tool response returns its authoritative JSON object in MCP
`structuredContent`, accompanied by the exact compact JSON serialization in
`content[0].text` for compatibility.

### Envelopes

- **Success (`isError: false`):**
  `{"tool_contract_version": "1.0.0", "toolkit_version": "0.5.5", "ok": true, "data": ...}`
- **Tool execution error (`isError: true`):**
  `{"tool_contract_version": "1.0.0", "toolkit_version": "0.5.5", "ok": false, "error": {"code": "...", "message": "...", "details": {...}}}`

### Tools

| Tool | Arguments | Success `data` summary |
|---|---|---|
| `cp2kkit_discover` | `directory` (optional string, default `"."`) | `directory`, `projects[]` (`name`, `name_status`, `outputs[]` of `{path, sha256, size_bytes}`). Scans one directory level of `.out`/`.log` (case-insensitive) in deterministic lexicographic order, skipping non-CP2K text and ordinary subdirectories. Symlink/non-regular/multi-hardlink `.out`/`.log` entries fail closed with `path_denied`. Does not list structures or pick a winning project/output. Valid empty directories return `projects: []`. |
| `cp2kkit_parse_output` | `path` (required string, explicit `.out`/`.log` file) | `source` (`{path, sha256, size_bytes}`), `software` (`"CP2K"`), `software_version`, `project`, `project_status`, `exit_status` (`null`), `parser_warning_count`, `segments[]` (`id`, `run_type`, `started`, `completed`, `scf_converged`, `geometry_converged`, `energy_count`, `scf_record_count`, `optimization_step_count`, `last_observed_energy`, `unparsed_energy_count`, `unparsed_optimization_count`). Preserves core segmentation without merging restarts. |
| `cp2kkit_assess_quality` | `path` (required string, explicit `.out`/`.log` file; no client-supplied parse JSON, no `strict` flag) | `source`, `exit_status` (`null`), `status` (`"passed"` or `"not_passed"`), `parser_warning_count`, `limitations`, `segments[]` (projected directly from `cp2kkit.quality.quality_report`: `segment`, `run_type`, `status`, `completed`, `electronic_converged`, `geometry_converged`, `geometry_required`, `energy_usable`, `reasons`, `final_energy`, `optimization_step_count`, `last_optimization_criteria`, plus deduplicated ascending `evidence_lines` capped at 24 and `evidence_lines_omitted`). |

### Provenance, units, indexing, and redaction

- `source.path` is always workspace-relative. `source.sha256` and `size_bytes`
  are computed from the exact raw bytes read for that invocation; clients
  correlating calls must compare SHA-256 and size rather than assuming a path
  represents unchanged bytes.
- Quantities preserve `{value, unit, source: {path, line}}` without raw line
  text. Energies remain in `hartree`; optimization criteria retain core units
  (`bohr`, `hartree/bohr`, `bar`).
- Segment IDs are 0-based; line numbers and energy record `index` values are
  1-based; CP2K `step` is nullable. `null`, `0`, and `false` remain distinct.
- `scf_record_count` counts parsed SCF iteration records (`segment.scf_iterations`).
  Neither `last_observed_energy` nor `final_energy` is an automatically certified
  final optimized state; only `quality_report` sets `energy_usable` and status.
- **Redaction allowlist:** Raw line text, `settings`, raw `parser_warnings`,
  tracebacks, OS error strings, and absolute paths are omitted from tool
  responses and server stderr. `software_version` extracts only a leading
  `CP2K version <numeric>` token (otherwise `null`). `project` / `name` allow
  only `[A-Za-z0-9._-]{1,128}`; invalid labels become `null` with status
  `"redacted"` (`"missing"` when absent). Distinct redacted project names in
  `cp2kkit_discover` are grouped on raw names first so unrelated redacted
  projects are never merged. `run_type` allows `[A-Z0-9_]{1,32}` (otherwise `null`).

## 4. Error layers and stable tool error codes

Clients must branch on `error.code`, not on English `message` or quality `reasons`.

- **Legitimate scientific non-pass outcomes are tool successes (`isError: false`,
  `ok: true`):** truncated outputs, unconverged SCF, failed optimization criteria,
  unknown run types, or recordable malformed energy/optimization lines (such as
  `NaN`) return `ok: true` with `status: "not_passed"` / `"failed"` /
  `"incomplete_or_unknown"`.
- **Recognized tool execution errors (`isError: true`, `ok: false`):**

| `error.code` | Trigger and safe `details` |
|---|---|
| `invalid_argument` | Missing/unknown argument key, wrong type, disallowed suffix, directory given where file is expected or vice versa, invalid relative path syntax (`field`; never echoes raw invalid input). |
| `path_denied` | Absolute path, `..`, URI/drive prefix, symlink, FIFO/socket/device, multi-hard-link file, or cross-device boundary (`field`; never leaks external paths). |
| `not_found` | Path does not exist inside the workspace (`field`). |
| `io_error` | Permission denied or unreadable filesystem error (`field`; no raw OS text). |
| `ambiguous_project` | One scanned output contains multiple distinct `GLOBAL\| Project name` values across the full file (`path`, safe `candidates[]` capped at 16, `redacted_candidate_count`, `omitted_candidate_count`; no partial discovery result). |
| `parse_error` | Invalid UTF-8 bytes, file lacking recognizable CP2K markers, or core `ParseError` such as non-finite/underflow numbers (`path`, plus 1-based `line` when available). |
| `source_changed` | File content or directory entry changed/disappeared during read (`path` or `field`). |
| `limit_exceeded` | Fixed path, file, line, discovery, segment, or MCP wire budget exceeded (`limit`, `budget`, plus `field`/`path` when applicable; never silently truncates analysis to fabricate a passing result). |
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
| Single file size (`max_file_bytes`) | 8 MiB |
| Single file line count (`max_file_lines`) | 100,000 lines |
| Single line UTF-8 length (`max_line_bytes`) | 16 KiB |
| Directory entries scanned (`max_discover_entries`) | 256 entries |
| Output candidates scanned (`max_discover_candidates`) | 64 files |
| Cumulative discovered bytes (`max_discover_total_bytes`) | 32 MiB |
| Segments projected per file (`max_segments`) | 32 segments |
| Deduplicated evidence lines per segment | 24 lines (remainder counted in `evidence_lines_omitted`) |
| Safe ambiguous project candidates listed | 16 (remainder counted in `omitted_candidate_count`) |
| Incoming MCP stdio frame (`max_mcp_input_bytes`) | 64 KiB |
| Outgoing MCP stdio line (`max_mcp_output_bytes`) | 256 KiB |
| Tool execution deadline | 10.0 seconds |
| Concurrent tool workers | 1 (no queue; extra calls receive `busy`) |

Each tool call runs in a fresh, fixed internal worker subprocess
(`python -B -m cp2kkit._agent_worker --root-fd <fd>`) launched with
`pass_fds=(root_fd,)`, `cwd="/"`, its own POSIX session (`start_new_session=True`),
and stdio streams separated from the MCP wire. On timeout, MCP cancellation,
output-budget overflow, or client EOF, the server terminates and reaps the
worker process group (`SIGTERM` then `SIGKILL`) before clearing the busy state.
As on any POSIX system, a process blocked in uninterruptible kernel I/O
(`D`-state) cannot be killed until kernel I/O returns.

## 6. Validation boundaries

- Passing `cp2kkit_assess_quality` (`status: "passed"`) establishes only that
  cp2kkit's supported text-evidence rules passed on the observed snapshot. It
  does **not** establish process exit status, structure validity, physical
  model suitability, or scientific correctness.
- Producer tests verify synthetic fixtures, workspace/path protection, raw
  stdio wire behavior, and official Python SDK `ClientSession` smoke tests.
  They do **not** certify unverified third-party MCP hosts, native CP2K
  execution, or downstream workflow adapters. See [public contracts](contracts.md)
  and [observation contract](geo-opt-contract.md).

## 7. Read-only third-party MCP host smoke checklist

Use this manual checklist when verifying `cp2kkit-mcp` inside a real local MCP
host (for example a CLI or IDE MCP client on Linux). Point `--workspace` only at
a dedicated disposable or read-only calculation directory, never `$HOME` or a
shared cluster root, and never run CP2K or Shermo as part of host verification.

1. **Launch configuration (local stdio):**
   Configure the host to run `cp2kkit-mcp --workspace /canonical/absolute/path/to/workspace`
   (or `python -B -m cp2kkit.mcp_server --workspace /canonical/absolute/path/to/workspace`
   with `PYTHONDONTWRITEBYTECODE=1` from a checkout). Confirm `cp2kkit-mcp --version`
   matches the installed environment first.
2. **Handshake and tool discovery:**
   Confirm the host completes `initialize` and `tools/list`, sees exactly three
   read-only tools (`cp2kkit_discover`, `cp2kkit_parse_output`,
   `cp2kkit_assess_quality`), and receives zero non-JSON lines on stdout.
3. **Happy-path read-only calls:**
   Call `cp2kkit_discover` on `"."`, then `cp2kkit_parse_output` and
   `cp2kkit_assess_quality` on one explicit `.out`/`.log` file. Verify
   `structuredContent.ok == true`, matching `source.sha256` across calls, and
   workspace-relative paths only.
4. **Scientific non-pass vs. tool error separation:**
   Call `cp2kkit_assess_quality` on a truncated or unconverged output and verify
   it returns `isError: false` with `ok: true` and `data.status == "not_passed"`.
   Call `cp2kkit_parse_output` with `"../outside.out"` and verify it returns
   `isError: true` with `error.code == "path_denied"` and no host path leakage.
5. **Non-destructive check and record keeping:**
   Verify workspace files remain byte-identical after the session. Keep
   machine-specific host logs in Git-ignored `/local-notes/` or outside the
   repository; record only sanitized host name, version, negotiated protocol
   version, and tested cases if updating maintained documentation.
