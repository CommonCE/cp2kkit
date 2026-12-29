# Development status and next steps

Current software: **0.6.1**; schema: **0.1.0**.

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
| Input generation | Bounded GPW/GAPW and GFN-xTB tasks; non-hybrid and hybrid DFT; basis registry, DFT+U, magnetism, fixed atoms, CDD, vibrations, CUBE requests, SCF mixing/smearing/outer-SCF/restart controls (`scf_settings.py`, `restart_settings.py`), and opt-in Mulliken/Lowdin/Hirshfeld/LibVori Voronoi population controls (`population.py`) | Not full Multiwfn coverage; limits depend on version, data, task and combination. Syntax/data checks are not native or scientific validation |
| CUBE analysis | Streaming checks; aligned density difference and planar profiles; MO statistics and ESP conversion/surface statistics | No resampling or registration; no periodic Bader/REPEAT partitioning, work functions or general all-electron nuclear ESP certification |
| Populations, vibrations and thermochemistry | CP2K 2026.2 Mulliken/Lowdin/Hirshfeld `.out` and LibVori `.voronoi` charge-table parsing (`populations`); molecular/periodic partial-Hessian vibration and IR intensity observation + Lorentzian/Gaussian broadening (`ir-spectrum`); pure-Python built-in RRHO/Grimme/Truhlar thermochemistry (default) plus backward-compatible external Shermo 2.6.2 / `shermo-read` | Not full periodic phonons; separate reference-state and convergence validation required |
| Companion viewer | Optional explicit X11 and bounded headless PNG workflows | Supported flags depend on the companion version; no general interactive rendering validation |
| Packaging and CI | Core-only and extras CI definitions, offline sdist/wheel audit and clean-venv smoke workflow | Not publication or a project licensing decision; see historical checks for actual coverage |
| Agent and MCP | Optional local stdio MCP server (`cp2kkit-mcp`, tool contract `1.2.0`): 9 read-only tools by default (`discover`, `parse_output`, `assess_quality`, `inspect_structure`, `parse_vibration`, `check_cube`, `parse_populations`, `compute_thermochemistry`, `preview_input`) plus opt-in `--allow-publish` exclusive `publish_input` and optional `--cp2k-data-dir` over Linux `dir_fd`/`O_NOFOLLOW` and isolated worker | Linux local stdio only; no execution, deletion, overwrite, HTTP transport, or unverified third-party host integration |

## Recent 0.5.x–0.6.x milestones

See [CHANGELOG.md](../CHANGELOG.md) for full release notes.

- **0.6.1:** Split `agent.py` into focused internal modules; added SCF mixing/
  smearing/outer-SCF/restart controls (`scf_settings.py`,
  `restart_settings.py`), atomic population inputs and `.out`/`.voronoi`
  parsing (`population.py`, `population_results.py`, `populations`), built-in
  pure-Python RRHO/Grimme/Truhlar thermochemistry (`thermo_builtin.py`, default
  backend) and IR broadening/plotting (`ir_spectrum.py`, `ir-spectrum`), MCP
  tool contract `1.2.0` (9 read-only tools + opt-in `publish_input`), and real
  CP2K `2026.2` `CELL_OPT`/population/IR fixtures.
- **0.6.0:** Completed **ARC-3** generator decoupling (`prepare_input` /
  `render_input` / `build_manifest` / `publish_input`), **AGENT-2** MCP
  expansion (`1.1.0`, preview + opt-in exclusive publish + `--cp2k-data-dir`),
  `--poisson-solver` (`214`) + centered cubic `WAVELET` checks, and strict
  `.restart` `MULTIPLE_UNIT_CELL 1 1 1` parsing.
- **0.5.5:** Hardened CP2K `(6E13.5E3)` CUBE parsing, completed **PERF-1**
  streaming discovery/parsing and **ROB-1** unsupported-hard-link diagnostics.
