# Development status and next steps

Current software: **0.6.0**; schema: **0.1.0**.

The [README](../README.md) is the workflow guide; the [contracts](contracts.md)
are the reference for public interfaces. This roadmap distinguishes shipped
capabilities from follow-up work. The [history index](history/README.md) links to
closed records, including [0.2.x–0.4.x milestones](history/roadmap-0.2-0.4.md) and
[the original MVP planning baseline](history/roadmap-0.2-0.4.md#original-mvp-planning-baseline).
Historical checks are not current totals or general CP2K certification.

## Current status

| Area | Implemented | Remaining limits and validation |
|---|---|---|
| Discovery, output and quality | Deterministic selection; segmented observations; conservative electronic and geometry quality; JSON/CSV with units and evidence | Broader CP2K version/run-type and failure-format matrix; no inference of process success |
| Plots and trajectory matching | Energy, SCF iteration counts and optimization criteria; explicit output-step/XYZ frame association | No automatic final-frame selection; more native optimization/restart examples needed |
| Structures | Strict XYZ/extXYZ, restart, Cartesian GJF/COM, CIF and VASP5 POSCAR/CONTCAR reading; extXYZ/XYZ export and JSON sidecars | Not arbitrary syntax or model reconstruction; unknown PBC is not `NONE` |
| Input generation | Bounded GPW/GAPW and GFN-xTB tasks; non-hybrid and hybrid DFT; basis registry, DFT+U, magnetism, fixed atoms, CDD, vibrations and CUBE requests | Not full Multiwfn coverage; limits depend on version, data, task and combination. Syntax/data checks are not native or scientific validation |
| CUBE analysis | Streaming checks; aligned density difference and planar profiles; MO statistics and ESP conversion/surface statistics | No resampling or registration; no charge partitioning, work functions or general all-electron nuclear ESP certification |
| Vibrations and thermochemistry | CP2K 2026.2 molecular and periodic partial-Hessian observation; explicit external Shermo 2.6.2 or read-only import | Not full periodic phonons or an internal thermal model; separate reference-state and convergence validation |
| Companion viewer | Optional explicit X11 and bounded headless PNG workflows | Supported flags depend on the companion version; no general interactive rendering validation |
| Packaging and CI | Core-only and extras CI definitions, offline sdist/wheel audit and clean-venv smoke workflow | Not publication or a project licensing decision; see historical checks for actual coverage |
| Agent and MCP | Optional local stdio MCP server (`cp2kkit-mcp`, AGENT-1/AGENT-2, tool contract `1.1.0`): 7 read-only tools by default (`discover`, `parse_output`, `assess_quality`, `inspect_structure`, `parse_vibration`, `check_cube`, `preview_input`) plus opt-in `--allow-publish` exclusive `publish_input` and optional `--cp2k-data-dir` over Linux `dir_fd`/`O_NOFOLLOW` and isolated worker | Linux local stdio only; no execution, deletion, overwrite, HTTP transport, or unverified third-party host integration; AGENT-3 remains unassigned |

## Recent 0.5.x–0.6.x milestones

- **0.6.0 — Track 2: ARC-3 generator decoupling and AGENT-2 MCP expansion:**
  Decouple input generation (`inputgen.py`, `xtb.py`, `density_workflow.py`)
  into read-only validated plans (`prepare_input`), deterministic rendering
  (`render_input`), schema `0.1.0` manifest assembly (`build_manifest`), and
  protected publication (`plan_output_files`, `protected_source_paths`,
  `publish_input`), keeping `generate_input` / `write_input` signatures and
  outputs byte-identical and switching `input_editor.py` draft validation to
  `prepare_input`. Deliver **AGENT-2** (`tool-contract 1.1.0`, backward-compatible
  with `1.0.0`): extend read-only MCP coverage (`cp2kkit_inspect_structure`,
  `cp2kkit_parse_vibration`, `cp2kkit_check_cube` with 64 MiB / 2,000,000-voxel
  streaming caps), add zero-write `cp2kkit_preview_input`, add opt-in
  (`--allow-publish`) strictly exclusive `cp2kkit_publish_input` with pre-publish
  source/data re-verification and inode-ownership-aware rollback, and support
  optional operator-pinned read-only `--cp2k-data-dir` without leaking host
  paths. Core remains pure Python stdlib; exchange schema stays `0.1.0`.
- **0.5.5 — Track 1 hardening, PERF-1, and ROB-1:** Harden CP2K `(6E13.5E3)`
  fixed-width scalar CUBE parsing (trailing spaces, processor-optional leading
  zero, strict validation, and end-to-end regressions across `cube-check`,
  `cube-diff`, `cube-planar`, `cube-mo`, and `cube-esp`), complete **PERF-1**
  streaming UTF-8 discovery and output parsing (`io.TextLineStream`,
  `discovery.py`, `parser.py`, `trajectory.py`, `thermochemistry.py`) with
  AGENT-1 shared-logic parity, complete **ROB-1** explicit unsupported-hard-link
  diagnostics and rollback tests without copy/overwrite fallback, and document
  a read-only third-party MCP host smoke checklist plus an incremental
  anonymized real-fixture intake matrix. Core remains pure Python stdlib;
  schema `0.1.0` and MCP tool contract `1.0.0` are unchanged.
- **0.5.4 — AGENT-1:** Add the optional read-only local stdio MCP adapter
  (`cp2kkit-mcp`, extra `cp2kkit[mcp]`) exposing `cp2kkit_discover`,
  `cp2kkit_parse_output`, and `cp2kkit_assess_quality` over shared discovery,
  parsing, and quality logic with Linux `dir_fd`/`O_NOFOLLOW` workspace
  boundaries, redacted projections, fixed resource budgets, framed stdio, and a
  reapable isolated worker. Core remains pure Python stdlib; schema stays
  `0.1.0`. See the [Agent MCP contract](agent-mcp-contract.md).
- **0.5.3 — Correctness fixes:** Close the five [0.5.2 review findings](known-issue-fixes.md)
  in optimization quality, output records, directory selection and single-file
  rollback. Whole-file performance remains **PERF-1**.
- **0.5.2 — DOC-1:** Reorganize the README by workflow, focus the roadmap and
  handoff on current work, and archive closed records without relocating the
  in-place closeout, contract, validation or third-party files. Software version
  changes; runtime behavior and exchange schema do not.
- **0.5.1 — MO/ESP:** Extend CUBE recognition and add `cube-mo` / `cube-esp`
  (TUI **6/4** and **6/5**) with bounded streaming analysis, optional derived
  exports and headless/interactive viewer integration. Density-only rules
  remain for `cube-diff` and `cube-planar`. See the
  [MO and ESP contract](cube-mo-esp-contract.md) and
  [0.5.1 closeout](development-handoff.md#previous-code-baseline-051).
- **0.5.0 — PKG-1:** Add core-only Python 3.10–3.14 CI, `[plot,ui]` checks on
  3.10 and 3.12, packaging and Ruff checks, and an offline audit of the sdist
  and wheel built from it. See the
  [historical handoff](history/handoffs-0.4-0.5.0.md#historical-handoff-050)
  for the actual checks run and their limits.

See the [changelog](../CHANGELOG.md) for release-by-release changes.

## Planned 0.5.x release sequence

**PKG-1 completed in 0.5.0**, **MO/ESP CUBE post-processing completed in
0.5.1**, **DOC-1 completed in 0.5.2**, correctness fixes landed in **0.5.3**,
and **AGENT-1 completed in 0.5.4**.
The cycle keeps the standard-library core, schema **0.1.0**, CLI exit codes
(`0/2/3/4/5/6/7`), main-menu numbering (`1–7`) and non-destructive evidence
rules. No delivery dates, publication or native CP2K certification are implied.

| Order | Stage | Scope and acceptance boundary |
|---|---|---|
| 1 | **PKG-1** (completed in 0.5.0) | Lightweight CI, manifest/metadata audit, offline build and clean-venv smoke. Keep optional extras isolated; licensing and publication are owner decisions. |
| 2 | **DOC-1** (completed in 0.5.2) | Put workflows and Quick start first, archive closed milestones and checks, and preserve local links, provenance, version history and scientific limits. |
| 3 | **AGENT-1** (completed in 0.5.4) | Define read-only tool/error contracts and add an optional thin local stdio MCP adapter (`cp2kkit-mcp`). Reuse discovery, parsing and quality logic; test protocol, evidence and isolation before claiming integration. |

Deferred outside this initial sequence: `AGENT-2`, `AGENT-3`, `ARC-3`, `PERF-1`,
`ROB-1`, `TEST-1`, coordinated `cp2kkit-viewer` release packaging and broader
native CP2K validation, unless explicitly scheduled in a later round. See the
[Agent track](#planned-agent-integration-and-optional-mcp-support) and
[review backlog](#review-follow-up-backlog).

## Active priorities and post-0.5.4 planning

All three planned `0.5.x` foundation stages (**PKG-1**, **DOC-1**, and
**AGENT-1**) are complete. The long-term product direction is a **self-contained
CP2K workflow toolkit**: everyday CP2K pre-processing, output diagnosis,
electronic-structure analysis, real-space CUBE analysis, thermochemistry,
reaction paths, visualization (via companion `cp2kkit-viewer`), and Agent/MCP
tooling should run end-to-end inside `cp2kkit` without requiring external
Multiwfn, Shermo, VMD, or ad-hoc script chains.

Architectural rule for self-contained growth: keep the core package pure Python
stdlib with schema `0.1.0`; isolate compute-intensive 3D grid, fitting, or
trajectory kernels (such as periodic Bader partitioning, periodic REPEAT
fitting, or large-trajectory RDF/MSD) behind optional acceleration extras
(for example a future optional numerical backend or companion native binary)
without adding mandatory core dependencies. No delivery dates, license changes,
PyPI publication, or native CP2K certification are implied.

### Track 1: Hardening, streaming, and native evidence (`0.5.5`)

1. **Harden CUBE grid parsing for CP2K `2026.2` fixed-width formatting (completed in `0.5.5`).**
   Audited `cube.py` against CP2K `2026.2` (`pw/realspace_grid_cube.F`
   `(6E13.5E3)`), hardened trailing-space and processor-optional leading-zero
   handling within exact 13-character fields without relaxing strict numeric,
   finite, or count validation, and added end-to-end regressions across
   `cube-check`, `cube-diff`, `cube-planar`, `cube-mo`, and `cube-esp`.
2. **Grow the native-format evidence base (intake matrix ready; fixtures incremental).**
   Added the anonymized real-fixture intake matrix and provenance rules in
   [fixture provenance](../tests/fixtures/README.md). Collecting small,
   distributable anonymized outputs for single points, SCF failure/truncation,
   geometry success/max-step failures, and restart chains remains incremental.
3. **Evaluate and implement `PERF-1` streaming discovery and parsing (completed in `0.5.5`).**
   Benchmarked wall time and peak memory before and after implementing bounded
   streaming I/O (`io.TextLineStream`, `discovery.py`, `parser.py`,
   `trajectory.py`, `thermochemistry.py`) while preserving full-byte SHA-256,
   strict UTF-8, evidence line numbers, segmentation, malformed/truncated
   diagnostics, full-file multi-project scans, `read_text`, and AGENT-1 parity.
4. **Close small operational gaps (`ROB-1` completed in `0.5.5`; host checks incremental).**
   Added explicit unsupported-hard-link diagnostics (`io.unsupported_hard_link_error`)
   and rollback tests for `staged_files` and `inputgen.write_input` without
   automatic copy/overwrite fallback, and added a read-only third-party MCP
   host smoke checklist in [Agent MCP contract](agent-mcp-contract.md). Recording
   actual third-party MCP host smoke runs remains incremental.

### Track 2: Generator decoupling and Agent preview/generation (`0.6.0`, completed)

1. **Advance `ARC-3` incrementally (completed in `0.6.0`).** Separated
   `inputgen.py`, `xtb.py`, and `density_workflow.py` validation and data
   resolution (`prepare_input` returning frozen `DFTInputPlan`, `XTBInputPlan`,
   or `DensityDifferencePlan`) from deterministic rendering (`render_input`),
   manifest assembly (`build_manifest`), and protected publication
   (`plan_output_files`, `protected_source_paths`, `publish_input`), while
   keeping `generate_input` / `write_input` signatures and outputs byte-identical
   and moving `input_editor.py` draft checks onto `prepare_input`.
2. **Deliver `AGENT-2` (completed in `0.6.0`).** Extended read-only MCP
   coverage (`cp2kkit_inspect_structure`, `cp2kkit_parse_vibration`, bounded
   streaming `cp2kkit_check_cube` at 64 MiB / 2,000,000 voxels) and added
   strictly separated zero-write `cp2kkit_preview_input` and opt-in
   (`--allow-publish`) exclusive `cp2kkit_publish_input` (rechecking source and
   pinned `--cp2k-data-dir` identity before linking, refusing existing targets,
   and performing inode-ownership-aware rollback without promising crash-atomic
   multi-file writes). Upgraded MCP tool contract to `1.1.0` while keeping all
   three AGENT-1 tools backward-compatible and excluding arbitrary shell,
   CP2K/Shermo/viewer execution, scheduler actions, and deletion.

### Track 3: Self-contained CP2K workflow waves (`0.6.1+` / `0.7.x`)

Earlier `0.2.x–0.4.x` implementations retain their historical **Multiwfn
`2026.10.1`** records in [provenance](../third_party/multiwfn/PROVENANCE.md).
Input-generation planning now references user-supplied **Multiwfn `2026.12.24`**
(`cp2kmate.f90`, SHA-256
`5eb21d5d5519cc8c6fbd647825cda3cd211b8c5de3159108b84b6a779d5ea047`) alongside
CP2K `v2026.2` source verification, while pairing each wave with native
`cp2kkit` post-processing, plotting, and optional MCP exposure so CP2K
workflows remain self-contained. Unlike Multiwfn's interactive presets,
`cp2kkit` must never silently override solver, mixing, smearing, periodicity,
solvation, or `ADDED_MOS` settings to make an option succeed.

| Stage | Self-contained workflow scope (input + post-processing + visualization) | Target menu IDs and boundary |
|---|---|---|
| `0.6.1` candidate: SCF robustness, populations & built-in thermochemistry | Density mixing (`DIRECT_P_MIXING`, `BROYDEN_MIXING`, `PULAY_MIXING`, `NEW_PULAY_MIXING`, `KERKER_MIXING`); smearing methods (Fermi-Dirac, Gaussian, Methfessel-Paxton, Marzari-Vanderbilt with explicit temperature/`SIGMA`); outer SCF toggle, `EPS_DEFAULT`, and wavefunction/MOTION restart controls; atomic population inputs (Mulliken, Löwdin, Hirshfeld, Voronoi, REPEAT, preserving explicit caveats on CP2K Hirshfeld-I and molecular RESP) plus `.out` charge-table parsing; `&MO_MOLDEN`/`&MO_KP` compatibility export and additional CUBE channels (`ELF`, `V_XC`, `EFIELD`); **built-in pure-Python RRHO and quasi-harmonic (Grimme/Truhlar) thermochemistry** plus IR broadening/plotting so molecular and surface-adsorbate thermochemistry no longer requires the external Shermo binary (retaining `shermo-read` compatibility) | `304`, `323`, `330–331`, `340`, `520–524`, `530`, `606`, `611`, `630`, plus main `7` thermochemistry/IR. Keep external Shermo optional rather than required |
| `0.6.2` candidate: Electronic structure & surface/electrochemistry | CP2K `2026.2` `&PRINT/&DOS` (`&CURVE`/`&PDOS`) and k-point band paths (`&KPOINT_SET`), paired with built-in `.pdos`/DOS curve broadening/plotting, `.bs` band-structure parsing (VBM/CBM, direct/indirect gap, plotting), and k-point eigenvalue DOS/gap extraction; explicit Poisson solver (`PERIODIC`/`ANALYTIC`/`MT`/`WAVELET`) and centering controls; surface dipole correction and **built-in work-function workflow** (`v_hartree` planar average + Fermi level + dipole correction); SCCS implicit solvation (`ANDREUSSI` and 3D-periodic `SAA_ANDREUSSI`); bounded explicit-constraint GC-SCF (`&SCF/&GCE` + `&PLANAR_COUNTER_CHARGE`) | `213–214`, `612`, `620–622`, `901–903`, `920–921`. Verify CP2K `2026.2` section/periodicity gates explicitly; reject missing prerequisites rather than auto-mutating physical settings |
| `0.6.3` candidate: Self-contained 3D CUBE analysis (Bader, REPEAT & slices) | **3D periodic Bader charge partitioning** directly from CP2K `E_DENSITY_CUBE` (with explicit pseudopotential valence-electron `q` verification and fragment charge aggregation); **periodic REPEAT electrostatic-potential charge fitting** directly from CP2K `v_hartree` CUBE (explicit sign/unit handling); **2D planar slices and 1D line profiles** across density, CDD, ESP, ELF, and spin-density CUBEs; expanded `cp2kkit-viewer` headless/interactive rendering to replace external VMD scripts | Core contracts + optional numerical acceleration layer (`[science]` or companion native binary). Retain `.molden`/`.mokp` export for interoperability; defer general real-space wavefunction-evaluation topology (AIM/RDG/IGMH from `.molden`) to a later optional milestone |
| `0.6.4` candidate: Reaction paths & transition states (CI-NEB / BAND & Dimer) | Strict endpoint atom/cell/PBC verification; linear/IDPP initial-path generation; BAND/CI-NEB and Dimer transition-state inputs; built-in BAND output analysis (energy profiles, force/step convergence, candidate TS extraction, PBC wrapping, and R-TS-P trajectory/plot export) | `801–807`, plus read-only path analysis. Never execute CP2K or submit jobs |
| `0.7.x` candidates: Excited states, MD, convergence protocols & specialized methods | **TDDFT closed loop** (singlet/triplet, `NSTATES`, sTDA, excited-state forces/opt, SOC-TDDFT + excitation/oscillator parsing and UV-Vis broadening); **MD closed loop** (NVE/NVT/NPT, thermostats/barostats, cadence + T/E/P/cell evolution, RDF, MSD, and frame extraction); **protected multi-file convergence protocols** (`CUTOFF`/`REL_CUTOFF`/k-point sweeps + summary plots); specialized tasks on demand (BSSE `660`, Raman/NMR/polarizability/XAS_TDP/CDFT, broader ADMM/RI-HFX including k-point `KP_RI_MEMORY_ESTIMATE`, DFT-D4, correlated/semiempirical/`FIST`); `AGENT-3` capability registries and owner licensing/publication decisions | `130`, `150`, `511`, `642`, `650–654`, `660`, `700–721`, `1010–1012`, plus optional future wavefunction-evaluation engine if demand justifies it |

### Track 4: Ongoing delivery discipline

- **Expand parsing only with concrete evidence.** Inspect actual TIMER,
  force/stress, population, DOS/band, BAND/NEB, TDDFT, MD, and optimization
  formats before adding fields. Extend strict restart reading without ignoring
  relevant physical settings.
- **Maintain delivery checks.** Keep core-only and optional-extra paths separate,
  preserve schema `0.1.0` and metadata compatibility, and distinguish CI
  definitions and offline artifact checks from publication. The owner decides
  licensing.

## Planned Agent integration and optional MCP support

**AGENT-1 completed in 0.5.4** and **AGENT-2 completed in 0.6.0** (see the
[Agent MCP contract](agent-mcp-contract.md)).
**AGENT-3** remains unassigned and unimplemented.
Producer tests and official Python SDK smoke tests do not establish unverified
third-party host integration or downstream consumer compatibility.

### Scope and architecture

Support external workflow tools through shared deterministic domain logic.
Intent interpretation, private object mappings, persistence and workflow decisions
stay with consumers; see the
[producer/consumer boundary](architecture.md#producer-and-consumer-responsibilities).

- Reuse domain models, registries, validators, parsers and protected writers.
  CLI, TUI and an Agent adapter must not implement separate scientific rules.
- Define semantic request/result names, units, indexing, side effects and
  compatibility. TUI numbers are not a tool protocol. Keep tool-contract,
  software and scientific-data schema versions separate, and preserve exit codes.
- Keep MCP optional, through an optional dependency or separate adapter package.
  No plugin framework, private data, database or workflow engine is needed.
- Confirm the target consumer's protocol, file access model and execution ownership
  before implementing host-specific setup outside the core.

### Staged delivery and acceptance

| Stage | Planned scope | Acceptance boundary |
|---|---|---|
| AGENT-1: contracts and read-only MVP (completed in 0.5.4) | Define stable tool/error contracts (`1.0.0`); expose discovery, parsing and quality assessment through optional local stdio (`cp2kkit-mcp`) | Verified tool discovery, request/result schemas, ambiguity, malformed/truncated outputs, Linux workspace boundary, non-TTY operation, protocol-only stdout, and official Python SDK client smoke. Third-party host integration remains unverified until separately tested. |
| AGENT-2: preview and protected generation (completed in 0.6.0) | Extend read-only inspection (`inspect_structure`, `parse_vibration`, bounded `check_cube`), add zero-write `preview_input` and opt-in (`--allow-publish`) exclusive `publish_input` with optional `--cp2k-data-dir` (`1.1.0`), advancing ARC-3 | Verified zero-write preview, core parity, default read-only gating (`write_disabled`), exclusive target refusal (`output_exists`), source/data identity rechecks (`source_changed`), inode-ownership-aware rollback, unsupported-hard-link diagnostics, and host-path redaction. Third-party host integration remains unverified until separately tested. |
| AGENT-3: capabilities and deployment adapters | Derive capabilities from shared registries; consider remote transport only when needed | Report target/task/build/data limits and validation levels. Check workspace isolation, bounds, authentication/authorization and audit requirements per deployment. No private IDs or persistence in the core contract. |

AGENT-1 does not require a full ARC-3 refactor. Structure export and CUBE checks
or differences are later read-only candidates, not automatically exposed commands.
Evaluate Streamable HTTP only after checking the target specification/SDK,
client compatibility and service-security requirements.

### Tool contracts, safety and evidence

- Return structured domain errors with stable identifiers, affected fields and
  candidates or missing information. Do not guess from file timestamps or change
  scientific settings to make a request pass.
- Keep preview separate from publication. Recheck source identity and target
  protection at write time; use ownership-aware rollback without promising
  crash-atomic multi-file writes or blind retry safety.
- Enforce workspace/path/symlink boundaries and resource limits at the tool layer.
  Define timeouts, cancellation and partial-output behavior; use bounded summaries
  and artifact references for large logs and CUBEs.
- Preserve hashes, units and source locations. Define path/raw-text redaction
  before external transfer; a remote path alone grants no artifact access.
- Distinguish tool completion, input generation, syntax acceptance, execution,
  termination, convergence and scientific validity. Source checks and user
  build assertions are not runtime evidence.
- Exclude arbitrary shell execution, CP2K/Shermo execution, scheduler actions,
  deletion and autonomous repair/reruns from the initial tools. Future execution
  integration requires separate authorization, stable job identity and recovery.
- Review [third-party terms](../THIRD_PARTY_NOTICES.md) before internal use,
  deployment or distribution as applicable. Wrapping a tool or rewriting code
  does not establish additional permission.

### Verification and dependencies

Use synthetic fixtures/mocks for deterministic contract and adapter tests.
Check optional-MCP isolation, shared core parity, errors and non-TTY behavior;
keep diagnostics off protocol stdout. Do not launch CP2K or submit jobs in
these tests. Client smoke, native CP2K and scientific checks are independent.
This plan changes no runtime API, schema, dependencies or authorization.

## Review follow-up backlog

Recommendations remain deferred unless marked complete; no fixed dates are implied.
BUG-1, ARC-4, CLI-1 and ARC-1 were completed in 0.2.5 with regression coverage.
Keep rounds small and independently testable; no mass renaming/refactoring.

The [known issue fix record](known-issue-fixes.md) preserves the 0.5.2 review
findings, reproduction cases and the 0.5.3 behavior.

| Review ID | Work | Constraints and acceptance boundary |
|---|---|---|
| ROB-1 | Improve unsupported-hard-link diagnostics and filesystem-specific tests (completed in 0.5.5) | Current temporary files are beside each target; unsupported-hard-link errnos (`EOPNOTSUPP`/`ENOTSUP`/`ENOSYS`/`EPERM`/`EXDEV`/`EMLINK`) raise a clear `KitError` (CLI exit 2) with ownership-aware rollback and temp cleanup, without falling back to copy/overwrite. |
| ARC-2 | Clarify field/navigation/editor module responsibilities | Keep public run_interactive compatibility while extracting useful shared pieces. Renaming alone is not a priority; ignored bytecode is not a tracked-source defect. Preserve all menu IDs/navigation. |
| ARC-3 | Separate generator validation/resolution, rendering and manifest assembly (completed in 0.6.0) | `prepare_input` produces frozen `DFTInputPlan` / `XTBInputPlan` / `DensityDifferencePlan` without rendering text or building manifests; `render_input`, `build_manifest`, `plan_output_files`, `protected_source_paths`, and `publish_input` compose cleanly while preserving `generate_input` / `write_input` signatures, physics, text hashes, determinism, and byte-identical outputs. |
| PERF-1 | Stream large output/restart reads and discovery (completed in 0.5.5) | Bounded streaming in `io.py`, `discovery.py`, `parser.py`, `trajectory.py`, and `thermochemistry.py` preserves full-byte SHA-256, strict UTF-8, evidence line numbers, segmentation, malformed/truncated diagnostics, full-file multi-project scans, `read_text`, and AGENT-1 parity. |
| MNT-1 | Consider smaller CubeReader header/interpretation units when needed | Preserve bounded streaming, explicit unit/meaning assertions and source identity checks. Exhaustive semantics tests should precede extraction; no inference from magnitudes/charges. |
| MNT-2 | Share only truly common numeric conversion primitives | structure_formats already reuses structure.floats. Preserve context-specific errors, integer rules, Fortran exponents, finite checks and CIF uncertainty handling; avoid a permissive universal parser. |
| MNT-3 | Revisit structured settings/models only when semantic consumers require them | Intentionally defer dataclass/settings redesign. Keep original strings/evidence and null distinct from zero; do not normalize or merge physical settings implicitly. |
| PKG-1 | Lightweight CI, optional lint/type configuration and packaging verification (completed in 0.5.0) | Keep unittest/compileall, standard-library core and optional Rich/plotting isolation. Add only verified links/authorship; the owner decides licensing and unresolved upstream terms remain explicit. No package release is implied. |
| TEST-1 | Expand bounded/property-style edge-case matrices incrementally | Use unittest loops/deterministic cases without new mandatory dependencies. Extend filesystem errors, parser segmentation and generator combinations; build on existing collision/race/inode-aware rollback tests rather than claiming these are absent. |
| DOC-1 | Streamline documentation and archive closed records (completed in 0.5.2) | Keep workflow entry points, local links, provenance, validation limits and historical evidence. No runtime or schema change. |

Hard-link portability is a compatibility enhancement for staged publication.
Refactoring physical settings, provenance or write paths
requires specific regression evidence. No configuration engine, mandatory UI
runtime, relaxed quality rule or parallel generator is planned.

## UZH protocol follow-up: modc.py reference

Paired UZH-PBE selections are implemented in the bounded registry scope; see
[basis selection](basis-selection.md). UZH-PBE0 hybrid templates remain outside
that scope. The archive retains the
[full `modc.py` and CP2K v2026.2 SHA-256 provenance record](history/roadmap-0.2-0.4.md#uzh-protocol-follow-up-modcpy-reference),
including what was inspected and the limitations on use and validation.

## Input generation: incomplete by design

**Long-term goal: cover Multiwfn's CP2K input-generation functionality.** The
[current subset](input-generation.md) is not a full port. Initial `0.2.x–0.4.x`
implementations referenced user-provided Multiwfn `2026.10.1` `cp2kmate.f90`
(preserved in [provenance](../third_party/multiwfn/PROVENANCE.md)); current
post-`0.5.4` feature planning references user-provided **Multiwfn `2026.12.24`**
`cp2kmate.f90` (SHA-256
`5eb21d5d5519cc8c6fbd647825cda3cd211b8c5de3159108b84b6a779d5ea047`). The goal is
useful capability coverage, not line-by-line copying, blind preservation of
upstream defaults or emission of unchecked target-version keywords.

### Staged extensions

1. **Defaults, SCF, and boundary behavior:** Verify density mixing
   (`NEW_PULAY_MIXING`, `KERKER_MIXING`), smearing variants (Gaussian,
   Methfessel-Paxton, Marzari-Vanderbilt cold smearing), outer SCF, restart
   controls, explicit Poisson solvers (`PERIODIC`/`ANALYTIC`/`MT`/`WAVELET`),
   low-dimensional vacuum, centering, cell repetition, external structure links
   and k-point symmetry options before broadening defaults or accepted
   combinations.
2. **KIND, spin and constraints:** Build on explicit Ueff/L, collinear atom or
   element seeds and fixed-atom support. Review independent KIND/basis/potential
   controls, broader +U d/f element ranges and projectors/occupations, CDFT,
   additional constraints and anisotropic pressure separately. Explicit seeds do
   not validate magnetic states.
3. **Methods and bases:** Audit broader meta-GGA tasks, native UZH-PBE checks,
   UZH-PBE0, wider HFX/ADMM/RI-HFX (including periodic HSE06 cutoff and k-point
   RI-HFX print/memory diagnostics), DFT-D4, additional auxiliary and
   all-electron families, q policies, correlated methods, semiempirical/force
   fields and linear-scaling SCF options. Do not infer support from an existing
   functional ID.
4. **Tasks:** Retain bounded molecular and surface partial-Hessian preparation
   and separate result observation. BAND/CI-NEB, Dimer TS, TDDFT (singlet/triplet,
   sTDA, excited-state forces, SOC-TDDFT), MD, BSSE, broader vibration support
   (Raman/phonons), NMR, polarizability, real-time electrons, PIMD and XAS_TDP
   are staged candidates, not commitments. BAND/NEB here means bounded input
   generation and read-only path analysis, not submission.
5. **Environment and outputs:** Evaluate SCCS (`ANDREUSSI` and 3D-periodic
   `SAA_ANDREUSSI`), explicit-constraint GC-SCF (`&GCE` +
   `&PLANAR_COUNTER_CHARGE`), external fields, surface dipole correction,
   `&PRINT/&DOS` (`&CURVE`/`&PDOS`), k-point band paths, atomic populations
   (with explicit caveats for CP2K Hirshfeld-I and molecular RESP), wavefunction
   exports (`&MO_MOLDEN` / `&MO_KP`), additional CUBE channels (`ELF`/`V_XC`/
   `EFIELD`), trajectory/restart controls and protected multi-file
   cutoff/k-point convergence protocols by workflow. Pair CP2K-native CUBE and
   output formats with built-in `cp2kkit` post-processing (including periodic
   Bader partitioning, periodic REPEAT fitting, 2D slices, PDOS/band/work-function
   analysis, and native RRHO thermochemistry) while keeping `.molden`/`.mokp`
   export for interoperability and deferring general real-space wavefunction
   evaluation engines to a separate future milestone.

### Acceptance and provenance

- Track reference options as implemented, partial, missing or version-inapplicable.
  Verify keyword nesting, units, method/data pairing, spin, periodicity, solver
  and build requirements for the actual target combination.
- Record source version/file/subroutine/hash, usage, differences, citations and
  authorization in [provenance](../third_party/multiwfn/PROVENANCE.md). Preserve
  [notices](../THIRD_PARTY_NOTICES.md) and [Multiwfn terms](../third_party/multiwfn/TERMS.md).
- Add synthetic cases and representative input comparisons. Actual execution
  requires separate authorization and fresh run paths. Keyword checks, clean
  execution, convergence and scientific fitness are different evidence levels.
- Keep settings, units, source identity and protected publication explicit.
  Diagnose incompatible requests without silently repairing physics or
  running/submitting jobs. Full coverage would not itself grant extra permission
  or certify the resulting calculations.
