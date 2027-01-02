# Development handoff: 0.6.2 and follow-up priorities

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

## Current handoff: 0.6.2

Software `0.6.2` delivers CP2K `2026.2` electronic-structure input generation
and built-in post-processing (`electronic_structure.py`, `dos_results.py`,
`band_results.py`; CLI `dos` and `band-structure`, TUI **5 / 6** and **5 / 7**),
surface/work-function and electrochemistry workflows (`surface_settings.py`,
`workfunction.py`, `electrochem_settings.py`; explicit centering `213`,
Bengtsson surface dipole correction `920`, work-function prep `612`, built-in
streaming `work-function`, TUI **6 / 6**, SCCS `901`–`903`, and bounded
explicit-constraint GC-SCF `921`), MCP tool contract `1.3.0` (12 read-only
tools by default + 1 opt-in `--allow-publish` tool), and eight anonymized real
CP2K `2026.2` (`git:c92cc08`) fixtures covering `.dos`, `.pdos`, `.bs`,
`v_hartree` CUBE with dipole step, SCCS, and GC-SCF.

Invariants preserved: pure Python `>=3.10` stdlib core (`dependencies: []`),
exchange schema `0.1.0`, CLI exit codes (`0/2/3/4/5/6/7`), TUI main-menu
numbering (`1–7`), `.github/workflows/ci.yml` `contents: read`, and
byte-identical `0.6.1` default generated inputs.

### Recorded 0.6.2 checks (Linux)

- **Python 3.12.16 (Matplotlib + Rich, without `mcp`):** **949** unit tests run
  (**944** passed, **5** optional `mcp` SDK skips, exit `0`), `compileall`
  (temporary `PYTHONPYCACHEPREFIX`), `cp2kkit --version` (`cp2kkit 0.6.2`),
  `cp2kkit-mcp --version` (`cp2kkit-mcp 0.6.2 (tool-contract 1.3.0)`),
  `scripts/check_packaging.py --metadata-only --json`, `tests.test_project_text`,
  `tests.test_version`, `tests.test_packaging`, full **53**-file tracked Markdown
  link/anchor audit (**0** broken files/anchors), and `git diff --check` passed.
- **Python 3.14.10 (core-only, without Matplotlib/Rich/`mcp`):** **949** unit
  tests run (**938** passed, **11** skipped: **6** optional Matplotlib + **5**
  optional `mcp`, exit `0`) and `compileall` passed.
- **Offline packaging (`scripts/check_packaging.py --run-sdist-tests --json`,
  Python 3.14.10):** passed (exit `0`). Built `cp2kkit-0.6.2.tar.gz` (**260**
  members) and `cp2kkit-0.6.2-py3-none-any.whl` (**77** members), passed
  extracted-sdist `unittest`, and passed all **11** isolated clean-venv smoke
  checks (`pip`).
- **Authorized disposable real-tool E2E checks (CP2K `2026.2`, `git:c92cc08`):**
  Executed four `cp2kkit`-generated inputs in disposable temporary directories:
  `si2_eb` (`&DOS`/`&PDOS`/`&CURVE` + `&BAND_STRUCTURE`, converged in 7 steps),
  `h2o_sccs` (`CENTER_COORDINATES T` + `SCCS ANDREUSSI` + `&DOS`/`&PDOS`/`&CURVE`,
  converged in 10 steps, 0 warnings), `slab_wf` asymmetric `Li2H2` slab (`slab-z`
  + `SURFACE_DIPOLE_CORRECTION T` + `work_function`, converged in 43 steps, 0
  warnings, Bengtsson step `+0.914 eV` vs. theoretical `4*pi*mu/A = 0.9156 eV`),
  and `slab_gce` symmetric `Al2` slab (`slab-z` + `SAA_ANDREUSSI` +
  `PLANAR_COUNTER_CHARGE` + `&SCF/&GCE` + `NEW_PULAY_MIXING` + `FERMI_DIRAC`,
  converged in 33 steps, `WF = 4.000006 eV`). Anonymized fixtures were added to
  `tests/fixtures/cp2k-2026.2-real/`.
- **Not locally verified in this round:** Python `3.10`/`3.11`/`3.13`
  interpreters, `cp2kkit[mcp]` live SDK transport tests (5 skipped without
  `mcp` installed), Ruff/mypy, third-party MCP hosts, and PyPI publication.

### Next planned stages

See [active priorities](roadmap.md#active-priorities-and-post-054-planning):

1. **`0.6.3` (next):** Reaction paths and transition states (CI-NEB / BAND &
   Dimer inputs, linear/IDPP initial paths, BAND output analysis).
2. **`0.6.4`:** Self-contained 3D CUBE analysis (periodic Bader, periodic
   REPEAT, 2D/1D slices, extra CUBE channels) under optional `cp2kkit[science]`.
3. **`0.7.x` (demand-driven):** TDDFT, MD, convergence protocols, specialized
   tasks, and `AGENT-3` capability registries.

## Previous 0.5.2–0.6.1 baselines

Detailed release notes live in [CHANGELOG.md](../CHANGELOG.md). Summary of
closed baselines:

| Version | Milestone | Highlights and recorded verification |
|---|---|---|
| `0.6.1` | **SCF, populations & built-in thermo** | Split `agent.py` into internal modules; added SCF mixing/smearing/outer-SCF/restart controls (`scf_settings.py`, `restart_settings.py`), Mulliken/Lowdin/Hirshfeld/LibVori Voronoi inputs + `.out`/`.voronoi` parsing (`population.py`, `population_results.py`, `populations`), built-in RRHO/Grimme/Truhlar thermochemistry (`thermo_builtin.py`) and IR broadening (`ir_spectrum.py`, `ir-spectrum`), MCP `1.2.0`, and real CP2K `2026.2` `CELL_OPT`/population/IR fixtures. Verified on Python 3.12.16/3.14.10 (`931` tests), offline sdist/wheel build (`243`/`71` members), Shermo 2.6.2 parity, and real CP2K `2026.2` E2E checks. |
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