- **0.5.4:** Delivered **AGENT-1** read-only local stdio MCP adapter (`1.0.0`).
- **0.5.3:** Closed five [0.5.2 correctness findings](known-issue-fixes.md).
- **0.5.2:** Completed **DOC-1** documentation reorganization and archiving.
- **0.5.1:** Added `cube-mo` / `cube-esp` and headless viewer bridge (see
  [0.5.1 closeout](development-handoff.md#previous-code-baseline-051)).
- **0.5.0:** Completed **PKG-1** CI, packaging audit, and clean-venv smoke (see
  [historical handoff](history/handoffs-0.4-0.5.0.md#historical-handoff-050)).

## Planned 0.5.x release sequence

All three `0.5.x` foundation stages are complete while preserving the
stdlib-only core, schema **0.1.0**, exit codes (`0/2/3/4/5/6/7`), and main-menu
numbering (`1–7`).

| Order | Stage | Completed in | Summary |
|---:|---|---|---|
| 1 | **PKG-1** | `0.5.0` | Core/extras CI, metadata audit, offline sdist/wheel build, and clean-venv smoke |
| 2 | **DOC-1** | `0.5.2` | Workflow-first README, focused roadmap/handoff, and archived closed records |
| 3 | **AGENT-1** | `0.5.4` | Read-only local stdio MCP server (`cp2kkit-mcp`, `1.0.0`) over shared domain logic |

## Active priorities and post-0.5.4 planning

The product direction is a **self-contained CP2K workflow toolkit**: everyday
CP2K input preparation, output diagnosis, electronic-structure analysis,
real-space CUBE analysis, thermochemistry, reaction paths, visualization (via
`cp2kkit-viewer`), and Agent/MCP tooling should run inside `cp2kkit` without
requiring external Multiwfn, Shermo, VMD, or ad-hoc script chains.

Architectural rules:

- **Pure-stdlib core + optional `cp2kkit[science]`:** keep core pure Python
  `>=3.10` stdlib with schema `0.1.0`. Introduce optional `cp2kkit[science]`
  (`numpy`/`scipy`) for compute-intensive 3D grid/fitting/path kernels (periodic
  Bader, REPEAT, IDPP, RDF/MSD); consider an optional Rust backend only if a
  measured bottleneck remains too slow under vectorized NumPy.
- **Four-surface policy:** Core API/CLI is the 100% authority; TUI covers
  high-frequency workflows (~80%, stable main menu `1–7`); `cp2kkit-mcp` stays
  curated (passing new input options via `settings` and adding only high-value
  read-only aggregate tools); `cp2kkit-viewer` stays loosely coupled.
- **Module and fixture hygiene:** keep new input subdomains in dedicated modules
  rather than growing `inputgen.py`, and pair each new calculation type with an
  anonymized, provenance-tracked real CP2K `2026.2` fixture in
  `tests/fixtures/cp2k-2026.2-real/`.

No delivery dates, license changes, PyPI publication, or native CP2K
certification are implied.

### Completed foundation tracks (`0.5.5`–`0.6.0`)

- **Track 1 (`0.5.5`):** CP2K `(6E13.5E3)` CUBE hardening, **PERF-1** streaming
  discovery/parsing, **ROB-1** unsupported-hard-link diagnostics, real-fixture
  intake matrix ([fixture provenance](../tests/fixtures/README.md)), and MCP
  host smoke checklist.
- **Track 2 (`0.6.0`):** **ARC-3** generator decoupling (`prepare_input` /
  `render_input` / `build_manifest` / `publish_input`) and **AGENT-2** MCP
  expansion (`1.1.0`, preview + opt-in exclusive publish + `--cp2k-data-dir`).

### Track 3: Self-contained CP2K workflow waves (`0.6.1+` / `0.7.x`)

Earlier `0.2.x–0.4.x` implementations retain their historical **Multiwfn
`2026.10.1`** records in [provenance](../third_party/multiwfn/PROVENANCE.md).
Post-`0.5.4` planning references user-supplied **Multiwfn `2026.12.24`**
(`cp2kmate.f90`, SHA-256
`5eb21d5d5519cc8c6fbd647825cda3cd211b8c5de3159108b84b6a779d5ea047`) alongside
CP2K `v2026.2` source verification, never silently overriding physical settings.

| Stage | Self-contained workflow scope (input + post-processing + visualization) | Target menu IDs and boundary |
|---|---|---|
| `0.6.1` (**implemented**): SCF robustness, populations & built-in thermochemistry | Split `agent.py` into internal modules; closed `CELL_OPT`/population/IR anonymized real CP2K `2026.2` fixtures; density mixing (`DIRECT_P_MIXING`, `BROYDEN_MIXING`, `PULAY_MIXING`, `NEW_PULAY_MIXING`, `KERKER_MIXING`), smearing (`FERMI_DIRAC`, `GAUSSIAN`, `METHFESSEL_PAXTON`, `MARZARI_VANDERBILT`), `OUTER_SCF`, `EPS_DEFAULT`, and WFN/MOTION restart controls; Mulliken/Lowdin/Hirshfeld/LibVori Voronoi inputs + `.out`/`.voronoi` parsing; built-in pure-Python RRHO/Grimme/Truhlar thermochemistry (default) + IR broadening/plotting; MCP `1.2.0` | `304`, `323`, `330–331`, `340`, `520–524`, `630`, TUI `5/5`, `7/t`, `7/i`; `shermo-read` and `--shermo` retained |
| `0.6.2` (next): Electronic structure & surface/electrochemistry | CP2K `2026.2` `&PRINT/&DOS` (`&CURVE`/`&PDOS`) and k-point band paths (`&KPOINT_SET`), paired with built-in `.pdos`/DOS broadening/plotting, `.bs` band-structure parsing (VBM/CBM, direct/indirect gap, plotting), and k-point eigenvalue DOS/gap extraction; explicit centering (`213`), surface dipole correction, and **built-in work-function workflow** (`v_hartree` planar average + Fermi level + dipole correction); optional SCCS implicit solvation (`ANDREUSSI`, `SAA_ANDREUSSI`) and bounded explicit-constraint GC-SCF (`&SCF/&GCE` + `&PLANAR_COUNTER_CHARGE`) | `213`, `612`, `620–622`, `901–903`, `920–921` (`214` shipped in `0.6.0`). Verify CP2K `2026.2` section/periodicity gates explicitly; reject missing prerequisites |
| `0.6.3`: Reaction paths & transition states (CI-NEB / BAND & Dimer) | Strict endpoint atom/cell/PBC verification; linear/IDPP initial-path generation (optional `cp2kkit[science]` acceleration for IDPP); BAND/CI-NEB and Dimer transition-state inputs; built-in BAND output analysis (energy profiles, force/step convergence, candidate TS extraction, PBC wrapping, and R-TS-P trajectory/plot export) | `801–807`, plus read-only path analysis. Never execute CP2K or submit jobs |
| `0.6.4`: Self-contained 3D CUBE analysis (Bader, REPEAT, slices & extra exports) | **3D periodic Bader charge partitioning** from CP2K `E_DENSITY_CUBE` (explicit pseudopotential valence `q` check and fragment charge sums); **periodic REPEAT ESP charge fitting** from CP2K `v_hartree` CUBE; **2D planar slices and 1D line profiles** across density, CDD, ESP, ELF, and spin-density CUBEs; additional CUBE channels (`ELF`, `V_XC`, `EFIELD`) and `&MO_MOLDEN`/`&MO_KP` compatibility export; expanded `cp2kkit-viewer` rendering | `530`, `606`, `611`, `630`, core CUBE contracts + optional `cp2kkit[science]` (`numpy`/`scipy`). Defer general real-space wavefunction topology (AIM/RDG/IGMH from `.molden`) |
| `0.7.x` (demand-driven): Excited states, MD, convergence protocols & specialized methods | **TDDFT closed loop** (singlet/triplet, `NSTATES`, sTDA, excited-state forces/opt, SOC-TDDFT + UV-Vis broadening); **MD closed loop** (NVE/NVT/NPT, thermostats/barostats + T/E/P/cell evolution, RDF, MSD, frame extraction); **protected multi-file convergence protocols** (`CUTOFF`/`REL_CUTOFF`/k-point sweeps + plots); specialized tasks on demand (BSSE `660`, Raman/NMR/polarizability/XAS_TDP/CDFT, k-point RI-HFX, DFT-D4, correlated/semiempirical/`FIST`); `AGENT-3` capability registries | `130`, `150`, `511`, `642`, `650–654`, `660`, `700–721`, `1010–1012`. Demand-driven only; no delivery commitment |

### Track 4: Ongoing delivery discipline

- **Expand parsing only with concrete evidence.** Inspect actual TIMER,
  force/stress, population, DOS/band, BAND/NEB, TDDFT, MD, and optimization
  formats before adding fields. Extend strict restart reading without ignoring
  relevant physical settings.
- **Maintain delivery checks.** Keep core-only and optional-extra paths separate,
  preserve schema `0.1.0` and metadata compatibility, and distinguish CI
  definitions and offline artifact checks from publication.
- **Academic/research licensing posture and `1.0.0` readiness gates.** Keep the
  current academic/research positioning with explicit
  [third-party notices](../THIRD_PARTY_NOTICES.md) and required upstream
  citations; do not claim a whole-project standard OSS license or publish to
  PyPI unless upstream terms are explicitly resolved. Before considering a
  `1.0.0` milestone, satisfy four gates: (1) explicit contract/schema freeze
  decision across CLI exit codes (`0/2/3/4/5/6/7`), JSON schema, and MCP tool
  contract `1.x`; (2) passing CI across Python `3.10–3.14`, `[plot,ui]`,
  `[mcp]`, Ruff, and offline packaging; (3) at least one recorded read-only
  smoke verification on a real third-party MCP host; and (4) self-contained
  closure of the core daily workflow waves (`0.6.1`–`0.6.3`, and `0.6.4` if
  included in the `1.0` boundary).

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

1. **Defaults, SCF, and boundary behavior:** Poisson solver (`214`), density
   mixing (`330`/`331`), smearing distributions (`340`), outer SCF (`323`),
   `EPS_DEFAULT` (`304`), and WFN/MOTION restart controls (`520`–`524`) landed
   in `0.6.0–0.6.1`. Remaining candidates: low-dimensional vacuum, explicit
   centering (`213`), cell repetition, external structure links, and k-point
   symmetry (`311`).
2. **KIND, spin and constraints:** Build on explicit Ueff/L, collinear seeds,
   and fixed atoms. Review independent KIND/basis/potential controls, broader
   +U d/f ranges, CDFT, additional constraints, and anisotropic pressure.
3. **Methods and bases:** Audit broader meta-GGA tasks, native UZH-PBE checks,
   UZH-PBE0, wider HFX/ADMM/RI-HFX (including k-point RI-HFX diagnostics),
   DFT-D4, additional auxiliary/all-electron families, correlated/semiempirical/
   force-field methods, and linear-scaling SCF.
4. **Tasks:** Retain bounded molecular/surface partial-Hessian preparation and
   result observation. Staged candidates: BAND/CI-NEB, Dimer TS, TDDFT, MD,
   BSSE, Raman/phonons, NMR, polarizability, real-time propagation, PIMD, and
   XAS_TDP (never automatic execution or submission).
5. **Environment and outputs:** Mulliken/Lowdin/Hirshfeld/LibVori Voronoi
   inputs (`630`), `.out`/`.voronoi` parsing (`populations`), built-in RRHO/QH
   thermochemistry, and IR broadening (`ir-spectrum`) landed in `0.6.1`.
   Remaining candidates: SCCS (`ANDREUSSI`/`SAA_ANDREUSSI`), explicit-constraint
   GC-SCF (`&GCE` + `&PLANAR_COUNTER_CHARGE`), external fields, surface dipole
   correction, `&PRINT/&DOS` (`&CURVE`/`&PDOS`), k-point band paths,
   `&MO_MOLDEN`/`&MO_KP`, additional CUBE channels (`ELF`/`V_XC`/`EFIELD`),
   trajectory cadence, and protected cutoff/k-point convergence protocols,
   paired with built-in periodic Bader, REPEAT, 2D slices, and PDOS/band/
   work-function post-processing.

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
