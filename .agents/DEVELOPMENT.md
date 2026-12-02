# cp2kkit development rules

You are the coding assistant for this project. Use English for development by default:
documentation headings and prose, prompts, code comments/docstrings, identifiers,
user-facing messages, commit messages, and development reports. Follow an explicit
user request for another communication language. Preserve original third-party
quotations, citations, scientific keywords, file paths, and user data verbatim.
Distinguish verified facts, unverified items, and planned work. Read the relevant
implementation before changing it; do not guess interfaces, scientific keywords, or formats.

## 1. Starting a task

Read the materials relevant to the task:

- [README](../README.md) and [project configuration](../pyproject.toml).
- [Architecture](../docs/architecture.md) and [roadmap](../docs/roadmap.md).
- [Public contracts](../docs/contracts.md) and [schema](../docs/schema.md) for consumer interfaces/data exchange; [input generation](../docs/input-generation.md)
  for input generation; [menu numbering/allocation](../docs/menu-numbering-draft.md)
  for implemented routing/migration and separately labeled future reservations.
- [Third-party notices](../THIRD_PARTY_NOTICES.md), [Multiwfn terms](../third_party/multiwfn/TERMS.md),
  and [provenance](../third_party/multiwfn/PROVENANCE.md) for third-party references.
- Git status, relevant source, tests, and fixture provenance; identify existing user changes.

