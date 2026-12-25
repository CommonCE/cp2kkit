# Development status and next steps

Current software: **0.5.4**; schema: **0.1.0**.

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
| Agent and MCP | Optional read-only local stdio MCP server (`cp2kkit-mcp`, AGENT-1): `cp2kkit_discover`, `cp2kkit_parse_output`, `cp2kkit_assess_quality` over Linux `dir_fd`/`O_NOFOLLOW` workspace and isolated worker | Linux local stdio only; no generation, execution, HTTP transport, or unverified third-party host integration; AGENT-2 and AGENT-3 remain unassigned |

## Recent 0.5.x milestones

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

## Active priorities

1. **Grow the native-format evidence base.** Seek small, distributable and
   anonymized real output/restart fixtures for single points, SCF failure and
   truncation, geometry success and max-step failures, and restart chains. Use
   them to build an evidence-based version/run-type matrix.
2. **Evaluate PERF-1 and AGENT-2/ARC-3 carefully.** Measure large-file behavior
   before introducing streaming I/O; keep AGENT-2 preview/protected-generation
   planning separate from AGENT-1's read-only boundary until explicitly scheduled.
3. **Expand parsing only with concrete evidence.** Inspect actual TIMER,
   force/stress and optimization formats before adding fields. Extend strict
   restart reading without ignoring relevant physical settings. Measure large-file
   behavior before changing the I/O model.
4. **Maintain delivery checks.** Keep core-only and optional-extra paths separate,
   preserve schema/metadata compatibility, and distinguish CI definitions and
   offline artifact checks from publication. The owner decides licensing.
5. **Extend the generator through bounded workflows.** Check data, model and
   task combinations against the target CP2K release; keep preparation, native
   execution, convergence and scientific fitness as separate acceptance gates.

## Planned Agent integration and optional MCP support

**AGENT-1 completed in 0.5.4** (see the [Agent MCP contract](agent-mcp-contract.md)).
**AGENT-2** and **AGENT-3** remain unassigned and unimplemented.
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
| AGENT-2: preview and protected generation | Add inspection, validation/preview and explicit publication; advance ARC-3 incrementally | Preview creates no files; preserve CLI/TUI defaults and semantics. Reject existing Agent targets by default; define any authorized replacement separately. Test collisions, source changes, repeated calls, interruption and rollback. |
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
| ROB-1 | Improve unsupported-hard-link diagnostics and filesystem-specific tests | Current temporary files are already beside each target; failure cleans up safely and CLI returns I/O code 2. Prefer a clear supported-filesystem error first. Do not automatically copy to final paths without separately evaluating partial visibility, ownership-aware rollback and no-overwrite semantics. |
| ARC-2 | Clarify field/navigation/editor module responsibilities | Keep public run_interactive compatibility while extracting useful shared pieces. Renaming alone is not a priority; ignored bytecode is not a tracked-source defect. Preserve all menu IDs/navigation. |
| ARC-3 | Separate generator validation/resolution, rendering and manifest assembly | Keep generate_input's public signature and one authoritative CLI/TUI implementation. A validated intermediate state should not require text/manifest construction. Preserve physics, effective settings, text hashes, determinism and exclusive writers; compare old/new outputs before migration. |
| PERF-1 | Stream large output/restart reads and discovery | Preserve full-byte SHA-256, strict UTF-8, evidence line numbers, segmentation and malformed/truncated-record handling. Discovery must scan the whole file for multiple project names, not inspect only the header. Retain read_text for full-text consumers. |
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
[current subset](input-generation.md) is not a full port. The initial
reference was user-provided Multiwfn 2026.10.1 `cp2kmate.f90`. The goal is
useful capability coverage, not line-by-line copying, blind preservation of
upstream defaults or emission of unchecked target-version keywords.

### Staged extensions

1. **Defaults and behavior:** Verify differences, solvers, WAVELET box shapes,
   low-dimensional vacuum, centering, cell repetition, external structures and
   configuration before broadening defaults or accepted combinations.
2. **KIND, spin and constraints:** Build on explicit Ueff/L, collinear atom or
   element seeds and fixed-atom support. Review independent KIND/basis/potential
   controls, richer +U projectors/occupations, CDFT, additional constraints and
   anisotropic pressure separately. Explicit seeds do not validate magnetic states.
3. **Methods and bases:** Audit broader meta-GGA tasks, native UZH-PBE checks,
   UZH-PBE0, wider HFX/ADMM/RI-HFX combinations, additional auxiliary and
   all-electron families, q policies, correlated methods, semiempirical/force
   fields and SCF options. Do not infer support from an existing functional ID.
4. **Tasks:** Retain bounded molecular and surface partial-Hessian preparation
   and separate result observation. Broader vibration support (Raman/phonons),
   MD, dimer TS, BAND/NEB, NMR, polarizability, BSSE, real-time electrons, PIMD,
   XAS and appropriate TDDFT are candidates, not commitments. BAND/NEB here
   means input generation, not post-processing or submission.
5. **Environment and outputs:** Evaluate SCCS, fields, surface dipole correction,
   more trajectory/restart and CUBE/Molden outputs, charges, orbitals/matrices,
   and cutoff/k-point convergence templates by workflow.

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
