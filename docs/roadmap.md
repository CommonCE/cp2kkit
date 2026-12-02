# Development status and next steps

Current software: **0.5.1**; schema: **0.1.0**.

## Planned 0.5.x release sequence

Status: **PKG-1 implemented in 0.5.0**, followed by **0.5.1** (bounded
molecular-orbital and electrostatic-potential CUBE post-processing with
headless/interactive `cp2kkit-viewer` integration); **DOC-1** and **AGENT-1**
remain planned for `0.5.2+`. The `0.5.x` cycle keeps the core package
pure Python standard library, preserves exchange schema **0.1.0** (unless an
explicit breaking schema decision is made separately), and preserves existing
CLI exit codes (`0/2/3/4/5/6/7`), main-menu numbering (`1–7`), and
non-destructive evidence rules. No delivery dates, package publication, or
native CP2K certification are implied.

| Order | Stage ID | Scope | Acceptance boundary |
|---|---|---|---|
| 1 | **PKG-1** (implemented in 0.5.0) | Lightweight CI (supported Python 3.10+ versions, core-only and optional `[plot,ui]` matrices), `unittest`/`compileall`/text-link checks, `pyproject.toml`/`MANIFEST.in` audit, and offline sdist/wheel build plus clean-venv install smoke checks | Keep the standard-library core isolated from optional extras (`plot`, `ui`, `viewer`, future `mcp`). Add only verified metadata/links; licensing and any public PyPI release remain explicit owner decisions with [third-party notices](../THIRD_PARTY_NOTICES.md) and [Multiwfn terms](../third_party/multiwfn/TERMS.md) unchanged and explicit. |
| 2 | **DOC-1** | Streamline `README.md` and `docs/roadmap.md` so current capabilities, Quick start, and active priorities stay concise; archive closed 0.2.x–0.4.x narratives and historical validation logs into dedicated records | Keep all existing local Markdown links resolving (`tests/test_project_text.py`), preserve version provenance, scientific/validation boundaries, third-party notices, and historical evidence without rewriting past validation claims. |
| 3 | **AGENT-1** | Define stable read-only tool/error contracts and add an optional thin local stdio MCP adapter over shared core read-only logic (starting with project discovery, output parsing, and quality assessment; bounded read-only extensions only after contracts are fixed) | Keep MCP strictly optional (standard-library core and CLI/TUI stay independent). Enforce protocol-only stdout, non-TTY safety, explicit workspace/path boundaries, structured domain errors, and evidence/`null` preservation; never auto-run CP2K, Shermo, or schedulers. Test schemas, ambiguity, malformed/truncated outputs, and core-only isolation; claim host integration only after an actual client smoke test. |

