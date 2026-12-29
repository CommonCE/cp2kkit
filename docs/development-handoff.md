# Development handoff: 0.6.1 and follow-up priorities

Task keyword: **CP2KKIT-NEXT**.

Use English for maintained documentation, code, CLI/TUI messages, and tests
unless the user explicitly requests another communication language. Preserve
original scientific keywords, units, paths, and provenance, and keep historical
validation records separate from current checks.

## Start here

1. Read [AGENTS.md](../AGENTS.md) and
   [development rules](../.agents/DEVELOPMENT.md), then inspect the working tree
   and actual implementation.
2. Check the [roadmap](roadmap.md) for stage scope and
   [public contracts](contracts.md) before changing externally visible behavior.
3. Use [CHANGELOG.md](../CHANGELOG.md) and [history index](history/README.md)
   for closed milestones; historical test counts are not current totals.

## Current handoff: 0.6.1

Software `0.6.1` completes the pre-wave `agent.py` split, SCF/restart controls,
atomic population input/parsing, built-in pure-Python RRHO/quasi-harmonic
thermochemistry and IR broadening/plotting, MCP tool contract `1.2.0` (9
read-only tools by default + 1 opt-in `--allow-publish` tool), and anonymized
real CP2K `2026.2` (`git:c92cc08`) fixtures closing the `CELL_OPT`, population,
and IR intensity gaps.

Invariants preserved: pure Python `>=3.10` stdlib core (`dependencies: []`),
exchange schema `0.1.0`, CLI exit codes (`0/2/3/4/5/6/7`), TUI main-menu
numbering (`1–7`), and byte-identical `0.6.0` default generated inputs.

### Recorded 0.6.1 checks (Linux)

- **Python 3.12.16 (Matplotlib + Rich, without `mcp`):** **931** unit tests run
  (**926** passed, **5** optional `mcp` SDK skips, exit `0`), `compileall`
  (temporary `PYTHONPYCACHEPREFIX`), `cp2kkit --version` (`cp2kkit 0.6.1`),
  `cp2kkit-mcp --version` (`cp2kkit-mcp 0.6.1 (tool-contract 1.2.0)`),
  `scripts/check_packaging.py --metadata-only --json`, `tests.test_project_text`,
  full **53**-file Markdown link/anchor audit (**0** broken files/anchors), and
  `git diff --check` passed.
- **Python 3.14.10 (core-only, without Matplotlib/Rich/`mcp`):** **931** unit
  tests run (**920** passed, **11** skipped: **6** optional Matplotlib + **5**
  optional `mcp`, exit `0`) and `compileall` passed.
- **Offline packaging (`scripts/check_packaging.py --run-sdist-tests --json`,
  Python 3.14.10):** passed (exit `0`). Built `cp2kkit-0.6.1.tar.gz` (**243**
  members) and `cp2kkit-0.6.1-py3-none-any.whl` (**71** members), passed
  extracted-sdist `unittest`, and passed all **11** isolated clean-venv smoke
  checks (`pip`).
- **Built-in vs. external Shermo 2.6.2 parity:** Direct numerical checks on
  low-frequency modes (`[25, 65, 180] cm^-1`, 298.15 K, 1 atm, `sigma=2`) across
  `truhlar` (unscaled/scaled, `-ilowfreq 1`) and `grimme` (unscaled/scaled,
  `-ilowfreq 2`) matched every printed Shermo digit (`ZPE`, `dU`, `dH`, `dG`,
  `S`, `CV`).
- **Authorized disposable real-tool E2E checks (CP2K `2026.2` + Shermo `2.6.2`):**
  Verified `NEW_PULAY_MIXING` + `MARZARI_VANDERBILT` + WFN restart continuation
  (`Si2`), Mulliken/Lowdin/Self-Consistent Hirshfeld/LibVori Voronoi generation
  and `populations --strict` parsing (`NH3`), linear `CO2` `GEO_OPT` -> `ENERGY`
  -> `VIBRATIONAL_ANALYSIS` with IR (`ir-spectrum --plot-png` + built-in vs.
  Shermo `Total G` agreement within `5e-8` Hartree), and live MCP `1.2.0`
  dispatch/guard checks.
- **Not locally verified in this round:** Python `3.10`/`3.11`/`3.13`
  interpreters, `cp2kkit[mcp]` live SDK transport tests (5 skipped without
  `mcp` installed), Ruff/mypy, third-party MCP hosts, and PyPI publication.