The [archived original MVP baseline](../docs/history/roadmap-0.2-0.4.md#original-mvp-planning-baseline)
and active [input-generation requirements](../docs/roadmap.md#input-generation-incomplete-by-design)
are preserved separately. The current generator is an incomplete GPW/GAPW subset.
Full coverage of Multiwfn's CP2K input generator is a long-term goal, not a completed
port or evidence of validation with the actual software.

### Focused source and log reading

- Locate relevant definitions and evidence first with
  `rg -n 'def |class |CP2K|keyword' <paths>` or a targeted `grep -n`.
  Read only the relevant ranges with `sed -n 'a,bp' <path>`, then read the
  complete target function once it is identified for modification.
- Track file paths and line ranges already inspected during the session. Do not
  reread an entire file for a local change; inspect the changed range and any
  newly relevant callers or dependencies. Refresh line locations after edits.
- Redirect all test and authorized CP2K run output (stdout and stderr) to log
  files. Inspect with `tail -n 80 <log>` and
  `grep -nE 'FAILED|ERROR|ABORT|converged|Total energy' <log>`, then read targeted
  ranges as needed. Never read an entire `.out` file. These filters are navigation
  aids, not proof of success; retain exit status and check the actual termination
  and convergence evidence. Logging does not authorize a CP2K run.
- Use new log paths outside tracked files; never overwrite existing calculation
  outputs or logs merely to capture a development check.

### Focused CP2K reference retrieval

- When the authoritative URL is known, fetch it directly: use keyword paths on
  `manual.cp2k.org` and the relevant source file or issue on
  `github.com/cp2k/cp2k`. Match the target CP2K version rather than assuming trunk
  documents the installed release.
- Search only when the page location or keyword spelling is uncertain, subject
  to mandatory tool instructions for current information. Set `resultsPerQuery`
  to 5 when the search tool supports it; do not pass unsupported parameters.
- Every `web_fetch` call must explicitly set `maxChars` to 8000–12000. For long
  manual pages, retrieve the opening portion to locate relevant content, then
  retrieve targeted sections with range-capable tools where available; do not
  repeatedly fetch the whole page or assume an unsupported offset parameter.
- Use `batch_web_fetch` only after identifying 2–3 directly relevant URLs, with
  an explicit 8000–12000 character limit per page. Do not fetch speculative
  backup pages.

### Session boundaries

- At the end of a development stage, summarize changes, checks, limitations,
  and next steps, then use `/compact` or start a new session before continuing
  another long tool chain. If session controls are user-only, ask the user to
  compact or start a new session; do not claim to have executed them.

## 2. Code and interfaces

- Python >= 3.10, conventional `src/` layout. The core uses the standard library;
  plotting and Rich presentation dependencies are optional.
- Prefer small targeted changes; do not refactor unrelated code, add unnecessary
  dependencies, or create duplicate parsers.
- Reuse `Structure`, `InputSettings`, existing readers/writers, and domain exceptions.
  Check their actual definitions first.
- CLI handles arguments and dispatch only. Parsing, quality assessment, structures,
  input generation, and exports remain separate.
- Preserve exit codes: 0 complete; 2 usage/I/O; 3 ambiguity; 4 parse;
  5 output collision; 6 missing optional dependency; 7 strict quality not passed.
- Update tests and relevant documentation for CLI/API/data-contract changes.
  After each feature round, update the software version and documentation once,
  following the [version/documentation prompt](prompts/update-version-docs.md).
  Use A.B.C: A changes only by the user's explicit decision; features increment B
  and reset C; fixes increment C without changing A/B. Explicit user versions take priority.
  Software and data-schema versions are independent; do not bump the schema merely
  because the software version changed.
- Use the configured Python environment. Check installed/declared dependencies before
  installing only necessary missing packages; do not upgrade unrelated packages.

### Public contract completion gate

- For every externally visible feature/fix, assess public API/CLI/config/replay,
  output meanings/defaults/units, errors and filesystem effects against the
  [contract index](../docs/contracts.md). Follow the
  [contract-maintenance prompt](prompts/maintain-contract.md) when applicable.
- Update the smallest relevant existing contract/schema section and executable
  examples/tests; create a new contract only for a useful distinct boundary.
  Internal-only changes may need no contract edit. Do not invent runtime APIs,
  add a contract framework or duplicate scientific validation to fill a template.
- Document absence/null/zero/false, normalized-versus-requested values, origins,
  provenance, validation limits and compatibility/migration. Output tolerance
  does not imply unknown input keys are accepted. Evaluate software/schema
  versions independently; do not change a schema solely for an additive feature.
- Test public success/error behavior, applicable API/CLI/config/replay parity,
  units/provenance and source/file protection using small independent fixtures.
  Consumer mappings and private persistence stay downstream; no consumer repo,
  credentials or actual scientific execution is a contract-test dependency.
- Completion reporting must state contract impact (or why none), actual checks
  and remaining gaps. Public interface work is not complete on implementation
  alone, and producer tests do not certify a consumer adapter or scientific result.

## 3. Non-destructive operation and evidence

- Analysis is read-only; generation creates new files only and never submits or runs CP2K.
- Do not overwrite/delete sources, data libraries, restart files, outputs,
  wavefunctions, cubes, checkpoints, or other expensive results. Explicit 0.2.7
  permission: ordinary single-input generation alone may replace a regular .inp
  target (not a source/data file or symlink), using staged publication. JSON is
  opt-in and exclusive. 0.2.9 density bundles require entirely new inputs/maps/JSON;
  reuse exclusive staged publication and roll back only owned inodes, without a
  crash-atomic multi-file transaction claim.
- Reuse `io.new_file` for exclusive outputs; preserve the shared generator's
  narrowly scoped staged .inp writer. Test collisions
  and rollback for multi-file outputs.
- Do not silently select ambiguous projects or concatenate restarts.
  Sort candidates deterministically; do not guess from modification time.
- Unknown values use null/empty fields, not zero. Preserve actual zero values.
- Record paths, original text/line numbers or source hashes, units, and parameters.
  Keep outputs deterministic and avoid unnecessary timestamps.
- Diagnose partial/truncated files, non-finite values, damaged formats, and unsupported
  syntax explicitly; do not silently skip important evidence.
- Do not commit scientific binaries, large outputs, or sensitive data.
- Before commit/push, inspect the staged contents and commit identity for private
  account/host paths, job identities, execution timestamps, credentials and local
  installation diagnostics. Keep machine-specific problems, cluster job records
  and installation diagnostics in the Git-ignored `/local-notes/` directory or
  outside the repository, not in maintained documentation or changelogs. Keep
  raw evidence local; use explicit public aliases or synthetic status fixtures
  without relabeling private failures as success.

## 4. Scientific settings and validation boundaries

- Check target CP2K version, keywords/nesting/units, method/basis/potential, dispersion,
  spin/charge, periodicity, magnetic state, k-points/SCF, and combinations.
  State important limitations.
- Plain XYZ has unknown periodicity, not NONE. Reading a restart structure does not
  inherit its calculation settings.
- Elements, KIND labels, and magnetic moments have different meanings; do not merge
  or discard them without explanation.
- Do not silently change periodicity, magnetism, constraints, or other physical models
  merely to make generation succeed.
- Coordinates/cells are standardized to angstrom; energies remain hartree.
  Give other parameters explicit units.
- Generation, balanced sections, round-trip reading, syntax acceptance, actual
  convergence, and scientifically correct results are distinct validation levels.
- Synthetic fixtures are not calculations; their version strings do not certify CP2K support.
- Missing completion/convergence evidence cannot become passed. Normal termination
  or a single energy value is not proof of complete convergence.
- 0.2.9 menu layout v1 uses compact shortcuts plus unexpanded category entrances,
  full IDs for category/direct access, shared applicability and semantic editors.
  Category/602 0 returns without writing. Generator-main 0 validates/publishes
  directly; w reviews and requires explicit y/yes confirmation. Successful generation
  returns immediately, without an extra Enter prompt. Basis registry v1 and atom
  indices remain independent namespaces;
  old 100+ function numbers require explicit migration, never ambiguous aliases.
- Whole-system multiplicity auto resolves from selected PP/AE electron counts
  minus charge: even -> 1, odd -> 2. Preserve explicit values; parity is not a
  ground-state spin prediction. Fragment states remain explicit. TUI -3/601 is
  the shared selector (0.4.1: 0 clears all CUBE requests/stride/count overrides,
  1 enables density, 2/3 toggle potential/orbitals without clearing other channels;
  UKS density also prints spin density);
  CDD enables density output and prevents disabling it until CDD is off.
- Default UZH runtime references use BASIS_MOLOPT_UZH / POTENTIAL_UZH; keep
  resolved source paths/hashes separate in provenance and record emitted_data_files.
  Explicit file overrides win; generic aliases must resolve to the intended data.
- 602 density inputs: ENERGY/GPW, complementary nonempty fragments, explicit
  charges/multiplicities and charge conservation/parity. Resolve whole geometry
  once, preserve subsets/cell/PBC, map magnetic seeds explicitly and record CSV
  indices. No ghosts, separate centering, spin inference or automatic execution.
  Lock the whole-system NGRIDS policy across components; actual CUBE grids and
  reference-state fitness still need independent checks before subtraction.
  Local state option 4 updates six integers (whole/A/B charge/multiplicity) together;
  invalid input must not partially update them. Automatic output uses -CDD.inp
  while enabled, follows source changes, and never replaces an explicit path.
- Fixed atoms: menu 9 / `--fixed-atoms` uses explicit 1-based indices/ranges,
  default off; no source inheritance or identity remapping. Bounds precede
  active expansion; fractional XYZ is not Cartesian pinning during CELL_OPT.
  Hidden requests are retained but not emitted outside supported optimization
  tasks or the [periodic surface partial-Hessian vibration workflow](../docs/vibration-contract.md)
  added in 0.4.7.
- Retained 0.2.8 policy: only classic non-SR TZVP/TZV2P/TZV2PX emit NGRIDS 5;
  otherwise omit it (metadata null). OT always explicitly emits PP STRICT / AE
  IRAC, including legacy auto/native names; manual overrides win. SCF and MOTION
  restart BACKUP_COPIES 0 does not disable writing. Keep only generator/Multiwfn
  header comments; restart suggestions are metadata/review only, never uncommented
  into active input. No permission to touch existing wavefunctions is implied.
  BFGS/LBFGS TRUST_RADIUS 0.2 angstrom and XYZ position trajectories are retained.
- 0.3.0 non-hybrid XC registry has 15 profiles; preserve the original five chooser
  positions and immutable basis/function IDs. New profiles target 2026.2.
  RPBE, meta-GGAs and BEEFVDW require explicit Libxc assertions (BEEFVDW's native
  shortcut needs Libxc PW92). Initial meta-GGA/nonlocal scope: GPW Gamma
  ENERGY/ENERGY_FORCE/GEO_OPT without +U. Required B97M-rV rVV10 b/C=6.0/0.01
  and BEEF-vdW LMKLL are intrinsic, not extra pair dispersion; none retains them.
  Kernel byte/hash checks do not validate numerical kernels. Keep kernel sources
  protected and consistent across CDD components; never invent potential tags/q.
- 0.3.1 xTB is a separate method branch: chooser 30 GFN1 / 31 GFN0 / 32 GFN2
  matches Multiwfn; existing DFT chooser positions and basis IDs stay unchanged.
  140 model / 141 tblite assertion / 142 ACCURACY (2026.2 only). GFN1 targets
  checked releases 2024.2-2026.2; GFN0 starts at 2025.1, GFN2/tblite at 2025.2.
  Never pretend unavailable upstream backends work. Keep H-Rn, isolated Gamma
  closed-shell ENERGY/ENERGY_FORCE/GEO_OPT. Use model reference
  occupations, intrinsic dispersion and pinned native parameter bytes; no GTH q,
  XC/grid/Poisson or density/CDD reuse. GFN0 is non-SCC; GFN1 and target-2026.2
  GFN2 OT use FULL_SINGLE_INVERSE and EPS_SCF. GFN2 OT is conservatively blocked
  on legacy 2025.2/2026.1 by generator policy, not installed-build certification.
  Require explicit diag (320/--scf diag), never silently
  change the solver or treat a target version as a binary upgrade. Legacy
  GFN2 uses TBLITE T without new backend/mixer/accuracy keywords; 2026.2 native
  SCC with diag uses ACCURACY, while OT uses it for numerical setup only.
  Fixed-atom references/data filenames/hashes are target-specific for xTB;
  EXTXYZ starts at 2026.1. GFN2 requires an explicit tblite build assertion.
  Hidden incompatible DFT requests fail until
  explicitly reset. Source checks/build assertions never establish native validation.
- 0.3.2 adds PBE0/HSE06/B3LYP direct-four-center HFX for target 2026.2,
  GPW classic MOLOPT/UCL Gamma NONE/XYZ ENERGY/ENERGY_FORCE/GEO_OPT, RKS/UKS,
  OT/diag without +U or smearing. Preserve original DFT chooser 1-15 and xTB
  30-32; append local hybrid choices 16-18. Menu 120 edits HF screening/memory/
  periodic-global radius. PBE0/HSE06 fraction=0.25, B3LYP=0.20 with explicit
  VWN3; HSE06 XC/HF omega=0.11 bohr^-1. Isolated globals use full Coulomb;
  periodic globals use truncated Coulomb bounded by half emitted-cell face
  spacing (auto min(6 angstrom, face spacing/2.01)). No silent radius clipping,
  PBC/model/solver changes, ADMM/RI-HFX or UZH-PBE0 enablement. HFX memory is
  MiB per MPI process, not total job memory. Keep SCREEN_ON_INITIAL_P F;
  require/protect/hash t_c_g.dat when a data directory is supplied for TRUNCATED.
  Nondefault hidden HF controls fail on pure DFT/xTB until reset.
- 0.3.3 appends hybrid chooser 19 BHandHLYP / 20 M06-2X / 21 PBEh.
  Preserve the bounded 0.3.2 direct-HFX scope. The two fixed Libxc hybrids
  require an explicit build assertion; do not double-scale semilocal mixing.
  M06-2X is tau-dependent, allows D3 with reference M062X, not D3(BJ).
  PBEh requires explicit dimensionless pbeh_fraction in (0,1], no default;
  derive XC/HF/metadata together, reject retained fractions on other methods.
  Use PBE for zero HF. BHandHLYP/PBEh allow no extra dispersion pending audit.
  All three use the upstream default GTH-PBE family, preserving approximation
  metadata/fixed q and actual matched-entry preference. No full-parity claim.
- 0.3.4 adds explicit PBE0/HSE06 ADMM only, retaining existing hybrid gates.
  Menu 122 controls BASIS_PROJECTION, purification auto/MO_DIAG/NONE; auto
  means MO_DIAG for OT and NONE for diag. Explicit MO_DIAG with diag fails.
  Exchange scaling NONE and operator-consistent DEFAULT correction preserve
  HFX fraction/omega/radius. Independent AUX_FIT registry at 223 uses immutable
  200-203 / admm-dz, admm-dzp (default), admm-tzp, admm-tz2p. CLI/config use IDs,
  never numeric ORB migration. Require actual ORB/AUX libraries, selected payload/
  q checks and alias checks across the full emitted union; hash/protect every
  emitted auxiliary source. Split KINDs and CDD preserve per-element aux_fit
  and global ADMM identity. Nondefault inactive requests fail until reset.
  No RI-HFX, UZH-PBE0, GAPW, custom/per-element auxiliary names or other-hybrid
  ADMM is implied. Source/data checks are not native/scientific validation.
- 0.3.5 adds explicit PBE0/HSE06 Gamma RI-HFX at 121 for target 2026.2,
  retaining existing hybrid task/model/spin/solver gates. Require checked actual
  ORB files; emit AUTO_BASIS RI_HFX (SMALL/MEDIUM/LARGE/HUGE, MEDIUM default)
  and SORT_BASIS EXP. No manual RI basis, AUX_FIT/RI_AUX substitution or new
  basis numbers. RI_METRIC HFX inherits the existing exchange operator/omega/
  radius by default; optional RI_METRIC TRUNCATED requires an explicit independent
  finite positive angstrom radius, strictly below half emitted-cell face spacing
  for XYZ. No automatic Multiwfn-matching RI radius. All RI modes resolve/protect
  T_C_G_DATA for initialization, even with non-truncated exchange. Thresholds in
  review/metadata use full paths and distinguish explicit, source-derived and
  native-default expectations, never runtime observations. RI_FLAVOR RHO.
  EPS_FILTER defaults 1e-9, MEMORY_CUT 3 is batching,
  not a memory cap. Reject RI+ADMM, other-hybrid RI, retained inactive
  nondefault RI controls and nondefault direct-only hf_memory with RI.
  Do not emit HF/MEMORY under RI; effective direct-resource metadata is null.
  CLI/TUI/config/replay and CDD use the same effective HFX identity. The hybrid
  acceleration matrix describes generator policy, not native/build validation.
- 0.3.5 returned-run hardening: automatic hybrid basis/potential files may use
  short runtime names only when they resolve to the checked source under the
  selected data root; explicit overrides retain paths and absolute source/hash
  protection. T_C_G_DATA always uses t_c_g.dat (char_t length limit). Hybrid
  ENERGY_FORCE explicitly enables FORCE_EVAL/PRINT/FORCES ON to stdout in
  hartree/bohr, keeping global LOW verbosity. Periodic HSE06 preflight uses the
  documented erfc(omega*r)/r=EPS_SCHWARZ range estimate and rounded-cell face
  spacing; label it source-derived, not runtime-observed. RI can extend that
  range independently. Never resize cells or relax screening to hide warnings.
  Returned SCF convergence/PROGRAM ENDED with stderr SIGSEGV is not a clean
  exit or release acceptance. Keep RI experimental; preserve physical defaults,
  existing results and submission identities. These documented output fixes
  supersede the earlier default-text preservation for affected hybrid inputs.
- The user-assigned 0.4.0 density stage supersedes the former 0.3.6 version
  freeze; retain all bounded hybrid combinations/defaults below unchanged.
  cube-planar uses native grid-index planes, perpendicular spacings, explicit
  angstrom/electron units, full-voxel quadrature and exclusive CSV/JSON. It is
  not a charge-partition method. Surface examples prepare only; execution still
  requires explicit authorization, and late SIGSEGV/failed scheduler exits
  cannot be accepted based on SCF convergence or PROGRAM ENDED alone.
  0.3.6 supersedes the earlier RI+ADMM rejection only for target 2026.2,
  PBE0 classic GPW Gamma NONE closed-shell RKS OT ENERGY / RI_METRIC HFX,
  without explicit magnetism or CDD. Reuse checked AUX_FIT records as the RI
  parent; preserve ordinary BASIS_PROJECTION, purification, scaling NONE and
  DEFAULT correction by default. Stage 2 explicitly adds admm_variant=ADMMS,
  bounded to isolated PBE0 classic GPW Gamma RKS OT ENERGY without magnetism/CDD,
  with or without RI (HFX metric only). Resolve charge-constrained projection,
  NONE purification and MERLOT scaling with DEFAULT correction; reject retained
  MO_DIAG, never override it or infer ADMMS from RI. No other scope expansion. Independent
  modes, source protections and schema 0.1.0 remain unchanged.
- 0.4.1 new potential/orbital CUBEs are opt-in target-2026.2 GPW Gamma only.
  Native V_HARTREE_CUBE has opposite sign to physical ESP; never silently flip it.
  MO_CUBES emits signed amplitudes, per-spin NHOMO/NLUMO >=0 (not both zero),
  default 1/1; no all-orbital -1 or smearing frontier definition. Reject empty
  occupied spin channels/too many occupied requests. OT keeps ADDED_MOS=0 and
  uses native post-SCF virtual eigensolver work; diag requires explicit sufficient
  added_mos. Never infer virtual convergence from SCF convergence. Nondefault
  inactive counts fail until reset. New menu IDs 607/608/609/610 and shared 605
  keep CLI/config/replay/CDD identity and existing hybrid scope/protections.
- Do not start expensive calculations. Actual CP2K validation requires explicit
  authorization and a new run directory.
- For failed-job diagnosis, load `qchem-error-diagnosis`, collect software/version
  and actual failure evidence, then propose changes with reasons.

## 5. Multiwfn references and authorization

- Identify the upstream version/file/subroutine and hash; deployment must not require
  an adjacent source directory.
- Describe reference ideas, parameter tables, rewrites, or direct ports honestly.
  Do not claim unverified clean-room development.
- Multiwfn has custom terms, not MIT/BSD/GPL. Free access, public source, a Python
  rewrite, or citations do not automatically authorize arbitrary relicensing or paid distribution.
- Update `third_party/multiwfn/PROVENANCE.md` for each referenced feature: actual
  source, usage, differences, citations, authorization, and validation boundaries.
  Unknown permission must not be recorded as granted.
- Preserve copyright notices and required papers. Check other authors' code separately.
- Do not assign a project/third-party license without authorization. Record extra
  permission only within the evidenced scope.
- Detailed comparisons belong in the conversation by default. Do not create long
  comparison documents or temporary reports unless requested.

## 6. Testing and delivery

From the project root, run relevant tests first, then regression. Use the
selected, verified Python interpreter (shown below as `$PYTHON`) and redirect
output to fresh logs, for example:

```bash
check_logs=$(mktemp -d "${TMPDIR:-/tmp}/cp2kkit-checks.XXXXXX")
PYTHONPATH=src "$PYTHON" -m unittest discover -s tests -v >"$check_logs/unittest.log" 2>&1
test_status=$?
tail -n 80 "$check_logs/unittest.log"
grep -nE 'FAILED|ERROR|ABORT|converged|Total energy' "$check_logs/unittest.log"
printf 'unittest exit status: %s\n' "$test_status"
PYTHONPATH=src "$PYTHON" -m compileall -q src tests >"$check_logs/compileall.log" 2>&1
compile_status=$?
tail -n 80 "$check_logs/compileall.log"
printf 'compileall exit status: %s\n' "$compile_status"
git diff --check
```

Set `$PYTHON` to the selected interpreter's absolute path before using this
example. Apply the same log capture to focused tests. A grep with no matches
is not a test failure or a success verdict; report each check's own exit status.

Cover normal, boundary, invalid-combination, damaged-input, provenance/unit,
determinism, and overwrite-protection cases. Add CLI subprocess smoke tests where
needed. Tests must not run quantum-chemistry calculations or alter user results.
Keep maintained text in English and check documentation links after translation.

Report implementation scope, file paths, checks actually run/passed/skipped,
remaining limitations, and unverified items in English unless the user explicitly
requests another language. Do not reuse old test counts as current results.
Commit/push only when explicitly requested. Never force-push, reset, or rewrite
history automatically; preserve existing user changes.
