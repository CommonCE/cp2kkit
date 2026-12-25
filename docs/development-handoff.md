# Development handoff: 0.5.4 and follow-up priorities

Task keyword: **CP2KKIT-NEXT**.

Use English for maintained documentation, code, CLI/TUI messages and tests unless
the user explicitly requests another communication language. Preserve original
scientific keywords, quotations, units, paths and user data. Keep source provenance
and historical validation evidence separate from current checks.

## Start here

1. Read [AGENTS.md](../AGENTS.md) and the
   [development rules](../.agents/DEVELOPMENT.md), then inspect the working tree
   and actual implementation.
2. Check the [roadmap](roadmap.md) for stage scope and the
   [contract index](contracts.md) before changing public behavior.
3. Use the [history index](history/README.md) for closed milestones and their
   evidence; historical test counts are not current totals.

## Current handoff: 0.5.4

**AGENT-1** is implemented as an optional read-only local stdio MCP adapter
(`cp2kkit-mcp --workspace /canonical/absolute/path`, optional extra
`cp2kkit[mcp]` declaring `mcp>=2.3.0,<3`). The software is `0.5.4`, tool
contract version is `1.0.0`, and exchange schema `0.1.0`, core stdlib-only
dependencies, CLI subcommands, TUI menu numbering (`1–7`), and exit codes
(`0/2/3/4/5/6/7`) are unchanged. See the
[Agent MCP contract](agent-mcp-contract.md).

- Shared internal helpers (`io.decode_utf8_with_provenance`,
  `discovery.classify_output_text`, `parser.parse_output_text`, plus optional
  structured `AmbiguousProject.candidates` / `ParseError.line`) let
  `agent_workspace.py`, `agent.py`, `_agent_worker.py`, and `mcp_server.py`
  reuse domain logic without duplicating scientific rules or re-opening files
  by path.
- `cp2kkit-mcp` exposes `cp2kkit_discover`, `cp2kkit_parse_output`, and
  `cp2kkit_assess_quality` over Linux `dir_fd` + `O_NOFOLLOW` workspace
  boundaries, redacted projections, fixed resource/wire budgets, strict UTF-8
  stdio framing, and a single-flight isolated worker reaped on timeout,
  cancellation, or EOF. Missing `mcp` exits `6`.
- Follow-up tracks remain unassigned unless scheduled: native-format evidence
  expansion, **PERF-1**, **AGENT-2**, and **AGENT-3**.

### Recorded 0.5.4 closeout checks (Linux)

- Python 3.12.16 full environment (Matplotlib and Rich, without `mcp`): **868**
  unit tests run, **864** passed and **4** optional MCP tests skipped (exit
  `0`); `compileall` with a temporary `PYTHONPYCACHEPREFIX`,
  `cp2kkit --version` (`cp2kkit 0.5.4`), `cp2kkit-mcp --version`
  (`cp2kkit-mcp 0.5.4 (tool-contract 1.0.0)`), and
  `scripts/check_packaging.py --metadata-only` passed.
- Python 3.12.16 isolated `[mcp]` environments (without Matplotlib or Rich):
  - `mcp 2.4.1`: **868** unit tests run, **861** passed and **7** skipped
    (**6** optional Matplotlib + **1** missing-MCP subprocess check, exit `0`);
    offline wheel installation and installed `cp2kkit-mcp` console-script smoke
    via official `ClientSession` (negotiated protocol `2025-11-25`) passed.
  - `mcp 2.3.0`: focused `tests.test_agent_workspace`, `tests.test_agent`, and
    `tests.test_mcp_server` ran **24** tests (**23** passed, **1** missing-MCP
    subprocess check skipped, exit `0`).
- Python 3.14.10 core-only environment (no Matplotlib, Rich, or `mcp`): **868**
  unit tests run, **858** passed and **10** skipped (**6** optional Matplotlib
  + **4** optional MCP, exit `0`); `compileall` with a temporary
  `PYTHONPYCACHEPREFIX` and `cp2kkit --version` (`cp2kkit 0.5.4`) passed.
- Offline packaging (`scripts/check_packaging.py --run-sdist-tests --json`,
  Python 3.14.10): passed (exit `0`). Built `cp2kkit-0.5.4.tar.gz` (**212**
  members) and `cp2kkit-0.5.4-py3-none-any.whl` (**61** members), passed
  extracted-sdist `unittest`, and passed all **11** isolated clean-venv smoke
  checks (`pip`), including `cp2kkit-mcp --version` and missing-extra exit `6`.
- Maintained-text checks (`tests.test_project_text`), `git diff --check`, and a
  local Markdown audit across **52** maintained Markdown files passed (**0**
  broken file links, **0** broken anchors).
- **Not locally verified in this closeout:** Python `3.10`/`3.11`/`3.13`
  interpreters, Ruff/mypy execution, third-party MCP hosts beyond official
  Python SDK `ClientSession` and raw stdio pipes, real CP2K or external Shermo
  execution, and PyPI publication.