**Deferred outside this initial 0.5.x sequence:** `AGENT-2` (preview/protected
generation), `AGENT-3` (capabilities/remote adapters), `ARC-3`, `PERF-1`,
`ROB-1`, `TEST-1`, coordinated `cp2kkit-viewer` release packaging, and broader
native CP2K validation remain separate backlog items unless explicitly scheduled
in a later `0.5.x` round. See the
[Agent integration and optional MCP track](#planned-agent-integration-and-optional-mcp-support)
and [review follow-up backlog](#review-follow-up-backlog) below for detailed
acceptance boundaries.

## 0.5.1 molecular orbital and ESP CUBE post-processing

- Extend `cube.py` to recognize CP2K `HARTREE POTENTIAL` (`hartree-potential`,
  `hartree/e`), CP2K `WAVEFUNCTION ...` (`orbital-amplitude`, `bohr^(-3/2)`),
  and derived `cp2kkit cube-mo`/`cube-esp` headers, while preserving
  density-only rules in `cube-diff`/`cube-planar` and flagging CP2K 2026.2
  orbital title-offset quirks without altering `mo_index`/`spin_channel`.
- Add `cube_mo.py` (`cp2kkit cube-mo` / TUI **6/4**) for streaming O(1)-memory
  orbital normalization, lobe weights, shift-invariant `V_IPR`, histogram-based
  isosurface recommendations, and optional exclusive `|\psi|^2` CUBE or planar
  CSV export.
- Add `cube_esp.py` (`cp2kkit cube-esp` / TUI **6/5**) for explicit-convention
  ESP sign/unit conversion, planar potential profiles, and two-slab streaming
  Marching-Tetrahedra Politzer-Murray density-isosurface statistics.
- Upgrade `viewer.py` and `cp2kkit view` for headless `--render-png` without
  `DISPLAY`, anti-double-flip ESP mapping, and optional `cp2kkit-viewer` 0.2.2
  palette/color-range/colorbar-label forwarding while preserving `0.2.1`
  compatibility and schema **0.1.0**. See the
  [MO and ESP contract](cube-mo-esp-contract.md).

## 0.5.0 packaging, CI, and clean-venv checks (PKG-1)

- Add core-only CI for Python 3.10–3.14, `[plot,ui]` checks on 3.10 and
  3.12, and separate packaging and Ruff checks.
- Audit project metadata and the manifest; build and inspect an offline sdist
  and a wheel built from it, with optional extracted-sdist regression tests.
  Smoke-test the wheel from a clean virtual environment without dependencies.
- Keep the standard-library core, schema **0.1.0**, CLI exit codes and main-menu
  numbering unchanged. Licensing and PyPI publication remain owner decisions;
  packaging checks do not certify native CP2K execution.

## 0.4.9 optimization criteria and trajectory matching

- Observe supported GEO_OPT/CELL_OPT convergence criteria (`OPT|` and legacy
  formats, including signed `CELL_OPT` pressure deviations), retain per-line
  evidence, block positive quality on malformed records or contradictions, and
  keep legacy energy/CSV/structure interfaces compatible.
- Associate explicit output steps with unique XYZ/extXYZ frames (`cp2kkit
  match-trajectory` and TUI **5/4**) using 1-based `--segment`, explicit
  energy tolerance (`1e-6` hartree default), CP2K 2026.2 EXTXYZ
  `Step=`/`Time=`/`Energy=` metadata, conservative preceding line-search
  disambiguation, and segment-scoped `- Atoms:` count checks; never infer a
  final frame from filenames, timestamps, or `frames[-1]`.
- Add `plot --kind convergence` (Cartesian log + signed pressure linear panels)
  and verified single-frame viewer staging while preserving schema **0.1.0**,
  exit codes (`0/2/3/4/5/6/7`), and main-menu numbering (`1–7`).
- See the [observation contract](geo-opt-contract.md) and
  [development handoff](development-handoff.md) for closeout checks and limits.
  This work is separate from the sequential
  [0.5.x release plan](#planned-05x-release-sequence) (`PKG-1`, `DOC-1`,
  `AGENT-1`) and broad native certification.

## 0.4.8 optional companion viewer CLI/TUI integration

- Add `cp2kkit vibration --format viewer-scene` (`build_viewer_scene` /
  `export_viewer_scene`) to export complete CP2K normal-mode tables paired with
  an explicit reference geometry (rejecting incompatible `NONE`/`XYZ`
  geometries) without changing standard vibration JSON/CSV.
- Add foreground launcher `viewer.py` (discovering the standalone companion
  `cp2kkit-viewer` via `--viewer`, `CP2KKIT_VIEWER`, active Python environment
  `bin/`, or `PATH`), `cp2kkit view`, opt-in CLI `--view` (`cube-diff`,
  `cube-check`, `vibration`, `export-structure`, `generate-input`), and
  interactive TUI `v` actions in main **2**, **3**, **4** (read-only draft
  preview), **6/1**, **6/2**, and **7**. Batch CLI remains headless by default
  and schema remains **0.1.0**.
- Forward resolved CUBE length units (`--cube-length-unit`) and refuse to open
  unknown-unit CUBEs. Keep `cp2kkit` 100% pure Python; the standalone Rust X11
  viewer lives in its own `cp2kkit-viewer` repository (packaged separately for
  `cp2kkit[viewer]`).

## 0.4.7 surface adsorbate vibrations and Shermo imode=1

- Extend bounded CP2K 2026.2 `VIBRATIONAL_ANALYSIS` input generation to periodic
  surface partial-Hessian calculations (`PERIODIC XYZ`, explicit whole-atom
  `--fixed-atoms` / menu **9** / **420** with at least one fixed and one active
  atom, `POISSON_SOLVER PERIODIC`, `FULLY_PERIODIC T`, skew cells allowed,
  `OT/STRICT` or `diag` with optional Fermi-Dirac smearing and `ADDED_MOS`).
  Keep isolated molecular defaults, input hashes and constraints unchanged.
- Extend `parse_vibration` / `cp2kkit vibration` / main **7** to observe periodic
  `XYZ` partial-Hessian normal-mode tables without gas-phase `ROT|` projection,
  recording `periodicity`, `periodicity_sources`, `rotovibrational_vectors` and
  positive unique `displacement_atoms`.
- Extend external Shermo 2.6.2 thermochemistry (`thermochemistry`, `shermo-read`
  and main **7 / s**) with explicit `--thermo-model ideal-gas|vibrational-only`,
  required `--active-atoms` and independent full-system `--energy-output` for
  `vibrational-only`, explicit `--element-masses EL=MASS ...`, `-imode 1 -PGlabel C1`
  invocation, default `harmonic` low-frequency handling (and explicit `grimme`
  with rotational-inertia caveat), `U == H` precision checks and nullable
  gas-phase rotation/linearity/point-group fields.

Internal thermochemistry, full-system periodic phonons/q-point integration,
adsorption free-energy subtraction, review backlog cleanup and 0.5 packaging
remain separate work.

## 0.4.6 analysis menu parity and molecular vibration inputs

- Implement local adapters **5/2** (parse/export), **5/3** (plot) and **6/3**
  (planar profiles) over the existing analysis operations. Keep main **7** and
  its **s** action, other menu numbers and batch CLI commands unchanged.
- Extend only the [molecular generation subset](vibration-contract.md) to
  D3/D3(BJ) and collinear UKS with existing charge/multiplicity checks. Keep
  isolated MT, classic PBE GPW, Gamma OT/STRICT and the other task restrictions.
  Tagged-source force-path inspection is not native validation.

Internal/surface thermochemistry, architecture refactoring and packaging remain
separate work.

## 0.4.5 stabilization: energy, vibrations and Shermo

- Observe the unique native CP2K 2026.2 reference electronic energy adjacent to
  a complete frequency block. Keep its printed unit and line evidence; a late
  force-evaluation energy from that vibration is not a substitute. An explicit
  separate single-point output can supply the composite electronic energy.
  Preserve last-observed energy semantics and reject nonzero tokens that
  underflow to zero.
- Preserve signed frequencies and report displacement atom identities. Require
  an explicit reference XYZ frame, matching atom order, masses and multiplicity
  before handing data to thermochemistry. This does not infer a structure from
  filenames or frame order, or certify a minimum.
- Implement [external Shermo 2.6.2 thermochemistry](shermo-thermochemistry.md)
  through API, CLI and main menu **7 / s**. Invocation requires explicit user
  action; preparation, process exit and parsed results remain distinguishable.
  Existing Shermo output can be read without execution. Source-format synthetic
  and mocked-process tests are not native execution or scientific validation.

The [0.4.5 handoff](development-handoff.md#historical-handoff-045) records two
bounded native water adapter comparisons, not general CP2K/Shermo validation.
The [source-tree closeout](development-handoff.md#045-source-tree-closeout)
records completed regression checks separately from packaging or publication.

**Later:** extend native reference coverage and define a separate internal
thermochemistry backend only after establishing reference comparisons and
reviewing upstream terms. Do not silently switch backends. Surface
selected-mode corrections, broader CP2K coverage, periodic phonons, NEB and
reaction-path analyses are separate directions. Formal packaging remains a
0.5 readiness item.

## Molecular vibrational result observation (0.4.4)

This bounded development stage is complete; see the [closeout](closeout-0.4.4.md)
for source regressions and validation against existing output. The
[result contract](vibration-results-contract.md) covers read-only
CP2K 2026.2 molecular Cartesian normal-mode tables, explicit block selection,
signed frequencies, textual completeness and JSON/CSV. The
[application layout](menu-numbering-draft.md#application-workflow-layout-044)
retains main entries 1-4, groups quality at 5/1, CUBE operations at 6/1 and 6/2,
and places vibration at 7. Local parse/plot/cube-planar adapters followed in
0.4.6. Formal packaging is deferred to 0.5.

Shermo molecular thermochemistry is a separate 0.4.5 operation, not part of
this 0.4.4 historical baseline. Periodic phonons need their own q-point,
force-constant and normalization contracts rather than molecular RRHO.
Trajectory, electronic-structure and reaction-path groups have no frozen numbers.

## Molecular vibrational input task (0.4.3)

Complete the [bounded first task](input-generation.md#molecular-vibrational-inputs-043),
with the [0.4.3 closeout](closeout-0.4.3.md) defining acceptance and deferred work:
CP2K 2026.2, isolated Gamma PBE classic GPW closed-shell RKS OT/STRICT,
central finite differences of forces. The user-authorized Poisson follow-up
uses MT/PERIODIC NONE with orthorhombic/displaced-atom lower-bound checks,
without automatic cell enlargement or a change to periodic electrostatics.
Electronic-density extent and box convergence remain unverified. Shared
API/CLI/TUI/config/replay and
protected writer; explicit bohr DX, task SCF/QS presets and origin metadata.
Other functionals/spins/solvers, extra dispersion, CUBEs, periodic phonons,
intensities, thermochemistry and output analysis are outside this stage.
Tagged-source/manual checks and synthetic tests are not native execution or
scientific validation. Geometry is explicitly supplied, never inferred to be
an optimized minimum. Actual acceptance/force/frequency convergence requires
separate authorization and a new calculation directory. The final input passed
one authorized small-molecule native execution/diagnostic-output check; this
is not force/frequency precision convergence or universal runtime certification.
The initial source closeout covered 673 tests, with no skips; the contract
addendum and initial source/sdist verification reached 680. A subsequent
terminal-width fix raises source coverage to 681 on Python 3.10.22 (three optional
plotting skips) and 3.12.16 (no skips), including unsized PTY behavior. Broader
platform/extra installation coverage remains unverified; see the closeout for
installed-core/package acceptance. Version 0.4.3 is user-assigned,
not a publication or schema-version decision. The final
[consumer-contract baseline](vibration-contract.md) and
[public example](../examples/vibration-contract/README.md) expose this producer
boundary without consumer-specific models. The [contract index](contracts.md)
and development prompts require proportionate contract impact assessment for
future public interface changes; internal refactors need not create new specs.

## GEO_OPT consumer contract (0.4.2)

- Maintain a [public synthetic baseline](../examples/geo-opt-contract/README.md)
  with selected-field expectations, legacy-field presence, explicit scalar types
  and Python/CLI parity/strict-exit regressions. The
  [0.4.2 closeout](closeout-0.4.2.md) completes this development stage with 655
  source-tree regressions and isolated sdist/wheel/core-installation checks on
  Python 3.12.16. No immutable release checkpoint or native certification is implied.
- Implement parser identity, explicit last-observed energy and step/SCF evidence,
  damaged-record context and conservative ambiguity handling. Existing fields keep
  their meanings. See [consumer semantics](geo-opt-contract.md).
- Implement independently evidenced charge, multiplicity, UKS/spin treatment and
  GPW/GAPW QS representation using tagged output-source labels. Preserve ordered
  raw records, conflict/unsupported statuses and unknowns. This is not a complete
  method or physical-model reconstruction. Broader method/spin mappings require
  their own format references and tests.
- Structure follow-up: reuse read_structure/read_xyz (XYZ/extXYZ), but first add
  evidenced trajectory step/comment semantics and explicit output/frame matching.
  Current frame selection is not proof of final optimization identity.
- Final-candidate criteria/order validation and native output-layout validation
  remain future work. Do not treat text quality as final-state certification.

## Potential and frontier-orbital output (0.4.1)

- Add independent V_HARTREE_CUBE/MO_CUBES generation, shared stride and final-step
  cadence for target 2026.2 GPW Gamma. CLI, menu, review, config/replay and CDD
  use the same validation and protected input writer.
- Preserve native potential sign and orbital-amplitude meaning explicitly.
  Count/spin/solver gates reject unsupported requests without changing the model.
- Default output is unchanged. New-field GAPW/xTB/non-Gamma/legacy-target support,
  smearing frontier definitions, all-orbital dumps, physical ESP conversion,
  potential/orbital post-processing and automatic native execution remain outside this stage.

- The [three-case preparation protocol](cube-native-validation.md) and example
  helper stage H2O RKS OT/diag and H2O+ UKS OT with checked actual data, input/source
  hashes and null pending results. Synthetic preparation tests are not CP2K runs.
  Main SCF, post-SCF virtual convergence, actual CUBE inventory and process/scheduler
  exits are independent evidence levels; late failures do not block data-chain
  development and must not be relabeled clean success.
- [Native-format regression coverage](cube-native-validation-results.md) includes
  privacy-filtered stdout/header selections and exact UKS total-density title
  recognition, not a new scalar type or expanded legacy-target support. Private
  execution records and environment-specific diagnostics are not distributed.
  Format coverage does not establish clean execution or scientific convergence.
- [0.4.1 closeout](closeout-0.4.1.md) adds the explicit offline audit example,
  small provenance-tagged native excerpts and failure/status/identity regressions.
  Shared parsers and exclusive writers remain authoritative; unknown evidence is
  null and there is no global release/scientific-pass flag or public audit API.

## Density and surface workflows (0.4.0)

- Add native-grid plane means/full-slab/cumulative electron integrals, explicit
  skew-cell geometry and units, streaming validation, and exclusive CSV/JSON.
- Add deterministic H2O/NH3/CO2-on-h-BN fixed-geometry preparation using existing
  whole/A/B generation; no implicit calculation or submission in software.
- [Format/data-chain validation](surface-density-validation.md) remains separate
  from process and scientific acceptance. Private execution details are excluded
  from public documentation; their omission is not a passing result.
- Continue functional regression without quantum calculations. Clean-run evidence
  remains separate from deterministic software/data-chain tests.
- Remaining release/scientific work: obtain clean-run evidence and separately
  converge reference states, geometry, grids/bases/cell and k-points.
  No Bader partitioning, ghosts, automatic charge transfer or metal-surface
  convergence is claimed. Existing hybrid scope is unchanged.

The sections below record implementation and preparation milestones. Subsequent
small-system smoke checks do not broaden the supported combinations or establish
general scientific accuracy, force accuracy or performance.

## Hybrid stabilization baseline (0.3.6; no scope expansion)

- Freeze the [six-mode support boundary](input-generation.md#stabilization-baseline-036)
  rather than adding methods or broadening ADMM/RI combinations.
- Cross-mode synthetic regression independently enumerates 1296 combinations:
  363 accepted, 933 rejected without replacing an existing input or creating
  sidecars/staging artifacts. Check effective operator/model/parent/resource
  identity, immutable requests, resolved PBC/automatic spin, manifest replay and
  CLI rejection alongside the existing focused CLI/TUI/data/protection tests.
- No production generator changes, physical-default changes, version/schema
  changes or new calculation execution are introduced. Native compatibility,
  convergence, approximation accuracy and performance remain separate work.

## Native validation preparation (0.3.6; no calculations)

- [Preparation protocol](admm-ri-native-validation.md) and example helper stage
  six water ENERGY cases: direct HFX, ordinary ADMM, ADMMS, independent RI,
  ordinary ADMM+RI and ADMMS+RI. Identical PBE0/RKS/OT/NONE geometry, cell,
  charge/spin, ORB/potential and common numerical settings isolate the declared
  approximation/backend differences. Inputs/data are written to a new directory.
- Byte provenance, portable case-local data links and null pending result fields
  accompany the inputs. Synthetic helper tests do not establish native acceptance.
- Native syntax/build, clean exit, SCF convergence, paired energy differences,
  convergence studies and timing/memory each have separate acceptance gates.
  No binary probe, CP2K/MPI run or scheduler submission is performed; actual
  execution still requires explicit authorization, resources and new run paths.

## Explicit ADMMS Stage 2 (0.3.6)

- Explicit `admm_variant` / `--admm-variant` / menu 122 selection defaults to
  BASIS_PROJECTION, preserving legacy meaning. ADMMS is never implied by RI.
- ADMMS resolves charge-constrained projection, NONE purification and MERLOT
  scaling with DEFAULT correction. MO_DIAG is rejected, not overridden.
- Initial scope: target 2026.2 PBE0 classic GPW Gamma NONE RKS OT ENERGY,
  without explicit magnetism/CDD; optional RI requires metric HFX. Broader
  independent ordinary ADMM behavior is unchanged.
- Config/manifest/CLI/TUI replay and protected publication are covered by synthetic
  tests; native syntax/build, convergence, accuracy and performance remain unverified.
  Actual calculations require separate authorization and new run directories.

## Ordinary ADMM + RI-HFX Stage 1 (0.3.6)

- Implement the [audited minimum](admm-ri-hfx-audit.md): target 2026.2 PBE0,
  classic GPW Gamma NONE closed-shell RKS OT ENERGY / RI_METRIC HFX only.
  Explicit magnetism and CDD bundles are excluded, independent modes unchanged.
- Reuse checked AUX_FIT identity as the automatic RI parent. Preserve ordinary
  BASIS_PROJECTION, purification, scaling NONE and DEFAULT correction; no ADMMS.
- CLI/TUI/config/manifest replay share validation and existing protected writers.
  Parent/source checks and synthetic tests are not native or numerical validation.
- Stage 2 adds explicit ADMMS above. Deferred: broader combination scopes, native syntax,
  convergence, comparison with ADMM/direct HFX and performance checks. Native
  work requires separate authorization and new run directories.

The following version sections describe historical implementation stages;
0.3.6 supersedes their blanket RI+ADMM exclusion only for the intersection above.

## Returned-run hardening (0.3.5)

- Automatic hybrid data files use portable runtime names when they resolve to
  the checked sources in the selected data root. Explicit overrides remain
  unchanged; absolute source evidence remains protected. T_C_G_DATA uses t_c_g.dat.
- Hybrid ENERGY_FORCE explicitly prints forces to stdout in hartree/bohr.
  Periodic HSE06 range preflight warns using the documented screening equation
  and emitted-cell face spacing, without model/threshold changes.
- Main/geometry convergence, process exit, force accuracy, RI size/radius
  convergence and performance remain separate evidence levels. Private runtime
  diagnostics are not distributed and no stable RI/scientific acceptance is claimed.
- Next: independently review periodic HSE06 models and collect force/convergence
  evidence only in separately authorized fresh directories. Existing results are
  not repaired or resubmitted. Menu IDs, physical defaults and schema are unchanged.

## RI-HFX and hybrid acceleration matrix implemented (0.3.5)

- Add explicit PBE0/HSE06 Gamma RI-HFX at 121 for target 2026.2, retaining
  classic GPW NONE/XYZ ENERGY/ENERGY_FORCE/GEO_OPT, RKS/UKS and OT/diag
  without +U/smearing. Other-hybrid RI, RI+ADMM, non-Gamma, CELL_OPT,
  GAPW, manual RI bases and UZH-PBE0 remain deferred.
- Require actual ORB files and reuse selected payload/alias/q/hash checks;
  AUTO_BASIS RI_HFX MEDIUM (optional SMALL/LARGE/HUGE), SORT_BASIS EXP,
  metric HFX inheriting the shared exchange operator, RI_FLAVOR RHO.
  This is not an AUX_FIT/RI_AUX registry expansion.
- Optional independent TRUNCATED metric requires an explicit angstrom radius;
  XYZ bounds use emitted-cell face spacing. HFX stays the default; no automatic
  Multiwfn-matching radius. All RI modes resolve/protect T_C_G_DATA for startup.
  Full-path threshold metadata/review separates QS source-derived precision from
  HF/RI native defaults, without changing numerical inputs.
- Shared CLI/TUI/config/replay exposes metric/radius, size, EPS_FILTER and MEMORY_CUT;
  inactive nondefaults fail. MEMORY_CUT is batching, not total memory;
  direct HF/MEMORY is not emitted and nondefault hf_memory conflicts with RI.
- Publish the [hybrid acceleration capability matrix](input-generation.md#ri-hfx-and-hybrid-acceleration-matrix-035)
  and additive effective metadata, reusing CDD HFX identity checks and protected
  writers. Existing direct/ADMM input text defaults remain unchanged.
- Initial implementation used target-version manual/local sources and synthetic
  generation/regression only. Later returned-run observations and remaining
  validation limits are recorded in the 0.3.5 section above; real checks still
  require separate authorization and fresh run directories.


## ADMM auxiliary-library emission correction (0.3.4, version retained)

Version remains 0.3.4 by explicit user request; the correction is retained.

- Require matching orbital records before applying a portable UZH orbital alias;
  auxiliary-only files keep their resolved source paths. The default data-directory
  and environment paths no longer need the explicit orbital-file workaround.
- Add emitted-file/manifest checks for all auxiliary sizes, source-selection
  routes, CLI and shared libraries; preserve the genuine UZH orbital behavior.
- Existing 0.3.4 inputs are not repaired automatically. Regenerate to new paths.
  No physical settings, schema or interfaces change; no CP2K calculation is run.

## ADMM and auxiliary-basis infrastructure implemented (0.3.4)

- PBE0/HSE06 opt-in ADMM: BASIS_PROJECTION, exchange scaling NONE,
  operator-consistent DEFAULT correction; auto MO_DIAG for OT / NONE for diag.
  No change of solver, HFX fraction, range parameter, radius or potential family.
- Independent AUX_FIT registry 200-203 / admm-dz, admm-dzp (default),
  admm-tzp, admm-tz2p. Actual ORB/AUX data required, with selected Gaussian
  payload/q/hash checks and conflicting-alias rejection across emitted files.
- Shared CLI/API/TUI/config/replay, menu 122/223, split KIND and CDD identities;
  existing writers protect auxiliary sources and preserve sidecar exclusivity.
- Existing target-2026.2/classic-GPW/Gamma/NONE-or-XYZ/hybrid task/spin/SCF
  gates remain. No RI-HFX, UZH-PBE0, GAPW or ADMM on the other hybrids.
- Defaults remain ADMM-off and schema 0.1.0. Local source/data inspection and
  synthetic software checks are not native acceptance or scientific validation.
  See [ADMM capability and limits](input-generation.md#admm-and-auxiliary-bases-034).


## Remaining direct-HFX profiles implemented (0.3.3)

- Add BHandHLYP (50% HF), M06-2X (54% HF, kinetic-energy density), and PBEh
  (explicit dimensionless fraction in (0,1], no default) at chooser 19/20/21.
- Require Libxc assertion for the two fixed Libxc hybrids; preserve existing
  bounded direct-HFX tasks/models/operators, family potentials and writers.
- M06-2X permits D3 with reference M062X, not D3(BJ); BHandHLYP/PBEh permit
  no extra pair correction pending a separate parameter/identity audit.
- All 21 Multiwfn-referenced DFT selections now have bounded generation paths;
  this is not full Multiwfn feature parity, native acceptance or scientific validation.
- CLI/TUI/config/replay/CDD use the same effective XC/HF definition. No calculations.
- User-authorized fresh comparison: Multiwfn 2026.10.18, 64 pairs/128 successful
  generator processes, 62 policy-adjusted matches. Two M06-2X-D3 inputs differ
  in upstream reference key (M06-2X versus checked CP2K 2026.2 M062X); other
  checked semantics/data match in 64/64. High-precision PBEh allows documented
  upstream rounding, not exact fraction identity. 48 negative CLI checks and
  479 regression tests passed; no native CP2K calculation or acceptance test.

## Hybrid family-potential correction (0.3.2)

- Prefer actual exact-hybrid entries; otherwise select GTH-BLYP for B3LYP and
  GTH-PBE for PBE0/HSE06 without extra approximation approval.
- Preserve family identity, approximation status, data hashes and fixed q.
  Missing family entries fail without cross-family substitution. Other XC
  approval policies and hybrid scope remain unchanged; no CP2K calculation.


## Implemented first direct-HFX hybrids (0.3.2)

- PBE0 → HSE06 → B3LYP input generation, shared API/CLI/TUI/config/replay;
  local chooser 16/17/18 preserves original 1-15 and xTB 30/31/32.
- Target 2026.2, GPW classic MOLOPT/UCL Gamma NONE/XYZ ENERGY/ENERGY_FORCE/
  GEO_OPT, RKS/UKS, OT/diag without smearing or +U; existing density/CDD reused.
- Complete native XC/HF definitions: PBE0 25%, HSE06 25% short-range with
  matching omega=0.11 bohr^-1, B3LYP 20% and explicit VWN3.
- Explicit full/short-range/truncated operators; periodic global auto radius
  min(6 angstrom, minimum emitted-cell face spacing/2.01); user radius bounds,
  screening and per-MPI-process MiB memory controls at 120/CLI.
- No restart-dependent SCREEN_ON_INITIAL_P, solver/model changes, automatic
  ADMM/RI-HFX, UZH-PBE0 enablement or fabricated matched potentials.
  Data-directory TRUNCATED inputs require protected/hash-recorded t_c_g.dat.
- Source/manual checks and synthetic generator tests only; no CP2K calculation.
  Broader combinations and native/scientific validation remain separate.
  See [capability matrix](input-generation.md#direct-hfx-hybrids-032).


## Implemented parser compatibility follow-up (0.3.1 retained)

Version retained by explicit user request. Total FORCE_EVAL energy parsing accepts
both `[a.u.]` and `[hartree]` labels, preserving hartree values and original
text/line/hash evidence. Complete-token checks, rejection of unsupported units,
malformed/non-finite handling, segmentation and conservative quality rules remain
unchanged. Regression fixtures are synthetic; read-only checks of existing local
CP2K 2026.1 xTB output are a separate, narrow format check, not version certification.
Validation: 455 regression tests passed, none skipped, including expanded synthetic
unit/token-boundary cases and a CLI subprocess check. Read-only re-parsing of the
10 existing local xTB outputs recovered all reported energies in the seven normally
terminated runs, matching recorded values/evidence and unchanged source hashes;
missing energy records remain missing. Private diagnostic logs are not distributed.
No new calculation or submission is part of this parser fix. GFN0 non-SCC quality
classification and installed-build compatibility remain outside this fix.

## Implemented GFN2 OT compatibility policy (0.3.1 retained)

Reject GFN2 OT for legacy targets 2025.2/2026.1 in the shared generator before
writing; require explicit `--scf diag` / menu 320, without changing saved requests
or automatically falling back. Target 2026.2 retains OT; version_compatibility
adds gfn2_ot_enabled as generation policy, not proof of installed build support.
The 2025.2 restriction is conservative and has no native-run evidence.

Inspected sources distinguish the legacy OT p_mix_new density-update path from
the newer use_rho branch. These are source observations, not installed-build
certification or proof of a unique runtime fix. Private installation diagnostics
and execution details are not distributed.
No new calculation or submission is part of this generator protection change.
GFN0/GFN1, default DFT physics and schema 0.1.0 remain unchanged.
Validation: 458 regression tests passed, none skipped, including 23 xTB tests.
Read-only replay of 20 prior local input manifests produced byte-identical input
text for 15 still-supported cases and rejected five legacy GFN2 OT requests;
source inputs remained unchanged. Version/text/link checks, compileall and
`git diff --check` passed. No new native run is implied by these checks.

## Planned Agent integration and optional MCP support

Status: **planned, not implemented**. This is a parallel development track to
scientific feature coverage, not a claim of an available MCP server, registered
host tools, or downstream-platform compatibility. **AGENT-1** is scheduled as
Stage 3 of the [planned 0.5.x release sequence](#planned-05x-release-sequence)
(following `PKG-1` and `DOC-1`); **AGENT-2** and **AGENT-3** remain unassigned,
and no delivery dates are set.

### Scope and architecture

Support external workflow tools and result import adapters through a shared
deterministic toolkit API. Keep intent interpretation, private object mappings,
persistence and workflow decisions in downstream consumers; cp2kkit remains
responsible for validated input generation, parsing, quality assessment and
evidence-preserving exports. Follow the
[producer/consumer boundary](architecture.md#producer-and-consumer-responsibilities);
consumer-specific deployment adapters are not core data models.

- Reuse existing domain models, registries, validators, parsers and protected
  writers. CLI, TUI and Agent adapters must not implement separate scientific rules.
- Define supported request/result contracts with semantic parameter names, units,
  index conventions, side effects and compatibility rules. TUI navigation numbers
  are not an Agent protocol. Preserve existing CLI exit codes and distinguish the
  tool-contract version from software and scientific-data schema versions.
- Add MCP as an optional thin adapter, with an optional dependency or separate
  adapter package; preserve the standard-library core and independent CLI/TUI.
  External workflow tools may instead use their own protocol over the same API.
  Do not require a plugin framework, database or workflow engine.
- Confirm the target consumer's protocol, file access model and execution ownership
  before implementing host-specific setup outside the core. Public installation
  and tests must remain independent of consumer repositories and private fixtures.

### Staged delivery and acceptance

| Stage | Planned scope | Acceptance boundary |
|---|---|---|
| AGENT-1: contracts and read-only MVP | Define supported API/error contracts; expose project discovery, output parsing and quality assessment through a local stdio MCP adapter | Test tool discovery, request/result schemas, ambiguity, malformed/truncated output, non-TTY operation and protocol-only stdout; results agree with shared core logic and preserve evidence/unknown values. Host integration is claimed only after an actual client smoke test. |
| AGENT-2: preview and protected generation | Add structure inspection, input validation/preview and explicit file publication; incrementally advance ARC-3 validation/resolution/render/manifest separation | Preview creates no files; shared defaults, scientific settings and generated text remain consistent with CLI/TUI. Agent writes reject existing targets by default; any replacement requires separately defined explicit authorization. Test collisions, source changes between preview/write, repeated calls, interruption and rollback without changing existing CLI replacement behavior. |
| AGENT-3: capabilities and deployment adapters | Expose generic capabilities derived from shared registries/rules; evaluate remote MCP transport only when needed. External adapters own workspace resolution and internal object mappings | Report target-version, task/model/build/data restrictions and validation levels without duplicating policy. Check workspace isolation, bounded responses, authentication/authorization and audit requirements in each deployment. Downstream compatibility remains unverified until checked there; no private IDs or persistence dependencies enter the core contract. |

The first MVP does not depend on completing the full ARC-3 refactor. Extend the
adapter incrementally after read-only contracts are stable; structure export and
Cube checks/differences are later candidates, not automatically exposed commands.
Prefer local stdio for the initial local adapter. Evaluate Streamable HTTP
for remote/shared deployment only after checking client compatibility, the target
MCP specification/SDK, and service-security requirements.

### Tool contracts, safety and evidence

- Return structured domain errors with stable identifiers, affected fields and
  explicit candidates or missing information. Preserve ambiguity rather than
  choosing by file time; request scientific decisions instead of silently changing
  charge, spin, periodicity, approximations or unsupported combinations.
- Keep validation/preview separate from publication. Recheck source identity and
  target protection at write time; reuse staged publication and ownership-aware
  rollback. Do not imply crash-atomic multi-file writes or blind retry safety.
- Enforce allowed read/write workspaces, path/symlink checks and resource limits
  in the tool/service boundary, not merely in prompts or tool descriptions.
  Define timeouts, cancellation and partial-output behavior. Bound file reads and
  responses; large logs/Cubes should return summaries and artifact references.
- Keep content hashes, units, source locations and scientific evidence. Define
  path/raw-text redaction before external transfer; do not embed secrets or
  sensitive consumer structures/results in prompts, fixtures or audit logs.
  A remote file path alone does not transfer or grant access to an artifact.
- Distinguish tool completion, input generation, syntax acceptance, actual execution,
  normal termination, electronic/geometry convergence and scientific validity.
  Build assertions and source/data checks must not become runtime certification.
- Exclude arbitrary shell execution, job submission/cancellation, deletion and
  autonomous repair/reruns from the initial tools. Future execution integration
  requires separate scope and authorization, stable job identities, duplicate-job
  prevention and recovery; execution remains owned by external workflow tools.
- Review actual third-party authorization for the intended internal use, service
  deployment or distribution before downstream rollout. The unresolved boundaries in
  [third-party notices](../THIRD_PARTY_NOTICES.md) remain; MCP wrapping or a Python
  rewrite does not establish additional permission.

### Verification and dependencies

Add deterministic contract and adapter tests with synthetic fixtures/mocks for
normal, invalid, ambiguous and interrupted requests, write protections and host/core
consistency. Keep stdio protocol output separate from diagnostics. Test installation
with and without optional MCP dependencies and retain CLI/TUI regression coverage.
No test may implicitly launch CP2K or submit jobs; real client checks, native CP2K
validation and scientific validation are separate evidence levels.

Continue the existing real-fixture/version-matrix and packaging/CI priorities below.
Agent access does not improve parser coverage by itself. This roadmap entry changes
no current API, schema, dependency, Agent configuration or execution authorization.

## Proposed 0.3.x scope: functional and method coverage

The [functional/method expansion proposal](functional-roadmap-0.3.md) follows
Multiwfn 2026.10.1's outCP2Kinp menu and XC/HF/ADMM/RI/dispersion branches,
not an independently chosen 14-profile list. The reference DFT scope contains
21 selections (including configurable PBEh and complete B97M-rV/BEEF-vdW),
without counting ADMM/dispersion variants as additional functionals. Preserve the original five profiles.
Add the **GFN-xTB series (GFN0, GFN1, GFN2)** separately: native GFN0/1,
tblite GFN2. Stage registry/LDA/GGA, meta-GGA, complete nonlocal methods and
hybrids; xTB can proceed after method dispatch exists. Audit target-version
keywords/units, data/model pairing, spin, tasks and build requirements; do not
copy automatic physical changes, unchecked parameters or direct writes blindly.
MP2/RPA/GW, double hybrids and other non-XC methods remain separate later scopes.
The non-hybrid subset is implemented in 0.3.0 below; 0.3.1 adds xTB before
hybrids at the user's request. Version 0.3.2 now adds PBE0/HSE06/B3LYP;
version 0.3.3 adds BHandHLYP, M06-2X and configurable PBEh. Default PBE input
physics is unchanged.

### 0.3.1 implemented GFN-xTB scope

- Separate method dispatch and model reference electron counts, not XC profiles
  or GTH q reuse. Exact new chooser IDs: 30 GFN1, 31 GFN0, 32 GFN2 (tblite).
  140/141/142 expose model, explicit tblite build assertion and numerical accuracy.
- Checked release targets: 2024.2/2024.3/2025.1/2025.2/2026.1/2026.2 for GFN1;
  GFN0 starts at 2025.1, GFN2/tblite at 2025.2. Emit legacy/new syntax, filenames
  and data hashes per target; reject unavailable upstream backends without fallback.
  Keep H-Rn, nonperiodic Gamma closed-shell ENERGY/ENERGY_FORCE/GEO_OPT.
  GFN1 defaults to OT; GFN2 OT is now enabled only on target 2026.2, with explicit
  diag required on legacy targets as documented above. GFN0 is non-SCC. GFN2 OT uses
  EPS_SCF, 2026.2 native SCC/diag uses ACCURACY. Fixed-atom references are
  target-specific for xTB; EXTXYZ starts at 2026.1.
- Shared geometry/motion/constraints and staged input writer; optional JSON,
  config/replay and menu applicability. Native parameter/D3 files can be read/
  hash-checked at pinned identity; no model coefficients or Fortran are bundled.
- Historical compatibility follow-up, before the native crash guard: 450 tests passed (20 xTB-specific tests), none skipped.
  Earlier 0.3.1 checkpoint: 444 tests/14 xTB tests; no native calculations.
  Source/data-only assembly passed 39 valid model/version/task cases across
  all six targets; all native H-Rn electron tables agree. GFN2 built-ins remain
  backend_unchecked; no linked build is probed. Generated DFT text matched the pre-change
  generator in all 45 water profile/task comparisons. Read-only native data
  assembly checked GFN0 model bytes and GFN1 model/D3 bytes; GFN2 built-ins stay
  backend_unchecked. Synthetic generation/interface/negative/protection tests
  and static source/data checks only.
  No CP2K/Multiwfn/tblite execution, linked-build detection or scientific validation.
  Periodic/open-shell/non-Gamma/CELL_OPT/density/CDD/+U/refits and hybrids remain
  deferred. See [the xTB guide](input-generation.md#gfn-xtb-methods-031).

### 0.3.0 implemented non-hybrid scope

- Fifteen profiles: original five GGAs plus PADE/BP86, TPSS/revTPSS/SCAN/r2SCAN/
  MN15L/HLE17 and complete B97M-rV/BEEF-vdW. Shared semantic registry, aliases,
  CLI/menu/config/replay and additive XC/kernel provenance; basis/function IDs
  and existing first-five functional chooser positions are unchanged.
- Target 2026.2 for new profiles. Meta-GGAs/nonlocal methods: GPW Gamma
  ENERGY/ENERGY_FORCE/GEO_OPT without +U. Explicit build assertions include
  BEEF-vdW's internal Libxc PW92. No automatic PBE-potential approximation,
  q/model changes or pair-dispersion addition to nonlocal methods.
- PADE/BP header coverage audited at fixed q; complete nonlocal parameters/kernel
  filenames and supplied-file hashes recorded. Kernel source checks do not
  validate numerical kernels; runtime/grid convergence remain unverified.
- Validation: **430 tests passed, none skipped**, including 27 new synthetic
  non-hybrid methods and retained default-input regressions; compileall, CLI
  version, 126 local links/anchors across 20 Markdown files and diff checks passed.
  Read-only actual-data assembly covered all 15 water GPW profiles with checked
  basis/potential sources and nonlocal-kernel byte hashes; no native execution or
  scientific acceptance/convergence claim. See the
  [capability/dispersion matrix](input-generation.md#non-hybrid-xc-profiles-030).
- User-authorized actual-generator follow-up: **95/95 paired cases** against
  Multiwfn **2026.8.31**, covering all 15 profiles for ENERGY/ENERGY_FORCE/GEO_OPT,
  charged doublets and XYZ periodic water, plus 20 allowed D3/D3(BJ) combinations;
  **79/79 rejection checks** passed without input publication. XC/nonlocal semantics
  and selected H/O basis/potential payloads matched. Original inputs/logs, corrected
  scratch-comparator history and final summaries remain locally under
  `PRIVATE_VALIDATION_ROOT/` (ignored, not bundled).
  The executed binary is not the 2026.10.1 development source. No CP2K execution,
  scientific/convergence validation or broader element-coverage claim follows.
- At the 0.3.0 checkpoint, hybrids/HFX/ADMM/RI-HFX, UZH-PBE0, GFN-xTB,
  arbitrary mixtures, extra DFT D4 and broader
  meta-GGA task/model combinations remain future work.

### 0.2.9 implemented development scope

- Menu layout v1: compact common shortcuts, unexpanded categories 100-600,
  full IDs for category/direct access, shared semantic state/applicability/editors
  and return context. 500 is output, 600 properties; empty/future menus are hidden.
- Explicit extension-number migration, e.g. old 112 ADDED_MOS -> 341, new 112 U.
  Existing CLI/config/replay names and immutable basis registry v1 are unchanged.
- 602: shared ENERGY GPW whole/A/B density inputs and atom-map CSV; explicit
  fragment charges/spins, charge-conserving complementary partition, original
  relative order and common generated geometry/grid controls. Map magnetic seeds,
  filter per-element requests to included atoms, verify basis/potential sources.
- Exclusive staged bundle publication and optional combined JSON; no existing
  target replacement. Ordinary single-input writer policy remains unchanged.
- Generator-main 0 validates/writes directly; w reviews and confirms. Category/602
  0 returns without writing; successful generation returns without an extra pause.
- Whole-system multiplicity defaults to electron parity after charge (even 1,
  odd 2); explicit values are preserved and fragment states remain explicit.
  This is not a ground-state spin prediction.
- Shared -3/601 cube selector (0 None / 1 Electron density); CDD enables density
  output and blocks disabling it while active. 602 option 4 edits six whole/A/B
  state integers transactionally; option 2 prompts directly for atom indices.
- Automatic TUI output naming follows the source stem with -CDD.inp while CDD is
  active, .inp otherwise; explicit paths win. Default UZH runtime references use
  BASIS_MOLOPT_UZH / POTENTIAL_UZH while provenance retains resolved sources.
- [Numbering/allocation guide](menu-numbering-draft.md) distinguishes this
  implemented subset from provisional unimplemented electronic/property models
  and categories 700-1000. [Workflow guide](input-generation.md) records limitations.
- Historical 0.2.9 validation: **403 tests passed, none skipped**, including menu/workflow
  tests, migrated UI regressions and follow-up parity/cube/naming/navigation cases;
  compileall, CLI version, maintained-text/link and diff checks passed. Synthetic
  generation and PTY/CLI smoke only.
- Actual CUBE grids, CP2K native acceptance/convergence and scientific reference
  fitness remain unverified. No calculations, new dependencies, commit/push or
  publication authorized by input generation.

### 0.2.8 implementation (historical baseline)

Latest retained-version policy supersedes the historical universal grid/OT/hint
defaults below: only effective classic non-SR TZVP/TZV2P/TZV2PX emit NGRIDS 5;
all others omit it (null metadata). OT always emits PP STRICT / AE IRAC in both
legacy AE profiles; explicit overrides win. Numerical profile v4 retains native
GAPW controls. SCF wavefunction and MOTION restart backups are explicitly zero,
without disabling writing. Only generator/Multiwfn opening comments remain;
restart suggestions are metadata/review only, not enabled or emitted directives.
EPS_SCF now defaults to 1e-6 for every task, including ENERGY (previously 5e-6).
Explicit overrides still win; task-dependent EPS_DEFAULT remains unchanged.
Optimization menu 9 / --fixed-atoms adds explicit 1-based fixed-atom selections,
including ranges, with default off. Shared CLI/menu/config/replay handling writes
fractional XYZ constraints only for GEO_OPT/CELL_OPT and target 2026.2. Atom/frame/
expanded-CIF order is explicit; source changes warn without identity remapping.
Malformed/overlapping/active out-of-bounds selections fail before publication;
inactive requests remain compact and hidden. No source constraints are inherited.
CELL_OPT can move fixed fractional positions with the cell. Existing defaults,
protected-result writes and native-validation boundaries are retained.
Historical 0.2.8 validation: **346 tests passed, none skipped**, including 22 fixed-atom
methods and nine latest-policy regressions; compileall, CLI version, documentation links/text and diff checks passed.
No calculations, submissions, new dependencies, publication, commit or push in this round.

### 0.2.7 implementation (historical)

Version 0.2.7 was retained by explicit request, including the D3 filename fix; schema 0.1.0.
D3/D3(BJ) PARAMETER_FILE_NAME now uses literal whole-line serialization instead
of quoted-token output; the input-writing follow-up extends it to basis/potential
filenames. Default output is input-only, JSON is opt-in (132/--write-json).
Existing regular .inp may be atomically replaced; sources/data/symlinks, optional
JSON and all other results remain protected. This fixes
the statically identified blank-prefix path, without claiming native execution.
Historical validation: **315 tests passed, none skipped**, including 22 AE/OT tests,
five filename regressions, 17 input-writing tests and 17 restart/motion tests;
compileall, CLI version, documentation links/text and diff checks passed. All 10
local reference hashes matched in the preceding audit. Default PP physics still
keeps the old method/charge/spin/cutoffs, with an explicitly changed NGRIDS=5;
bytes differ by grid count, basis/potential filename quote removal and inactive
restart hints replacing explicit SCF_GUESS ATOMIC. The isolated-O regression
restores only those known text changes for the historical SHA-256 comparison.
Optimizations now use BFGS/LBFGS TRUST_RADIUS 0.2 angstrom (133), selectable
PDB/XYZ/EXTXYZ trajectories (-5, XYZ default), and MOTION restart backups=0
without disabling restart writing. EXTXYZ is checked only for target 2026.2;
CG hides/retains the radius but never emits it. PROJECT-based restart hints use
.wfn for Gamma, .kp otherwise. Multiwfn's explicit NGRIDS 5 branch applies only
to ibas 3/4/5; the local universal five-grid policy remains a separate user request.
No CP2K/Multiwfn execution, new dependencies, publication, commit or push.
AE choices 50-59 derive GAPW/ALL, core-inclusive electron counts, a disclosed
basis-aware pob IRAC. Numerical profile v3 leaves GAPW split tolerances and
atomic grids to CP2K defaults (no five extra lines); NGRIDS=5 is universal for
PP/AE and SR/non-SR bases. Old profile inputs are not rewritten. OT-only main-menu 110
selects IRAC/STRICT (explicit overrides win); AE-only 131 selects auto/native.
No physical-state repair or native-execution/convergence certification.
Read-only local-data checks cover 332 AE basis/nuclear-potential pairs; local
REVISION git:c92cc08 is not assumed equivalent to upstream v2026.2.
Remaining AE work includes heavy-element/ECP/relativistic protocols, mixed AE/PP,
GAPW density reconstruction/charge analysis, +U and cell/stress/k-point validation.

### Registry follow-up (historical 0.2.6)

Software 0.2.6 was explicitly retained for that round; schema was 0.1.0.
The [registry-v1 basis follow-up](basis-selection.md) adds permanent allocated
numbers, stable string settings/replay IDs, explicit legacy-position migration,
SZV non-SR, paired UZH-PBE DZVP/TZVP/TZV2P, custom pseudopotential ORB 900,
actual alias/payload/q/source checks, cross-KIND shadowing/ambiguity rejection and
per-KIND origin/version metadata. PBE0 IDs 30-32 remain unavailable: no hybrid
method template; reserved/auxiliary/all-electron families are not selectable.
The 71-element fixed-valence policy, charge/spin/U, 400/55 Ry and protected writes
are unchanged. No data yields an explicitly unverified template, not runnable
certification. Software 0.2.6 alone does not distinguish legacy and registry menus;
registry_version=1 does. Analysis/CSV contracts remain unchanged.

Current validation: **254 tests passed, none skipped**, including 38 new registry
methods; compileall, diff, CLI version and local documentation tests passed.
Actual pinned CP2K v2026.2 data were parsed read-only for **213 UZH-PBE pairs**
(3 families x 71 preset elements), with full source hashes and selected-entry/q
checks. This is real-data parsing, **not CP2K execution**. A default synthetic-O
input hash matches the earlier generator at commit 229d09d. No dependencies,
calculations, submissions, package publication, commit or push were performed.

### Initial 0.2.6 GGA/profile round (historical)

See [the changelog](../CHANGELOG.md). That round added native PBEsol/revPBE and Libxc
RPBE, TZVP/TZV2P short-range and TZV2PX MOLOPT families, and explicit element basis
overrides. Tagged v2026.2 header catalogs select actual basis files and fixed-q
potentials. Matched potentials are preferred; unmatched GTH-PBE approximations need
explicit approval. RPBE requires a user target-build Libxc assertion, not probing.
New requests are gated to target 2026.2, not runtime/scientific certification.

The scrolling grouped application menu and single numbered editor introduced in
0.2.4 remain. No alternate screen, redraw or full-screen framework is used. Applicable
fields have fixed numbers, and hidden values remain without implicit resets. Source/
frame controls stay in the header; 0 reviews/generates with confirmation, -10 returns.
Slots 124/125 retain explicit Ueff/L and collinear initial moments for target 2026.2,
including split same-element KIND labels. U values, charge/multiplicity and scientific
defaults are not inferred or changed. No U-value dictionary is implemented.
Menu 128 edits element basis overrides, 129 approves a potential approximation,
and 130 asserts Libxc availability; 129/130 follow functional applicability without
resetting values. New UCL triple-zeta SR families cover 54 current elements and lack
H/C/N/O. Mixed bases must be explicit; q values and source files are never rewritten.
Multiple libraries are checked/hashed separately. Schema 0.1.0 gets additive method,
file-identity and reference metadata; default PBE/DZVP-SR/400-55 Ry is unchanged.

Initial profile-round validation: **216 tests passed, none skipped**; compileall, diff, CLI version,
and local Markdown-link checks passed. Added 23 profile test methods cover fixed-q
family availability, XC definitions, approval/build assertions, actual potential
identities, multi-file name/hash checks, malformed API maps, combined RPBE/+U/AFM/
mixed bases, CLI replay and menu edit/clear/hidden flags. All legacy parser, export,
PTY/navigation, generation, CUBE and collision/rollback tests remain passing.
No Python dependencies were installed; no calculations, submissions or package
publication were performed. RPBE's target CP2K Libxc requirement is not detected or
installed by cp2kkit. Runtime/scientific validation remains pending.

## Recent historical validation

- **0.2.5:** 193 tests passed, none skipped. Fixed ENERGY token boundaries and
  completed ARC-4 shared format recognition, CLI-1 menu routing, ARC-1 shared
  protected export. Remaining architecture review items were explicitly deferred.
- **0.2.4:** 176 tests passed, none skipped. Added scrolling menus, optional Rich
  styling/plain fallback, conditional settings and explicit Ueff/initial magnetism.
  Rich 15.0.0 import/render was verified in the existing environment; ui declares
  rich>=13.7. No real CP2K execution/scientific certification was performed.
- **0.2.3:** 138 tests passed, none skipped. Standardized maintained documentation,
  prompts and project text in English; preserved original quotations/hashes and
  consolidated the standalone MVP into this roadmap. No scientific/default changes.
- **0.2.2:** 134 tests passed, none skipped. Application/editor/submenu text became
  English; numbering/defaults and 0.2.1 formatting stayed intact. Compileall/diff
  checks passed; CLI reported 0.2.2. CP2K was not run.
- **0.2.1:** 132 tests passed. Fixed EPS notation and eight-decimal CELL/COORD;
  generated JSON matches rounded text, originals retain precision, thresholds unchanged.
- **0.2.0:** 128 tests passed. Added package/module/README/changelog/CLI/generator
  version-consistency tests.

All earlier counts below are historical, not current test totals.
The original estimate remains 22 person-days within a 25-person-day budget.
A runnable preliminary implementation **does not equal complete production acceptance**.

## Status

| Feature | Current state | Remaining validation |
|---|---|---|
| CLI/discovery | Implemented, synthetic regression | Real naming patterns, large-file performance |
| Output parser | Common-marker subset | Actual CP2K version matrix/run types |
| Structure export | Strict text subset | Real restart/extXYZ and more legal syntax |
| Quality reports | Conservative evidence rules | Real convergence/failure text and geometry thresholds |
| CSV/JSON | Versions/units/hashes/evidence | Schema freeze and user feedback |
| Plots | Segmented energies/SCF counts | Real restart paths; residual/gradient plots if needed |
| Input generation | GPW/density cubes/CLI/TUI implemented, incomplete | Full Multiwfn generation coverage is the goal; syntax checks through 2026.2, real execution still needed |
| Cube validation/difference/profile | Streaming scalars, strict grids, subtraction and native-grid plane averages/cumulative integrals | Broader native CUBE coverage and integration/sampling error |
| Molecular frequency observation | Bounded CP2K 2026.2 table, Python/CLI/TUI and JSON/CSV | Broader native formats and evidence-based geometry association |

## Initial implementation validation record

- Python 3.12.14, Matplotlib 3.11.1; no new dependencies installed.
- 41 unittest tests passed, including plotting; no skips.
- Compileall passed for source/tests.
- Subprocess CLI checks passed: help/version/discovery, JSON/CSV, strict report,
  extXYZ, energy/SCF PNG, hashes, overwrite protection.
- CP2K was not run; values were synthetic, not calculation results.
- Wheel/editable installation was not verified. At that stage setuptools was not
  installed; build dependencies were declared and validation used PYTHONPATH=src.

## Priorities

1. Add licensed, distributable, anonymized real output/restart fixtures: normal
   single points, SCF failure/truncation, geometry success/max steps/restarts.
2. Check formats per version and build an evidence-based compatibility matrix.
3. Inspect actual TIMER/force/stress/optimization thresholds before extending parsers.
4. Extend strict restart support using real examples; do not ignore physical settings to read more files.
5. Add CI, multiple Python versions, packaging/install/release checks. The owner decides licensing.
6. Assess streaming large output files and schema compatibility.
7. Extend CP2K generation in stages toward full Multiwfn coverage, recording provenance
   and checking versions/parameter combinations.
8. Develop the parallel [Agent integration and optional MCP track](#planned-agent-integration-and-optional-mcp-support):
   start with stable contracts and a read-only local adapter, then preview/protected
   generation and deployment-specific external adapters. These are planned features,
   not existing commands or authorization to execute calculations.

## Review follow-up backlog

Recommendations remain deferred unless marked complete; no fixed dates are implied.
In 0.2.5, BUG-1, ARC-4, CLI-1 and ARC-1 are completed with regression coverage.
Keep future rounds small and independently testable; no mass renaming/refactoring.

| Review ID | Deferred work | Constraints and acceptance boundary |
|---|---|---|
| ROB-1 | Improve unsupported-hard-link diagnostics and filesystem-specific tests | Current temporary files are already beside each target; failure cleans up safely and CLI returns I/O code 2. Prefer a clear supported-filesystem error first. Do not automatically copy to final paths without separately evaluating partial visibility, ownership-aware rollback and no-overwrite semantics. |
| ARC-2 | Clarify field/navigation/editor module responsibilities | Keep public run_interactive compatibility while extracting useful shared pieces. Renaming alone is not a priority; ignored bytecode is not a tracked-source defect. Preserve all menu IDs/navigation. |
| ARC-3 | Separate generator validation/resolution, rendering and manifest assembly | Keep generate_input's public signature and one authoritative CLI/TUI implementation. A validated intermediate state should not require text/manifest construction. Preserve physics, effective settings, text hashes, determinism and exclusive writers; compare old/new outputs before migration. |
| PERF-1 | Stream large output/restart reads and discovery | Preserve full-byte SHA-256, strict UTF-8, evidence line numbers, segmentation and malformed/truncated-record handling. Discovery must scan the whole file for multiple project names, not inspect only the header. Retain read_text for full-text consumers. |
| MNT-1 | Consider smaller CubeReader header/interpretation units when needed | Preserve bounded streaming, explicit unit/meaning assertions and source identity checks. Exhaustive semantics tests should precede extraction; no inference from magnitudes/charges. |
| MNT-2 | Share only truly common numeric conversion primitives | structure_formats already reuses structure.floats. Preserve context-specific errors, integer rules, Fortran exponents, finite checks and CIF uncertainty handling; avoid a permissive universal parser. |
| MNT-3 | Revisit structured settings/models only when semantic consumers require them | Intentionally defer dataclass/settings redesign. Keep original strings/evidence and null distinct from zero; do not normalize or merge physical settings implicitly. |
| PKG-1 | Lightweight CI, optional lint/type configuration and packaging verification (completed in 0.5.0 as Stage 1 of the [0.5.x release sequence](#planned-05x-release-sequence)) | Keep unittest/compileall, standard-library core and optional Rich/plotting isolation. Add only verified links/authorship; the owner decides licensing and unresolved upstream terms remain explicit. No package release is implied. |
| TEST-1 | Expand bounded/property-style edge-case matrices incrementally | Use unittest loops/deterministic cases without new mandatory dependencies. Extend filesystem errors, parser segmentation and generator combinations; build on existing collision/race/inode-aware rollback tests rather than claiming these are absent. |
| DOC-1 | Streamline documentation during 0.5 preparation (queued as Stage 2 of the [0.5.x release sequence](#planned-05x-release-sequence)) | Make current capabilities and Quick start easy to find. Archive closed-version details from `README.md` and `docs/roadmap.md` in dedicated records; keep existing links working and preserve version provenance, validation limits and historical evidence. |

Hard-link portability is a compatibility enhancement, not evidence that current
rollback overwrites files. Refactoring is not automatically low-risk where physical
settings, provenance, or write safety are involved. No plugin/configuration engine,
mandatory UI dependency, relaxed quality rule or parallel CLI/TUI generator is planned.

## UZH protocol follow-up: modc.py reference

The original 0.2.6 planning below is retained for provenance. The registry-v1
follow-up now implements paired UZH-PBE selections, audited over all 71 current
preset elements; UZH-PBE0/hybrid templates remain unimplemented. See
[basis selection](basis-selection.md) for current scope and permanent numbers. User-provided `PRIVATE_REFERENCE_SCRIPT` was inspected read-only (SHA-256
`b37f4c2cb1b7051f6fd4d3a19cd00dbb511f9aca355e0fb936f3d033362e7dbd`),
not executed, copied, modified or committed. No redistribution authorization for
that user script is inferred. It demonstrates preserving q while selecting UZH
basis/potential libraries, but string renaming alone is not protocol verification.

Confirmed tagged v2026.2 header examples include H/C/O/Fe
TZVP-MOLOPT-PBE-GTH-q1/q4/q6/q16 and TZV2P equivalents with corresponding
POTENTIAL_UZH GTH-PBE aliases. This is representative header evidence, not complete
coverage or CP2K execution. Future protocol implementation must audit every enabled
pair and retain library identity even when aliases match an older library.

- [BASIS_MOLOPT_UZH_2026.2](https://raw.githubusercontent.com/cp2k/cp2k/v2026.2/data/BASIS_MOLOPT_UZH_2026.2),
  SHA-256 `8ca617142cc73b02e47d5806d97e91d2c3312444c411c5a093f4dfe8fb9355c4`.
- [POTENTIAL_UZH_2026.2](https://raw.githubusercontent.com/cp2k/cp2k/v2026.2/data/POTENTIAL_UZH_2026.2),
  SHA-256 `8ab49093391f67f2705679f0b3bfc5b84bbeb4003955b556ded322e9d1d6093d`.

Do not port the script's in-place overwrite default, forced EPS_SCF/cutoff resets,
order-dependent KIND rewriting or substring replacements. In particular, switching
BASIS_MOLOPT without reliably replacing GTH_POTENTIALS can mix protocols, and a
BASIS_MOLOPT prefix substitution can produce an invalid UZH_UCL filename. Quoted
paths, units, numeric exponents and basis roles require structured handling.
A future UZH feature should be an explicit paired profile in the protected generator,
not a general overwrite-based regex migration. r2SCAN and hybrids/HF/ADMM remain
separate later stages; arbitrary q changes require their own charge/spin review.

## Input generation: incomplete by design

**Goal: cover all Multiwfn CP2K input-generation functionality.** Current generation
is a GPW subset with electron/applicable spin density, not a completed full port.
The initial baseline is user-provided Multiwfn 2026.10.1 cp2kmate.f90.
Record versions/hashes/new or changed branches for subsequent references.
The goal is useful capability coverage, not line-by-line copying, preserving every
old default, or emitting target-version-unsupported keywords without checking.

### Staged extensions

1. **Defaults/behavior:** verify differences, solvers, WAVELET box shapes, low-dimensional
   vacuum, centering, cell repetition, external structures, configuration.
2. **KIND/spin/constraints:** explicit element/atom magnetic guesses and Ueff/L
   are implemented for target 2026.2. Remaining: arbitrary independent KIND/basis/
   potential controls, richer +U projectors/occupations, CDFT, atom freezing,
   cell constraints, anisotropic pressure, and actual magnetic-state validation.
3. **Methods/bases:** 0.2.6 adds PBEsol/revPBE/RPBE and explicit catalog-backed
   MOLOPT/UCL mixed bases; the registry follow-up adds UZH-PBE pairs and custom ORB.
   Version 0.3.0 adds the non-hybrid registry and complete nonlocal methods;
   0.3.1 adds the bounded GFN-xTB branch; 0.3.2 adds the first three direct-HFX hybrids;
   initial GAPW/all-electron bases were added in 0.2.7. Remaining: broader meta-GGA
   model/task support, native/scientific UZH validation, UZH-PBE0,
   broader HFX/ADMM/RI-HFX combinations beyond the implemented 0.3.2-0.3.6 subsets, additional auxiliary and all-electron bases/families/
   q policies, correlated wavefunctions, semiempirical/force fields and SCF options.
4. **Tasks:** Retain bounded molecular vibrational input generation and separate
   result observation. Broader vibrational support (including Raman/phonons),
   MD, dimer TS, BAND/NEB, NMR, polarizability, BSSE, real-time electrons, PIMD,
   XAS and appropriate TDDFT remain separate candidates.
5. **Environment/outputs:** SCCS, fields, surface dipole correction, trajectory/restart
   printing, cube/Molden, charges, orbitals/matrices, cutoff/k-point convergence templates.

### Acceptance and provenance

- Track upstream options/branches as implemented, partial, missing, or version-inapplicable.
- Register source/version/file/subroutine/hash, usage/differences/citations/permission
  for each module in [provenance](../third_party/multiwfn/PROVENANCE.md).
- Diagnose incompatible combinations without silently repairing physics.
- Add synthetic tests, representative input comparisons, and authorized actual execution
  per stage. Syntax acceptance is not scientific appropriateness.
- Preserve complete input/settings/units/source/protection. Never run/submit automatically.
- Full coverage is a goal, not completion, extra permission, or certification.
  Check terms and licenses before publication/relicensing/paid distribution.

### Initial GPW subset validation

See [input-generation scope](input-generation.md). Added generation without changing
analysis. Tests covered defaults/tasks/section balance/geometry/PBC/spin/electrons/
dispersion/SCF/k-points/local data headers/hashes/CLI/protection.

- 58 tests passed (41 previous + 17 generator tests), none skipped.
- Compileall/diff checks passed.
- Subprocess checks covered all four tasks, JSON/input hashes/citations, collision refusal, help.
- No new dependencies or CP2K execution; synthetic numbers were not scientific results.
- Terms/provenance/papers recorded in [notices](../THIRD_PARTY_NOTICES.md), not evidence
  of separate permission or settled relicensing boundaries.

Actual CP2K syntax execution and system-specific convergence remain necessary.

## Completed stage: density cubes and subtraction

- Added electron/applicable UKS spin switches, three-direction STRIDE, final-step policy.
- Syntax checks through **2026.2**, default target 2026.2; tagged definitions inspected
  for 2024.1/2/3, 2025.1/2, 2026.1/2, without whole-program certification.
- Added bounded streaming cube-check/cube-diff, unit/meaning evidence, nonorthogonal
  integrals, normalized-grid tolerance, multiple fragments, staged exclusive publication/rollback.
- Unknown scalars are not electron counts; atom fields do not imply valence counts;
  electron/spin differences remain separate and integrals are not fragment net transfer.
- Scope excludes Bader/interpolation/registration/plane averaging/DOS/bands/submission.
  Plane averaging awaits an explicit separate request.
- Retained 58 tests and added independent hand-derived density/cube cases:
  **92 passed**, no skips; compile/diff/local-link checks passed.
- Subprocess checks covered four task outputs, AB/A/B check/subtract/reread, hashes,
  protection/help. Streaming smoke: 120000 constant samples (~2.78 MB), Python
  tracemalloc peak ~11.4 KB for that case only, not a general performance guarantee.
- No new dependencies or CP2K installation/execution. No usable real cubes in tests/
  authorized test-workspace at implementation time; no real-cube regression.
  Official source checks and synthetic evidence remain distinct.
- Details in [cube guide](cube.md)/[schema](schema.md); Multiwfn references recorded.

## Completed stage: input editor

- Retained parameter CLI; added --tui/--interactive, seeded by arguments.
  Bare generation in a terminal can open the editor; non-TTY scripts stay noninteractive.
- Standard-library editor covers all InputSettings with grouped revisits, units,
  complete previews, quoted replay commands, default-no confirmation.
- Local range/type vs shared scientific validation; invalid drafts remain editable
  without automatic charge/spin/SCF/PBC/k-point changes.
- Existing writer/manifest/schema/protection reused; no shell/CP2K/Multiwfn execution.
  UI references registered separately, not a full upstream-menu port.
- Added 19 tests: **111 passed**, none skipped. Covered mode equivalence, seeds/edits,
  previews/cancel, conflicts/manual fixes, collisions, EOF/Ctrl-C, non-TTY refusal,
  actual POSIX PTY subprocess sessions. Compile/diff/link checks passed.
- No new dependencies or actual CP2K certification.

## Completed stage: application menu and structure formats

- Bare/path invocations open the application menu; select current-directory files
  or paths. Generate/cancel returns to it. Batch commands retained.
- Strict standard-library GJF/COM, CIF (explicit symmetry/P1), VASP5 POSCAR/CONTCAR;
  reject occupancy/disorder/incomplete/unsupported data. Record constraints/source
  without inheriting calculation settings.
- PROJECT from filename; 400/55 Ry; OT 25/20, diag 128; automatic smearing empty
  orbitals max(30,NINT(natoms/2)), override allowed; explicit UKS spin values.
- Pressure only CELL_OPT, padding only NONE, OT hides/rejects smearing/nonzero empty orbitals.
- **125 tests passed**, none skipped; compile/diff passed. Real POSIX PTY smoke:
  load CIF -> generate -> application menu -> exit.
- No new dependencies or CP2K/Multiwfn runs; no convergence/runtime certification.
  Format restrictions/provenance updated.

Deferred Bader/multi-directory/NEB-DOS post-processing/submission remain outside scope.
BAND/NEB goals above concern input generation only, not post-processing/submission systems.

## Original MVP planning baseline

This historical section replaces the retired standalone early-development document;
it is not the current feature list. Goal: connect result reading and traceable analysis.
Weights were user value 40, frequency 20, foundations/enabling value 15, ease 25.
Six selected modules totaled 22 person-days against 25 budgeted. Estimates excluded
learning/waiting/review; prerequisite closure was complete.

| Feature | Priority | Difficulty | Days | Prerequisite |
|---|---:|---:|---:|---|
| CLI/project discovery | 87 | 2/5 | 3 | None |
| Output parser | 90 | 3/5 | 6 | CLI/discovery |
| Structure/cell export | 92 | 2/5 | 4 | CLI/discovery |
| Convergence/quality | 92 | 2/5 | 3 | Parser |
| CSV/JSON/provenance | 87 | 2/5 | 3 | Parser |
| Energy/convergence plots | 77 | 2/5 | 3 | Parser and exports |

Original acceptance/dependencies:
- CLI: deterministic valid/missing/multiple-project handling, help/exit codes; Python/filesystem.
- Parser: normal/truncated/unconverged regression, units/source/defined compatibility;
  Python and actual CP2K output examples.
- Structures: matching counts/coordinates/cells, explicit unknown XYZ PBC, no silent
  cell loss; restart/XYZ and optional ASE were initial candidates (ASE is not required now).
- Quality: separate electronic/geometry assessment, no success for unfinished jobs,
  evidence links; rules/parser.
- Exports: versioned schema, units, missing vs zero, deterministic repeated results;
  standard library.
- Plots: explicit axes/units, correct restart/reset handling, matching exported data;
  Matplotlib.

Initially deferred: multi-directory summaries, cube checks, Multiwfn batches/logs,
Bader/transfer, density differences, plane averages/cumulative integrals, PDOS,
bands, adsorption/reaction tables, AIMD thermodynamics/trajectories, RDF/MSD/coordination,
orbital/real-space entry points, analysis input fragments, reproducible reports.
Some later additions are documented above; the original deferral is not current status.

Original boundaries: independent CP2K/Multiwfn installations, evidence-based version
claims, units/settings/source on every result, no invalid data promoted to science,
physicochemical judgment not replaced by automation, read-only analysis/no auto-submission.