### Next planned stages

See [active priorities](roadmap.md#active-priorities-and-post-054-planning):

1. **`0.6.2` (next):** Electronic structure (`&PRINT/&DOS`, `&PDOS`,
   `&KPOINT_SET`, built-in `.pdos`/`.bs` parsing and plotting) and
   surface/electrochemistry (`213` centering, dipole correction, built-in
   work-function workflow, optional SCCS / bounded GC-SCF).
2. **`0.6.3`:** Reaction paths and transition states (CI-NEB / BAND & Dimer
   inputs, linear/IDPP initial paths, BAND output analysis).
3. **`0.6.4`:** Self-contained 3D CUBE analysis (periodic Bader, periodic
   REPEAT, 2D/1D slices, extra CUBE channels) under optional `cp2kkit[science]`.

## Previous 0.5.2–0.6.0 baselines

Detailed release notes live in [CHANGELOG.md](../CHANGELOG.md). Summary of
closed baselines:

| Version | Milestone | Highlights and recorded verification |
|---|---|---|
| `0.6.0` | **ARC-3 + AGENT-2** | Decoupled `prepare_input`/`render_input`/`build_manifest`/`publish_input`, MCP `1.1.0` (preview + opt-in exclusive publish + `--cp2k-data-dir`), `--poisson-solver` (`214`) + cubic `WAVELET` checks, strict `.restart` `MULTIPLE_UNIT_CELL 1 1 1`. Verified on Python 3.12.16/3.14.10 (`903` tests), isolated `mcp 2.3.0`/`2.4.1`, offline sdist/wheel build, and real CP2K `2026.2` E2E checks. |
| `0.5.5` | **PERF-1 + ROB-1** | Hardened CP2K `(6E13.5E3)` CUBE parsing, bounded streaming discovery/output parsing (`parse_output` 105 MiB -> 0.86 MiB peak), explicit unsupported-hard-link diagnostics, real-fixture matrix. Verified on Python 3.12.16/3.14.10 (`879` tests) and offline sdist/wheel build. |
| `0.5.4` | **AGENT-1** | Optional read-only local stdio MCP adapter (`cp2kkit-mcp`, `1.0.0`) with Linux `dir_fd`/`O_NOFOLLOW` boundary and isolated worker. Verified on Python 3.12.16/3.14.10 (`868` tests), `mcp 2.3.0`/`2.4.1`, and offline sdist/wheel build. |
| `0.5.3` | **Correctness fixes** | Closed five [0.5.2 review findings](known-issue-fixes.md) (last-step OPT contradictions, banners/diagnostics, directory selection, rollback). Verified on Python 3.12.16/3.14.10 (`844` tests) and offline sdist/wheel build. |
| `0.5.2` | **DOC-1** | Workflow-first README, focused roadmap/handoff, archived closed records under `docs/history/`. Verified on Python 3.12.16/3.14.10 (`835` tests) and offline sdist/wheel build. |

## Previous code baseline: 0.5.1

Version `0.5.1` added bounded molecular-orbital (`cube-mo`, TUI **6/4**) and
electrostatic-potential (`cube-esp`, TUI **6/5**) CUBE post-processing plus
headless `--render-png` integration with `cp2kkit-viewer` (`0.2.1`/`0.2.2`),
keeping `cube-diff` and `cube-planar` density-only. Verified on Python
3.12.16/3.14.10 (`835` tests), offline sdist/wheel build, and synthetic
headless viewer smoke checks. See [MO and ESP contract](cube-mo-esp-contract.md).

Earlier records: [archived 0.4.3–0.5.0 handoffs](history/handoffs-0.4-0.5.0.md)
and in-place closeouts ([0.4.1](closeout-0.4.1.md), [0.4.2](closeout-0.4.2.md),
[0.4.3](closeout-0.4.3.md), [0.4.4](closeout-0.4.4.md)).

## Execution boundaries and delivery report

This handoff does not authorize CP2K/Shermo execution, scheduler submissions,
overwriting scientific results, dependency installation, package publication,
or Git commits/tags/pushes. Use existing outputs read-only and disposable test
artifacts; keep unknown evidence as unknown.

Report changed paths, API/CLI/menu usage, contract and migration impacts,
checks actually run, and remaining gaps. Distinguish completed work from
follow-up proposals, and do not claim native/scientific certification from
producer tests.