## Previous baseline: 0.5.3

The [0.5.2 review fixes](known-issue-fixes.md) are implemented: last-step
optimization contradictions, banner and diagnostic matching, directory
selection, and single-file rollback. The software is `0.5.3`; exchange schema
`0.1.0` and exit-code meanings are unchanged. The observation contract documents
which verdicts and directory-selection outcomes can change. Whole-file memory
use remains [PERF-1](roadmap.md#review-follow-up-backlog); **AGENT-1** is still next.

### Recorded 0.5.3 closeout checks (Linux)

- Python 3.12.16 full environment (with Matplotlib and Rich): **844** unit tests
  passed with **0** skips (exit `0`); `compileall` with a temporary
  `PYTHONPYCACHEPREFIX`, `cp2kkit --version` (`cp2kkit 0.5.3`), and
  `scripts/check_packaging.py --metadata-only` passed.
- Python 3.14.10 core-only environment (no Matplotlib or Rich): **844** unit
  tests run, **838** passed and **6** optional Matplotlib tests skipped
  (exit `0`); `compileall` with a temporary `PYTHONPYCACHEPREFIX` and
  `cp2kkit --version` (`cp2kkit 0.5.3`) passed.
- Offline packaging (`scripts/check_packaging.py --run-sdist-tests --json`,
  Python 3.14.10): passed (exit `0`). Built `cp2kkit-0.5.3.tar.gz` (**204**
  members, including `docs/known-issue-fixes.md` and
  `src/cp2kkit/output_records.py`) and `cp2kkit-0.5.3-py3-none-any.whl`
  (**57** members), passed extracted-sdist `unittest`, and passed all **9**
  isolated clean-venv smoke checks (`pip`).
- Maintained-text checks (`tests.test_project_text`), `git diff --check`, and a
  local Markdown link audit across **51** maintained Markdown files passed
  (**0** broken file links, **0** broken anchors).
- **Not locally verified in this closeout:** Python `3.10`/`3.11`/`3.13`
  interpreters, Ruff/mypy execution, real CP2K or external Shermo execution,
  and PyPI publication.

## Previous documentation baseline: 0.5.2

DOC-1 is the documentation stage of the
[0.5.x release sequence](roadmap.md#planned-05x-release-sequence). It organizes
current capabilities by workflow, focuses the roadmap and handoff on active work,
and archives closed roadmap narratives and handoffs with their original evidence.
Existing closeout, validation, contract and third-party documents remain in place.

- **Version sync:** Software `0.5.2`, exchange schema `0.1.0`. Apart from the
  software version, no runtime, API, CLI, TUI, exit-code or contract changes.
- **Next stage:** `AGENT-1`, the planned read-only local stdio MCP adapter.
  Start with stable tool/error contracts over shared discovery, parsing and
  quality assessment. Keep MCP optional and do not add execution or generation
  to this stage. See the [Agent track](roadmap.md#planned-agent-integration-and-optional-mcp-support).

### Initial DOC-1 closeout (Linux)

- Python 3.12.16 and 3.14.10 were tested in separate core-only environments
  (no Matplotlib or Rich). Each ran **835** tests: **829** passed and **6**
  optional Matplotlib tests were skipped (exit `0`). `compileall` with a
  temporary `PYTHONPYCACHEPREFIX` and `cp2kkit --version` (`cp2kkit 0.5.2`)
  passed in both environments; `git diff --check` also passed.
- Offline packaging (`scripts/check_packaging.py`, Python 3.14.10): the metadata
  audit and `--run-sdist-tests --json` passed. The check built
  `cp2kkit-0.5.2.tar.gz` (202 members, including `docs/history/`) and
  `cp2kkit-0.5.2-py3-none-any.whl` (56 members), ran the extracted-sdist tests,
  and passed all 9 isolated clean-venv smoke checks (`pip`).
- Maintained-text tests passed. The link audit found no broken links in files
  changed at initial closeout; three pre-existing anchor mismatches remained
  in the then-untouched `docs/closeout-0.4.3.md` and `docs/vibration-contract.md`.

### DOC-1 review fixes and rechecks (Linux)

- The first round clarified the README's molecular Shermo `--energy-output`
  example, distinguished `parse` JSON and CSV from the `plot --kind convergence`
  CSV sidecar, and corrected the development rules' MVP baseline link.
- The second round aligned the recorded `cp2kkit-viewer` `0.2.1` and `0.2.2`
  synthetic headless smoke coverage, clarified the `.inp` and standalone
  `view --overwrite` exceptions and surface-vibration fixed-atom scope, and
  fixed the architecture's MVP link and all three vibrational anchors.
- The post-fix Python 3.12.16 environment had Matplotlib and Rich installed:
  **835** unit tests passed with **0** skips (exit `0`). Focused
  `tests.test_project_text`, `compileall`, the packaging metadata audit
  (`--metadata-only --json`), `cp2kkit --version` (`cp2kkit 0.5.2`), and
  `git diff --check` passed. The local Markdown audit found **0** broken file
  links and **0** broken anchors across **50** maintained Markdown files.

### Remaining verification

- The offline sdist/wheel build and clean-venv smoke were not repeated after
  the review fixes. For a release checkout, verify it includes the
  [history index and both archives](history/README.md) before rerunning
  `python scripts/check_packaging.py --run-sdist-tests --json`.
- DOC-1 did not verify Python `3.10`/`3.11`/`3.13`, Ruff/mypy execution,
  native CP2K calculations, external Shermo execution, interactive X11 viewer
  rendering, or PyPI publication.

## Previous code baseline: 0.5.1

Version 0.5.1 added bounded molecular-orbital and electrostatic-potential CUBE
post-processing. It expanded scalar recognition without relaxing the density-only
rules of `cube-diff` and `cube-planar`.

- `cube-mo` (TUI **6/4**) streams normalization, signed lobe weights and `V_IPR`,
  recommends display isovalues, and can export orbital density and planar data.
- `cube-esp` (TUI **6/5**) converts explicit potential conventions and units,
  exports optional converted CUBEs and planar data, and computes bounded
  density-isosurface statistics. These are not work functions or general
  all-electron nuclear ESP validation.
- The optional viewer bridge supports interactive `--view` and headless
  `--render-png`, including batch `cube-mo --render-dir`. It checks source
  identity for MO/ESP rendering, protects PNG targets and avoids double ESP
  sign flips. See the [MO and ESP contract](cube-mo-esp-contract.md) for scope
  and companion-version requirements.

### Recorded 0.5.1 closeout checks (Linux)

- Python 3.12.16 full environment (with Matplotlib and Rich): **835** tests
  passed, **0** skipped; `compileall` (temp `PYTHONPYCACHEPREFIX`),
  `cp2kkit --version` (`cp2kkit 0.5.1`), and `git diff --check` passed.
- Python 3.14.10 core-only environment (no optional extras): **835** tests
  run, **6** optional Matplotlib skips, exit `0`.
- Final working-tree offline sdist/wheel build and clean-venv smoke
  (`scripts/check_packaging.py --run-sdist-tests --json` with Python
  3.14.10): built `cp2kkit-0.5.1.tar.gz` (198 members) and
  `cp2kkit-0.5.1-py3-none-any.whl` (56 members), passed extracted-sdist
  `unittest`, and passed all 9 isolated clean-venv smoke checks (`pip`).
- Companion `cp2kkit-viewer` headless smoke (`DISPLAY=` unset, synthetic CUBEs):
  - `cp2kkit-viewer 0.2.1`: verified base MO (`--iso-sign pos`) and
    mixed-unit angstrom/bohr ESP overlay `--render-png` without `0.2.2`-only
    flags.
  - `cp2kkit-viewer 0.2.2` (`cargo test --locked -q`: 78 unit + 28 headless
    PNG tests): verified `--render-png=PATH` normalization, standard MO/ESP,
    mixed-unit angstrom/bohr ESP color mapping without double flip, single-peak
    and asymmetric sign-filtered (`--iso-sign pos|neg`) MO defaults, explicit
    `--iso` preservation, binary64 strict-interior threshold checks, scaled
    `V_IPR`, intra-cell + cross-cell exact-face ESP deduplication, direct
    two-weight ESP interpolation, large-origin area invariance, and
    pre/post-launch SHA-256 render provenance checks.
- **Not locally tested / unverified:** real CP2K calculations, interactive
  X11 GUI rendering, Python `3.10`/`3.11`/`3.13` interpreters, Ruff/mypy
  execution, and PyPI publication.

### Earlier records

See the [archived 0.4.3–0.5.0 handoffs](history/handoffs-0.4-0.5.0.md) for
PKG-1, prior source-tree checks and bounded native follow-ups. The original
closeouts remain in place: [0.4.1](closeout-0.4.1.md), [0.4.2](closeout-0.4.2.md),
[0.4.3](closeout-0.4.3.md) and [0.4.4](closeout-0.4.4.md).

## Execution boundaries and delivery report

This handoff does not authorize CP2K/Shermo execution, scheduler submissions,
replacement of scientific results, dependency installation, package publication,
Git commits, tags or pushes. Use existing outputs read-only and disposable test
artifacts; retain unknown evidence as unknown. Do not add consumer-specific
databases, private fixtures or workflow-engine dependencies.

Report changed paths, actual API/CLI/menu usage, contract and migration impacts,
representative synthetic results, checks actually run and remaining gaps. Distinguish
completed work from follow-up proposals. Do not claim native/scientific validation
or downstream integration from producer tests.
