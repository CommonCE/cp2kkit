# Changelog

Software and data-schema versions are maintained independently.
This file records actual implementation changes, not publication to a package
repository or certification with actual CP2K calculations.

Versions use **A.B.C**: A is decided manually by the user; features increment B
and reset C; fixes increment C with A/B unchanged. A mixed feature/fix round
increments B once. Explicit user version requests take priority.

## 0.6.1

- **Pre-wave hygiene (`agent.py` split):** Decompose `src/cp2kkit/agent.py`
  (2,143 lines) into focused internal modules (`_agent_common.py`,
  `_agent_schemas.py`, `_agent_analysis.py`, `_agent_input.py`) behind a thin
  facade preserving all public exports, dynamic `MAX_*` budget patching, and
  existing tests.
- **SCF usability and restart controls (`scf_settings.py`, `restart_settings.py`):**
  - Add explicit `EPS_DEFAULT` (CLI `--eps-default`, TUI `304`), OT `OUTER_SCF`
    toggle (`--outer-scf`/`--no-outer-scf`, TUI `323`), diagonalization density
    mixing (`DIRECT_P_MIXING`, `BROYDEN_MIXING`, `PULAY_MIXING`,
    `NEW_PULAY_MIXING` with `QK`/`QKAPPA`/`QM` for target `2026.2`, and
    `KERKER_MIXING`, TUI `330`/`331`), and smearing distributions
    (`FERMI_DIRAC` [K], plus `GAUSSIAN`, `METHFESSEL_PAXTON`, and
    `MARZARI_VANDERBILT` with `SIGMA [eV]` for target `2026.2`, TUI `340`/shortcut `6`).
  - Add independent WFN and MOTION restart write toggles (`--wfn-restart-write`/
    `--no-wfn-restart-write`, `--motion-restart-write`/`--no-motion-restart-write`),
    backup copy counts, and explicit `SCF_GUESS` + `WFN_RESTART_FILE_NAME`
    (`--scf-guess`, `--wfn-restart-file`, TUI `520`–`524`) without opening or
    touching restart files on disk. Default `0.6.0` outputs remain byte-identical.
- **Atomic population input generation and charge-table parsing (`population.py`,
  `population_results.py`):**
  - Add opt-in DFT population print controls under `FORCE_EVAL/DFT/PRINT` for
    Mulliken, Lowdin, Hirshfeld (`SELF_CONSISTENT`, `SHAPE_FUNCTION`,
    `REFERENCE_CHARGE`), and LibVori Voronoi (`VORONOI_RADII`, gated by explicit
    `--libvori-available` user build assertion, never probed; TUI `630`), while
    documenting CP2K `SELF_CONSISTENT` (full-shape scaling vs Bultinck
    Hirshfeld-I) and omitted molecular RESP caveats explicitly.
  - Add read-only `cp2kkit populations` CLI subcommand, TUI `5 / 5`, and
    `population_results.parse_population` / `parse_population_text` supporting
    RKS and UKS Mulliken, Lowdin, and Hirshfeld tables from `.out`/`.log`
    (preserving CP2K UKS Hirshfeld `Spin moment` before `Net charge`) as well as
    LibVori `.voronoi` frame tables, with exclusive JSON/CSV export.
- **Built-in pure-Python thermochemistry and IR broadening/plotting
  (`thermo_builtin.py`, `ir_spectrum.py`, `vibration_results.py`):**
  - Implement pure-stdlib RRHO and quasi-harmonic (`grimme` free-rotor entropy
    damping and `truhlar` low-frequency entropy floor) thermochemistry for both
    `ideal-gas` and `vibrational-only` models, reusing all CP2K strict
    reference, periodicity, smearing, and active-atom validation gates.
  - Update `cp2kkit thermochemistry` to default to `--backend builtin` when
    `--shermo` is omitted while keeping `--shermo` / `--backend shermo` and
    `shermo-read` 100% backward-compatible; add TUI `7 / t` alongside `7 / s`.
  - Extend `vibration_results.py` to parse CP2K `VIB|IR int (KM/Mole)` rows
    (distinguishing unprinted `None` from explicit `0.0`) and add
    `cp2kkit ir-spectrum` (plus TUI `7 / i`) for Lorentzian/Gaussian broadening
    to exclusive CSV + schema `0.1.0` JSON and optional Matplotlib PNG (exit `6`
    when Matplotlib is absent).
- **MCP tool contract `1.2.0` (`agent.py`, `_agent_schemas.py`,
  `_agent_analysis.py`, `agent_workspace.py`):**
  - Extend `cp2kkit-mcp` (backward-compatible minor bump from `1.1.0`) with two
    curated read-only aggregate tools: `cp2kkit_parse_populations` and
    `cp2kkit_compute_thermochemistry` (9 read-only tools by default; 10 with
    `--allow-publish`), plus Phase 1/2 settings fields in `cp2kkit_preview_input`
    and `cp2kkit_publish_input`.
- **Real CP2K `2026.2` format evidence (`tests/fixtures/cp2k-2026.2-real/`):**
  - Add anonymized, provenance-tracked CP2K `2026.2` (`git:c92cc08`) fixtures
    closing the `CELL_OPT` gap (`si2_cell_opt_passed.out`,
    `si2_cell_opt_maxstep.out`) and recording real RKS/UKS population
    (`water_pop_rks.out`, `water_pop_rks.voronoi`, `o2_pop_uks.out`) and IR
    intensity (`water_vib_ir.out`) outputs.

## 0.6.0

- Complete **ARC-3** generator decoupling across `src/cp2kkit/inputgen.py`,
  `src/cp2kkit/xtb.py`, `src/cp2kkit/density_workflow.py`, and
  `src/cp2kkit/input_editor.py`:
  - Separate validation and data/basis/potential resolution (`prepare_input`,
    `prepare_dft_input`, `prepare_xtb`, `prepare_difference`, producing frozen
    read-only `DFTInputPlan`, `XTBInputPlan`, and `DensityDifferencePlan`
    objects without constructing input text, building manifests, or touching
    disk) from deterministic text rendering (`render_input`, `render_dft_input`,
    `render_xtb`, `render_difference`, `render_atom_map_csv`), schema `0.1.0`
    manifest assembly (`build_manifest`, `build_dft_manifest`,
    `build_xtb_manifest`, `build_difference_manifest`), and protected
    publication (`plan_output_files`, `protected_source_paths`,
    `publish_input`, `publish_difference`).
  - Switch interactive draft validation (`input_editor.compatibility`) to
    `prepare_input` so validation no longer renders full input text or
    manifests.
  - Preserve `generate_input` and `write_input` public signatures, CLI/TUI
    single-authority rules, physical defaults, hashes, and byte-identical
    outputs (verified across a 23-case representative matrix and
    `tests/test_arc3_decoupling.py`).
- Add shared read-only text/stream core helpers without duplicating scientific
  rules: `structure.read_structure_text` / `read_xyz_frames_text` /
  `read_restart_text`, `structure_formats.read_gjf_text` / `read_poscar_text` /
  `read_cif_text`, `vibration_results.parse_vibration_text`, and caller-owned
  stream support on `cube.CubeReader`.
- Complete **AGENT-2** (`src/cp2kkit/agent_workspace.py`, `src/cp2kkit/agent.py`,
  `src/cp2kkit/_agent_worker.py`, `src/cp2kkit/mcp_server.py`) with
  backward-compatible MCP tool contract `1.1.0` (all three AGENT-1 tools remain
  unchanged):
  - Extend read-only MCP coverage with `cp2kkit_inspect_structure`,
    `cp2kkit_parse_vibration`, and bounded streaming `cp2kkit_check_cube`
    (fixed 64 MiB byte cap and 2,000,000-voxel cap, checked via Linux
    `dir_fd` + `O_NOFOLLOW` with post-read snapshot verification and redacted
    projections).
  - Add strictly separated zero-write `cp2kkit_preview_input` (reusing ARC-3
    `prepare_input` / `render_input` / `build_manifest` / `plan_output_files`
    with optional read-only target collision/parent precheck) and opt-in
    (`--allow-publish`) exclusive `cp2kkit_publish_input`.
  - Keep `cp2kkit-mcp` strictly read-only by default: without `--allow-publish`,
    `tools/list` advertises only the 7 read-only tools and direct calls to
    `cp2kkit_publish_input` return `write_disabled`. With `--allow-publish`,
    publication refuses any existing target (`output_exists`), requires an
    existing workspace parent directory, re-verifies source structure and
    pinned data file identities immediately before exclusive `os.link`
    publication, and performs inode-ownership-aware rollback on failures
    without promising crash-atomic multi-file transactions.
  - Add optional operator-pinned read-only `--cp2k-data-dir` (validated with
    `dir_fd` + `O_NOFOLLOW`, accepting official single-hop same-directory
    relative data aliases such as `BASIS_MOLOPT_UZH -> BASIS_MOLOPT_UZH_2026.2`
    while rejecting absolute, escaping, chained, dangling, or cross-device
    symlinks; emitting portable short runtime filenames and scrubbing host
    paths from responses, diagnostics, and optional `.inp.json` sidecars while
    continuing to reject caller-supplied path overrides in tool `settings`).
  - Explicitly exclude arbitrary shell execution, CP2K/Shermo/viewer execution,
    scheduler actions, file deletion or overwrite, autonomous repair/reruns,
    and HTTP transport.
- Real CP2K `2026.2` functional-testing fixes and Poisson solver control:
  - Expose explicit `--poisson-solver` (`auto`, `PERIODIC`, `ANALYTIC`, `MT`,
    `WAVELET`; API `InputSettings.poisson_solver`, TUI menu `214`, MCP
    `settings.poisson_solver`), validated against CP2K periodicity, cell-shape,
    xTB, and vibrational task rules (`poisson_solver_origin` added to manifest).
  - Fix isolated `PERIODIC NONE` + `POISSON_SOLVER WAVELET` generation:
    automatic isolated boxes now build a centered cubic cell
    (`max(span + 2*vacuum)`) matching CP2K `WAVELET0D` and preserving 602 CDD
    fragment alignment; explicit non-cubic or boundary-straddling / `< 1.0 A`
    clearance `WAVELET` cells are rejected rather than silently recentered or
    crashing/producing wrong WAVELET energies in CP2K `2026.2`.
  - Fix strict CP2K `.restart` parsing in `src/cp2kkit/structure.py` to accept
    identity `MULTIPLE_UNIT_CELL 1 1 1` in `&CELL` and `&TOPOLOGY` while
    continuing to reject non-identity supercells.
  - Populate `tests/fixtures/cp2k-2026.2-real/` with anonymized,
    provenance-tracked CP2K `2026.2` outputs and a real `.restart` file, and
    update `tests/fixtures/README.md` with the matrix status.
- Keep core pure Python `>=3.10` stdlib-only, exchange schema `0.1.0`, CLI exit
  codes (`0/2/3/4/5/6/7`), and TUI main-menu numbering (`1–7`) unchanged. Update
  `docs/agent-mcp-contract.md`, `docs/contracts.md`, `docs/architecture.md`,
  `docs/input-generation.md`, `docs/menu-numbering-draft.md`, `docs/roadmap.md`,
  `docs/development-handoff.md`, `third_party/multiwfn/PROVENANCE.md`,
  `tests/fixtures/README.md`, and `README.md`.

## 0.5.5

- Harden CP2K `(6E13.5E3)` fixed-width scalar CUBE parsing in `src/cp2kkit/cube.py`
  (`CubeReader._parse_value_line` and `CP2K_VALUE_FIELD`): trim trailing ASCII
  spaces on fixed-width lines while preserving leading spaces for positive
  fields, accept standard Fortran processor-optional leading-zero omission
  (` -.12345E+001` / `  .12345E+001`) within exact 13-character fields, and keep
  strict validation for grid counts, finite values, overflow exponents,
  asterisks, >6 fields, and non-CP2K dialects. Add end-to-end adjacent-negative
  CP2K CUBE regressions across `cube-check`, `cube-diff`, `cube-planar`,
  `cube-mo`, and `cube-esp`.
- Complete **PERF-1** streaming log discovery and output parsing:
  - Add `io.TextLineStream` / `io.stream_text_lines` for bounded-memory strict
    UTF-8 line/block streaming with `str.splitlines()` boundary parity and exact
    full-byte SHA-256 provenance, while retaining `io.read_text` and
    `io.decode_utf8_with_provenance` for full-text consumers.
  - Stream directory discovery (`discovery.py`), CP2K output parsing
    (`parser.py`, with lazy `Evidence` construction and lossless fast-path
    filtering), trajectory atom-count observation (`trajectory.py`), and
    single-point thermochemistry metadata inspection (`thermochemistry.py`).
    Preserve full-byte SHA-256, strict UTF-8, line numbers, segmentation,
    malformed/truncated diagnostics, full-file multi-project scanning, and
    shared-logic parity with `agent.py` / `agent_workspace.py`.
  - Synthetic Python 3.12.16 benchmarks on a 39.78 MiB single `GEO_OPT` log
    and a 96.79 MiB four-file discovery directory reduced peak traced memory
    from 105.04 MiB to 0.86 MiB (`parse_output`, 24.116 s -> 1.909 s) and
    75.10 MiB to 0.32 MiB (`discover`, 0.532 s -> 0.106 s).
- Complete **ROB-1** unsupported-hard-link diagnostics: add
  `io.unsupported_hard_link_error` and wire it into `io.staged_files` and
  `inputgen.write_input` so filesystems returning `EOPNOTSUPP`, `ENOTSUP`,
  `ENOSYS`, `EPERM`, `EXDEV`, or `EMLINK` from `os.link` report a clear
  `KitError` (CLI exit `2`, preserving the underlying `OSError` cause) with
  ownership-aware rollback and temporary-file cleanup, without silently falling
  back to direct copy or overwrite.
- Add a read-only third-party MCP host smoke checklist to
  `docs/agent-mcp-contract.md` and an incremental anonymized real-fixture intake
  matrix to `tests/fixtures/README.md`.
- Keep exchange schema `0.1.0`, MCP tool contract `1.0.0`, core pure-Python
  stdlib dependencies, CLI exit codes (`0/2/3/4/5/6/7`), and TUI main-menu
  numbering (`1–7`) unchanged. This release does not execute CP2K or Shermo,
  certify third-party MCP hosts, or establish native CP2K validation.

## 0.5.4

- Complete **AGENT-1**: add an optional read-only local stdio MCP server
  (`cp2kkit-mcp --workspace /canonical/absolute/path`, optional extra
  `cp2kkit[mcp]` declaring `mcp>=2.3.0,<3`) with independent tool contract
  version `1.0.0`. Missing `mcp` exits `6` with diagnostics on stderr and clean
  stdout; the core package remains pure Python `>=3.10` with zero mandatory
  runtime dependencies.
- Expose three read-only tools over shared discovery, parsing, and quality
  logic without duplicating scientific rules: `cp2kkit_discover`,
  `cp2kkit_parse_output`, and `cp2kkit_assess_quality`. Publish strict
  `inputSchema` and `outputSchema` (`oneOf` success/error envelopes) with
  `structuredContent` and JSON `content` compatibility copies, redacted
  allowlisted projections, stable tool error codes, and explicit separation of
  legitimate scientific non-pass verdicts (`isError: false`, `ok: true`) from
  tool execution errors (`isError: true`) and JSON-RPC protocol errors.
- Add `src/cp2kkit/agent_workspace.py`, `src/cp2kkit/agent.py`,
  `src/cp2kkit/_agent_worker.py`, and `src/cp2kkit/mcp_server.py`, plus shared
  internal helpers (`io.decode_utf8_with_provenance`,
  `discovery.classify_output_text`, `parser.parse_output_text`, and optional
  structured `AmbiguousProject.candidates` / `ParseError.line` attributes).
  Enforce Linux `dir_fd` + `O_NOFOLLOW` workspace pinning (refusing symlinks,
  non-regular files, multi-hard-link files, cross-device boundaries, and unsafe
  fallbacks), snapshot identity checks (`source_changed`), fixed file/line/
  discovery/segment/frame/timeout budgets, strict UTF-8 framing, and a
  single-flight isolated worker process reaped on timeout, cancellation, or EOF.
- Document the interface in `docs/agent-mcp-contract.md` and link it from
  `docs/contracts.md`, `README.md`, `docs/architecture.md`, `docs/roadmap.md`,
  and `THIRD_PARTY_NOTICES.md`. Extend `scripts/check_packaging.py`,
  `tests/test_packaging.py`, and `.github/workflows/ci.yml` with the `mcp`
  extra, `cp2kkit-mcp` console entry point, clean-venv missing-extra smoke
  checks, and an independent Linux `[mcp]` CI job.
- Keep exchange schema `0.1.0`, existing `cp2kkit` CLI subcommands, TUI menu
  numbering (`1–7`), and exit codes (`0/2/3/4/5/6/7`) unchanged. This release
  does not add HTTP/remote transport, generation/execution tools, unverified
  third-party host integration, PyPI publication, or native CP2K certification.

## 0.5.3

- Fail GEO_OPT/CELL_OPT text quality when a printed `NO` on the last step with
  criteria contradicts the completion marker, even if aggregate flags are
  still null. Preserve the individual evidence line and the geometry observation.
- Require complete start/end banner records rather than marker substrings.
  Recognize diagnostic headers, including CP2K `[ABORT]`, without treating
  project names or words in warning messages as fatal diagnostics.
- Exclude start-marker-only wrapper logs from directory discovery. Explicit
  `--project` selection reports and skips unreadable candidates; direct parsing
  of a damaged file still fails, and readable ambiguity is not resolved silently.
- Check inode ownership during exception rollback of exclusive single-file
  outputs, including report JSON and generated-input sidecars. Preserve a
  replacement already present at cleanup without masking the original error.
- Keep exchange schema `0.1.0`, existing CLI exit-code meanings and generator
  settings. These fixes cover observation and filesystem behavior, not native
  execution or scientific validation.

## 0.5.2

- Complete DOC-1: organize `README.md` by workflow and focus `docs/roadmap.md`
  and `docs/development-handoff.md` on current capabilities and next steps.
- Archive closed milestones and their evidence in `docs/history/`: `README.md`,
  `roadmap-0.2-0.4.md`, and `handoffs-0.4-0.5.0.md`. Preserve local links,
  provenance and historical validation boundaries; leave existing closeout,
  contract, validation and third-party notices and terms in place.
- Synchronize the software version. Runtime behavior, API, CLI, TUI, exit codes
  and exchange schema `0.1.0` are unchanged. This documentation release is not
  PyPI publication or CP2K certification.

## 0.5.1

- Extend `src/cp2kkit/cube.py` to recognize CP2K `-Quickstep-` `HARTREE
  POTENTIAL` (`hartree-potential`, `hartree/e`), CP2K `WAVEFUNCTION ...`
  (`orbital-amplitude`, `bohr^(-3/2)`, preserving raw frontier labels/offsets
  and flagging CP2K 2026.2 `qs_scf_post_gpw.F` title-offset quirks), and
  derived `cp2kkit cube-mo`/`cube-esp` headers (`orbital-density` integrates as
  dimensionless `orbital_probability`; `potential_convention.sign_conversion_applied`
  records `true`/`false`/`null` provenance), plus CODATA 2018 energy-unit
  constants and reusable `compare_cube_grids`. Preserve density-only restrictions
  in `cube-diff` and `cube-planar`.
- Add `src/cp2kkit/cube_mo.py`, `cp2kkit cube-mo`, and TUI **6/4** for
  streaming O(1)-memory orbital normalization, lobe weights, arbitrary-phase
  warnings, running-peak-scaled `V_IPR`, raw-grid moments, exact `--iso`
  enclosure, 2600-bin log-histogram isovalue recommendations, sign-aware
  `default_display_iso` / `default_display_iso_by_sign` (`both`/`pos`/`neg`
  binary64 interior thresholds preserving explicit `--iso`), optional exclusive
  `|\psi|^2` CUBE (`--write-density-cube`) and planar profile (`--planar-csv`)
  exports, multi-orbital batch summaries, and `rendered_png`
  `iso`/`iso_sign`/`iso_source` metadata.
- Add `src/cp2kkit/cube_esp.py`, `cp2kkit cube-esp`, and TUI **6/5** for
  explicit-convention ESP sign/unit conversion (`physical-esp` or
  `electron-potential` in `hartree/e`, `eV/e`, `kcal/(mol*e)`), optional
  exclusive converted CUBE (`--write-esp-cube`) and planar potential profile
  (`--planar-csv`), and streaming two-slab Marching-Tetrahedra
  density-isosurface analysis (`--density-cube`) with intra-cell and cross-cell
  exact-face deduplication, direct two-weight barycentric interpolation,
  cell-local area computation invariant to large origin shifts, area-weighted
  Politzer–Murray descriptors (`sigma_pos_sq`, `sigma_neg_sq`, `sigma_tot_sq`,
  `overall_variance`, `nu`, `nu_sigma_tot_sq`, `pi_internal_charge_separation`,
  `mpi_molecular_polarity_index`), discrete vertex extrema with unwrapped nearest
  atoms, and area-weighted color-scale suggestions (while documenting the
  triangle-mean sign grouping approximation and trilinear viewer overlay
  distinction).
- Upgrade `src/cp2kkit/viewer.py` and `cp2kkit view` for headless `--render-png`
  without `DISPLAY` (`launch_viewer` normalizing `--render-png=PATH`), CLI
  `--view` `DISPLAY` preflight before artifact publication, pre- and post-launch
  SHA-256 verification on analyzed primary/color/exported CUBEs, temporary
  signed-count color-CUBE unit staging, PNG collision preflight (`OutputExists`,
  exit 5), anti-double-flip ESP color mapping (`rwb` default), verified headless
  compatibility with `cp2kkit-viewer` `0.2.1` and `0.2.2`, and explicit
  forwarding of `0.2.2` options (`--iso-palette`, `--color-range`,
  `--color-symmetric`, `--colorbar-label`).
- Keep the pure Python standard-library core, exchange schema `0.1.0`, exit
  codes (`0/2/3/4/5/6/7`), and main-menu numbering (`1–7`) unchanged. Synthetic
  tests and headless viewer smoke checks do not certify CP2K convergence,
  work functions, or all-electron nuclear ESP.

## 0.5.0

- Implement PKG-1: add GitHub Actions jobs for core-only Python 3.10–3.14,
  `[plot,ui]` on Python 3.10 and 3.12, packaging verification, and lightweight
  Ruff checks. Add verified project links and packaging metadata, and include
  the audit script, workflow, and fixtures in the source distribution.
- Add an offline metadata and artifact audit that builds a wheel from the
  extracted sdist, optionally tests the sdist, and checks a dependency-free
  wheel install in a clean virtual environment.
- Retain the standard-library core, exchange schema `0.1.0`, and existing CLI,
  TUI, and API behavior apart from the software version. Third-party notices
  remain unchanged; whole-project licensing and PyPI publication require
  explicit owner decisions. Workflow syntax and packaging checks do not
  certify a PyPI release or native CP2K execution.

## 0.4.9

- Observe GEO_OPT/CELL_OPT convergence criteria from CP2K 2026.x `OPT|` blocks
  and legacy `Convergence check` records, retaining units (`bohr`,
  `hartree/bohr`, `bar`), signed pressure deviations, YES/NO flags, and source
  lines without changing legacy energy indexing. Malformed observations and
  completion-marker contradictions block positive text quality.
- Add `cp2kkit match-trajectory` (`src/cp2kkit/trajectory.py`) with explicit
  output/trajectory paths, unified 1-based `--segment` selection, default
  absolute energy tolerance of `1e-6` hartree, CP2K 2026.2 EXTXYZ `Step=` /
  `Time=` / `Energy=` recognition, conservative `OPT| Total energy [hartree]`
  disambiguation for preceding line-search evaluations (retaining ambiguity on
  post-summary disagreements), and segment-scoped `- Atoms:` count cross-checks
  (`atom_count_mismatch` blocks strict mode, final selection, export, and
  viewer launch). Never infer a final frame from filenames, timestamps, or
  `frames[-1]`; reserve `-o` before exporting matched geometry with rollback on
  error.
- Add `cp2kkit plot --kind convergence` (Cartesian log panel, linear signed
  pressure subplot when present, dedicated criteria CSV, and exclusive
  PNG/CSV/JSON publication), single-frame `view_matched_structure()`, and
  output-analysis TUI enhancements (`5/1`, `5/2`, `5/3`, and new `5/4`).
  Preserve schema `0.1.0`, existing CSV columns, exit codes (`0/2/3/4/5/6/7`),
  and main-menu numbering (`1–7`).
- Add synthetic parser, trajectory-matching, CLI, plot, viewer, and TUI
  regression coverage in `tests/test_opt_criteria_trajectory.py`. Source-tree
  tests and bounded read-only format checks do not certify general CP2K
  execution or scientific validity.

## 0.4.8

- Add `build_viewer_scene()` / `export_viewer_scene()` in
  `cp2kkit.vibration_results` and `cp2kkit vibration --format viewer-scene`
  (requiring explicit `--geometry`, optional `--frame` and `--fixed-atoms`) to
  emit deterministic `cp2kkit-viewer-scene-v1` JSON directly from complete CP2K
  `.out` normal-mode tables without modifying standard vibration JSON/CSV output,
  and reject incompatible `NONE`/`XYZ` reference geometries.
- Add optional foreground launcher `src/cp2kkit/viewer.py` for the standalone
  companion `cp2kkit-viewer` X11 binary (`--viewer`, `CP2KKIT_VIEWER`, active
  Python environment `bin/`, and `PATH` discovery; exit code 6 when unavailable),
  standalone `cp2kkit view` CLI subcommand (accepting negative `--boundary`
  ranges in either argument form and `--cube-length-unit`), opt-in CLI `--view`
  support for `cube-diff`, `cube-check`, `vibration`, `export-structure`, and
  batch `generate-input`, and interactive TUI `v` actions in main **2**, **3**,
  **4** (read-only draft preview), **6/1**, **6/2**, and **7** (staging and
  automatically cleaning up temporary scene/draft files).
- Keep CUBE report and viewer length units consistent, including angstrom
  difference outputs, refusing viewer launch when `cube-check` cannot resolve
  the spatial length unit. Declare optional `viewer` extra (`cp2kkit-viewer`)
  while keeping `cp2kkit` itself 100% pure Python (the standalone viewer lives
  in its own `cp2kkit-viewer` repository).
- Preserve all batch non-interactive defaults, existing exit codes, main-menu
  numbering (`1–7`), generator immediate-return behavior, and exchange schema
  **0.1.0**. Viewer visualization and smoke checks do not certify calculation
  convergence or scientific validity.

## 0.4.7

- Extend bounded CP2K 2026.2 `VIBRATIONAL_ANALYSIS` input generation to periodic
  surface partial-Hessian workflows (`PERIODIC XYZ`, explicit whole-atom
  `--fixed-atoms` / menu **9** / **420** with at least one fixed and one active
  atom, `POISSON_SOLVER PERIODIC`, `FULLY_PERIODIC T`, skew cells allowed,
  `OT/STRICT` or `diag` with optional Fermi-Dirac smearing and `ADDED_MOS`,
  PBE/classic MOLOPT-UCL GPW, `none`/D3/D3(BJ), RKS/UKS, Gamma only). Isolated
  molecular defaults, restrictions and catalog-only input hashes are unchanged.
- Extend `parse_vibration` / `cp2kkit vibration` / main menu **7** to observe
  periodic `XYZ` CP2K 2026.2 Cartesian normal-mode tables without gas-phase
  rotovibrational projection, adding `periodicity`, `periodicity_sources` and
  `rotovibrational_vectors` metadata and checking positive unique displacement
  atom indices per group. Unsupported or conflicting periodicities and `ROT|`
  conflicts remain rejected.
- Add external Shermo 2.6.2 `imode=1` surface-mode thermochemistry across Python,
  `cp2kkit thermochemistry`, `shermo-read` and main menu **7 / s** via explicit
  `--thermo-model ideal-gas|vibrational-only` (default `ideal-gas` preserved),
  required `--active-atoms` and independent full-system `--energy-output` for
  `vibrational-only`, and explicit `--element-masses EL=MASS ...` as an
  alternative to `--masses-amu` (no built-in mass tables). Invokes Shermo with
  `-imode 1 -PGlabel C1`, defaults `--low-frequency` to `harmonic` for
  `vibrational-only` (preserving `grimme` for `ideal-gas`) while allowing explicit
  `grimme` with a rotational-inertia caveat, verifies `3 * active_atom_count`
  positive modes and `U == H` equality, and sets inapplicable rotational/linearity/
  point-group fields to `null`.
- Pre-release 0.4.7 hardening:
  - Reject selected single-point segments containing nonzero Fermi-Dirac
    `Electronic entropic energy` (`-T_e S_e`), nonzero Gaussian/Methfessel-Paxton/
    Marzari-Vanderbilt `Smearing free energy correction` (kept distinct from
    physical electronic entropy), a differing `Total energy (extrapolated to
    T->0)` or `Total energy (extrapolated to sigma->0)`, or damaged/unsupported
    records (including missing colon or broken unit brackets) before launching
    Shermo; never substitute extrapolated values or subtract corrections
    automatically, keep missing records as `null` (distinct from explicit `0.0`),
    and preserve raw `ENERGY` parser semantics.
  - Cross-check observable single-point total atom count (`- Atoms:`) against
    the full reference XYZ atom count (not `active_atoms`) and observable
    periodicity against vibration/XYZ/model evidence on the selected segment only.
  - Recognize complete `CELL|`/`POISSON| Periodicity`, `ROT|` count and energy
    metadata field names before validating native delimiters, units and full
    values so malformed records (e.g. `POISSON| Periodicity: XY`, missing colon,
    broken unit bracket) raise `ParseError` / `KitError` instead of being
    downgraded to `null`/`missing`.
  - Reject `DX` values whose `2*DX` denominator or displaced `+/-DX` bohr
    coordinates overflow double precision (e.g. `1e308`), without adding an
    arbitrary scientific upper bound or altering normal molecular inputs.
  Exchange schema remains **0.1.0**.

## 0.4.6

- Add application-menu adapters **5/2** (parse summary, details and explicit
  JSON/CSV export), **5/3** (energy/SCF plot with optional Matplotlib) and **6/3**
  (native-grid planar density and cumulative integral CSV/JSON). Reuse existing
  readers and exclusive writers; batch CLI, top-level IDs and **7 / s** are unchanged.
- Allow D3/D3(BJ) and parity-compatible collinear UKS in the existing CP2K 2026.2
  isolated MT/PBE/classic GPW/Gamma OT/STRICT vibration generator. Reuse data
  checks and magnetization initialization; preserve the closed-shell no-dispersion
  input text and hash. Tagged-source and synthetic checks do not establish native
  execution, spin-state continuity or frequency accuracy. Schema remains 0.1.0.

## 0.4.5

- Add explicit local Shermo 2.6.2 molecular thermochemistry via Python, the
  `thermochemistry` CLI and vibration menu **7 / s**. A separate `shermo-read`
  command imports supported existing output without executing Shermo. Accept
  an explicit separate single-point energy for composite thermochemistry and
  keep its provenance distinct from the vibrational reference. Reject mismatched
  printed charge across selected sources and check printed spin multiplicity
  against the request before invoking Shermo. Capture ZPE, U/H/G corrections,
  corrected totals and provenance; no bundled or internal
  engine, automatic execution or CP2K run. See the [contract](docs/shermo-thermochemistry.md).
- Retain the unique native CP2K vibrational reference electronic energy in
  printed kJ/mol and check displacement indices/elements consistently across
  mode groups. Missing or ambiguous reference energy is not replaced by a late
  FORCE_EVAL energy. Energy parsing rejects nonzero values that underflow to zero.
  Existing CSV columns, energy field meanings and exchange schema 0.1.0 remain.

## 0.4.4

- Add read-only CP2K 2026.2 molecular Cartesian normal-mode observations through
  Python, `cp2kkit vibration` and main menu 7. Preserve signed printed
  frequencies (cm^-1), line evidence, source hash and incomplete blocks; require
  explicit selection when multiple blocks match. A reporting threshold changes
  categories only; raw negative counts are independent.
- Add deterministic JSON/CSV and exclusive one-file export. Strict status checks
  textual completeness, version/task evidence and the selected segment's end
  marker, not stationarity, process exit or electronic/numerical convergence.
  Existing generation and GEO_OPT exchange meanings are unchanged; schema 0.1.0
  adds a separate result operation.
- Group main menu 5 as Output analysis (5/1 retains Quality report), and 6 as
  CUBE analysis (6/1 checks, 6/2 subtracts; former main 7). Main entries 1-4 and
  generator 640 keep their meanings. No native calculation, package build or
  publication in this round. See the [result contract](docs/vibration-results-contract.md)
  and [closeout](docs/closeout-0.4.4.md) for the tested scope and limitations.

## 0.4.3

- Fall back to 80 columns when terminal width is nonpositive, including Python
  3.10 unsized PTYs; preserve positive explicit/detected widths. Add deterministic
  presentation coverage and retain the real-PTY generation test. Source regression
  passes on Python 3.10.22 (681 tests, three optional plotting skips) and 3.12.16
  (681 tests, no skips). New sdist/wheel-from-sdist, extracted-sdist regression
  and isolated installed-core/API/CLI/PTY checks pass on both runtimes; previous
  artifacts remain untouched. This release-candidate fix keeps user-assigned 0.4.3;
  generation settings, machine-readable contracts and schema 0.1.0 are unchanged.

- Initially verify sdist, wheel-from-sdist and clean core-only installed API/CLI/contracts
  on Python 3.12.16/Linux; source and extracted-sdist suites each pass 680 tests.
  Audit archive contents, metadata and required third-party documents; recheck
  recorded Multiwfn website terms without inferring a new license/grant.
  This initial check covered Python 3.10 grammar only; the controlled runtime
  follow-up and terminal-width fix are recorded above and in the closeout.
  Broader platform/optional-extra installation coverage remains unverified.
  No publication implied.

- Complete the consumer-facing vibrational generation contract and public
  synthetic selected-field/API/CLI/replay/error/protection baseline, with a
  shared contract index and reusable contract-maintenance prompt. Make contract
  impact assessment part of feature/review/documentation completion. Existing
  runtime interfaces and exchange schema are unchanged; this does not certify
  integration with any specific consumer. Include the synthetic geometry in the
  sdist manifest rules without claiming a new package build.

- User-assigned software version. Add VIBRATIONAL_ANALYSIS generation for target
  CP2K 2026.2, isolated Gamma PBE/classic MOLOPT-UCL GPW, closed-shell RKS and
  OT/STRICT only. Unsupported combinations fail without automatic model repair.
- Add optional vibration_displacement_bohr (CLI --vibration-displacement-bohr,
  TUI 640) with explicit bohr units, auto 0.01. Set task EPS_SCF auto 1e-8
  (explicit values must be <=1e-8), task QS EPS_DEFAULT 1e-14, explicit
  NPROC_REP 1, FULLY_PERIODIC F, INTENSITIES F and THERMOCHEMISTRY F.
- Reuse shared structures, basis/potential and spin resolution, config/replay,
  origin metadata, source hashes and protected staged writing. Schema stays
  0.1.0 with optional generator fields; prior task text defaults and the 0.4.2
  output observation contract remain unchanged.
- Add the molecular MT/PERIODIC NONE Poisson preset for isolated orthorhombic
  cells. Preserve source/user cells and SCF choices;
  reject skew cells, too-small displaced-atom envelopes or misplaced atoms
  rather than resizing/recentering them. Record solver origin and the necessary
  geometric check, explicitly not electronic-density containment. Old task text,
  configuration interfaces, software 0.4.3 and schema 0.1.0 stay unchanged.
- Explicitly enable native vibrational PROGRAM_RUN_INFO diagnostics to stdout
  without raising global LOW verbosity or changing scientific settings. Record
  print origin in optional metadata/review; warn that the native Minimum
  Structure label is not optimization evidence and output may be large.
  Reject single-atom vibration requests and DX values that round away at
  generated coordinate precision, with no new public configuration fields.
- No optimized-geometry inference, frequency parsing, IR/Raman, thermochemistry,
  periodic phonons, automatic SCF-solver changes, calculations or submission. Tagged-source
  checks and synthetic tests do not certify native acceptance or convergence.
  Third-party provenance records actual reference use and upstream differences.
- Close the bounded input-generation stage with 673 passing source regressions,
  unchanged legacy-task comparison matrices and a separately authorized final
  native smoke check of execution, SCF and diagnostic output. This is neither
  a converged scientific reference nor a release/build certification. See
  docs/closeout-0.4.3.md; machine-specific execution records remain local-only.

## 0.4.2

- Complete the observation-contract development stage with 655 passing source
  regressions and isolated sdist/wheel/core-installation checks on Python 3.12.16.
  Preserve notices/terms/provenance in distributions and docs/examples/fixtures in
  the sdist. Build-only setuptools >=77 supports project.license-files; runtime
  dependencies and the Python >=3.10 declaration are unchanged. No license is
  assigned and no package publication is implied. See docs/closeout-0.4.2.md.
- Add a public hand-written GEO_OPT example and selected-field expectations with
  scalar-type, legacy-field, missing/conflicting-setting and API/CLI regressions.
  Document the source-tree baseline and its release/installation limits; no new
  runtime API, schema field or downstream adapter is introduced.
- Clarify independent-toolkit positioning and producer/consumer responsibilities.
  Keep private models, persistence and deployment mappings downstream; public
  installation/tests do not require a consumer repository, database or credentials.
  Generalize the GEO_OPT contract and planned adapter scope without changing APIs,
  schema, third-party terms or publication status.
- User-assigned version for this round, replacing the unpublished 0.5.0 proposal.
  Exchange-contract review retains schema 0.1.0: optional additions only, with
  unchanged legacy fields and CSV layout; absence remains supported by consumers.
- Add parse-JSON parser name/version, independent of CP2K software_version and
  schema 0.1.0; retain all previous fields and CSV columns.
- Add segment last_observed_energy (full Energy record), per-energy step_source,
  scf_source/scf_evidence/scf_association, and unparsed_energy_context. Existing
  final_energy remains the last successfully parsed Quantity, never a final-state claim.
- Retain damaged/unsupported record context and consume its pending SCF evidence;
  do not transfer convergence to a subsequent energy. Damaged records after an
  end marker start a new incomplete segment. Multiple preceding SCF summaries
  are explicitly ambiguous and block positive energy quality.
- Add ordered settings_records preserving duplicates, and normalized_settings
  for charge, multiplicity, spin_treatment, uks and GPW/GAPW qs_method. Exact
  printed labels are checked against CP2K v2026.2 source; unsupported/conflicting
  observations remain null with sources and warnings, never last-value guesses.
  Raw settings retain their previous last-write behavior. Settings after an end
  marker start an independent incomplete segment rather than altering the prior one.
- No final candidate, complete method reconstruction, structure association,
  process exit inference, or restart continuity is introduced. Downstream consumers
  must tolerate new fields and keep observations separate from final optimized results.
- Hand-written public Python/CLI regressions only; no native calculation or
  scientific validity certification. See docs/geo-opt-contract.md for migration.

## 0.4.1

- User-specified version 0.4.1 for this feature round; schema remains 0.1.0.
- Add opt-in native V_HARTREE_CUBE and frontier-orbital MO_CUBES generation for
  target CP2K 2026.2 GPW pseudopotentials at Gamma. Both default off; existing
  hybrid gates, physical defaults and data schema 0.1.0 remain unchanged.
- Add CLI --hartree-potential, --mo-cubes, --mo-nhomo/--mo-nlumo (per-spin,
  default 1/1), menu 607/608/609/610, review and additive extra_cube_output
  provenance. CLI/config/replay/CDD use the same validation/protected writer.
- Extend shared --cube-stride to any enabled CUBE section. Selector -3/601
  retains density choice 1, adds potential/orbital toggles 2/3; 0 clears all
  CUBE outputs plus stride/count overrides, still blocked while CDD is enabled.
- Record native opposite-to-physical-ESP potential sign without converting data;
  distinguish signed wavefunction amplitudes from density. UKS emits alpha/beta.
  OT keeps its solver and invokes post-SCF virtual eigensolver work; diag requires
  explicit sufficient ADDED_MOS. Reject smearing frontier states, excessive
  occupied counts/empty spin channels, all-orbital -1, nondefault inactive counts
  and unsupported new-field method/version/k-point combinations.
- New-field generation is checked against target manuals and tagged-source
  hashes, not CP2K execution, virtual-state convergence or scientific accuracy.
  No potential/orbital analysis, sign conversion, new dependencies or submission.
- Add preparation-only three-case CUBE example/protocol using shared generation,
  actual data checks and exclusive staged publication. Record deployed versus
  generator input identities, explicit spin/frontier requests and null pending
  results; no public CLI/API changes, calculations or scheduler scripts.
- Add privacy-filtered native-format excerpts for version/SCF/virtual-spin/CUBE
  header regression. Preserve full-source hashes and selected line numbers; omit
  private execution identities, timestamps and installation diagnostics.
- Fix exact CP2K UKS SUM OF ALPHA AND BETA DENSITY title recognition within the
  existing electron-density type; retain producer gates and unknown potential/MO
  scalar semantics. Add synthetic native-title regression coverage.
- Close out 0.4.1 with an offline example-local CUBE audit using shared parsers,
  explicit plans, independent SCF/virtual/CUBE/exit checks and exclusive reports.
  Missing evidence remains null; supplied scheduler/process evidence is not execution.
  Add small real excerpts with full-source hashes/original line numbers and synthetic
  failure/identity/status regressions. No public CLI/API, new fields or calculations.
- Development closeout checks: 83 focused and 633 full regression tests passed,
  none skipped; compileall, version and whitespace checks passed. Public fixtures
  contain 11 privacy-filtered format selections; scheduler/signal regressions use
  synthetic evidence. No quantum calculation or submission is part of these tests.
- Historical output-feature checks: 104 focused tests and 599 full regression tests passed, none skipped;
  compileall, CLI version 0.4.1 and whitespace checks passed. Full regression
  includes maintained-text/local-link checks. No new CP2K/Multiwfn execution.

## 0.4.0

### Density regression follow-up (no interface/version change)

- Add unequal-dimension skew-grid tests for every profile axis, compensated
  cancellation/negative spin integrals and overflow publication cleanup.
- Read-only water difference-CUBE checks cover x/y/z planes, with cumulative
  integrals agreeing with 3D quadrature within 7e-19 electrons. Arithmetic checks
  do not establish process/scientific acceptance; no CP2K execution/submission.
- Current regression: 583 tests passed, none skipped; 49 focused cube/profile
  tests passed. Functional testing, clean-exit evidence and scientific acceptance
  remain independent gates; private runtime diagnostics are not distributed.

### Initial implementation

- User-assigned density/surface workflow stage; schema remains 0.1.0 and bounded
  hybrid physical defaults/combination gates are unchanged.
- Fix native CP2K scalar CUBE compatibility: validate adjacent signed E13.5E3
  fields from the documented 6E13.5E3 format, only for recognized/asserted CP2K.
  Retain strict malformed/non-finite/data-count checks and original-byte hashes.
- Add `cube-planar --axis x|y|z -o profile.csv`: native-grid means, full-slab and
  cumulative electron integrals, explicit skew-cell normals/perpendicular spacing,
  angstrom units, compensated streaming sums and exclusive CSV/JSON publication.
  This is not atomic/Bader partitioning, automatic net charge transfer, Cartesian
  interpolation or normalized charge. Existing cube-check/cube-diff flags remain.
- Add deterministic H2O/NH3/CO2-on-h-BN preparation with checked portable data,
  source/deployed hashes, original whole/A/B manifests and entirely new paths.
  Example/library/CLI code never executes CP2K or submits jobs.
- Document [format and density-chain validation limits](docs/surface-density-validation.md).
  Complete format/hash/grid/integral checks and agreement of difference/profile
  chains are distinct from process acceptance or scientific accuracy. Private
  execution records and environment-specific diagnostics are not distributed.
- Development validation: 580 tests passed, none skipped; compileall, CLI version
  0.4.0, 115 local Markdown file links, the new profile anchor and diff checks
  passed. Includes preserved pre-existing hybrid-scope tests; no new dependencies.

## 0.3.6

### Hybrid stabilization (no scope expansion)

- Freeze a six-mode support table distinguishing direct HFX, ordinary ADMM,
  independent RI, ordinary ADMM+RI, ADMMS and ADMMS+RI.
- Add an independent synthetic cross-mode matrix: 1296 combinations, with 363
  accepted and 933 rejected before publication. Check effective HF/ADMM/RI
  identity, unchanged requests and source bytes, resolved PBC/automatic spin,
  manifest replay and CLI rejection preserving an existing input.
- Production generator logic, defaults, public interfaces, software 0.3.6 and
  schema 0.1.0 remain unchanged. No CP2K/Multiwfn run or scheduler submission;
  synthetic checks do not establish native compatibility or scientific accuracy.
- Checks: 106 focused regression tests and 561 full regression tests passed,
  none skipped; compileall, CLI version, local documentation-link and diff
  checks passed. The 1296 matrix cases are subtests, not 1296 unittest methods.

### Release checks

- Final pre-push regression: 556 tests passed; compileall, CLI version 0.3.6,
  local Markdown file-link checks and whitespace checks passed.
- Small-system smoke checks do not broaden the supported combinations or certify
  general scientific accuracy, force accuracy or performance. The milestones
  below describe implementation-stage checks, not blanket runtime acceptance.
- Software remains 0.3.6 and schema remains 0.1.0.

### Native validation preparation (no calculations)

- Add `examples/admm-ri-validation/prepare.py` and the linked native validation
  protocol: six matched isolated water ENERGY inputs cover direct HFX, ordinary
  ADMM, ADMMS, independent RI and both ADMM+RI combinations. Use the shared
  generator with explicit common SCF/screening settings; preserve defaults/API.
- Stage real data byte copies and relative case-local links in an entirely new
  directory, with source/input hashes, full sidecars and pending result fields
  left null. Refuse existing directories and symlinks; retain inspectable partial
  preparation on failure. No CP2K, MPI, Multiwfn or scheduler execution.
- Separate native syntax/build, process exit, SCF convergence, energy comparison,
  approximation convergence and performance acceptance. Version stays 0.3.6;
  schema stays 0.1.0. No new scientific support or validation claim.
- Checks: 18 focused synthetic tests and 556 full regression tests passed;
  compileall, version and diff checks passed. Six prepared inputs using local
  reference data passed the conservative static input checker (0 hard errors),
  input/data hash checks, replay and common physical-setting comparisons. These
  are preparation checks only, not native syntax or calculation validation.

### Stage 2: explicit ADMMS

- Add `admm_variant` / `--admm-variant` at existing menu 122. Default
  BASIS_PROJECTION retains old config meaning and ordinary input text; ADMMS
  requires explicit selection with ADMM enabled, never follows from RI.
- Bound ADMMS to target 2026.2 isolated PBE0 classic GPW Gamma closed-shell
  RKS OT ENERGY without explicit magnetism/CDD, optionally with HFX-metric RI.
  Resolve CHARGE_CONSTRAINED_PROJECTION / NONE / MERLOT / DEFAULT explicitly,
  without a conflicting ADMM_TYPE shortcut. Reject retained MO_DIAG.
- Record variant/effective settings and purification origin; review displays actual
  scaling. Reuse checked AUX_FIT parents, HF/XC settings and protected publication.
  Schema stays 0.1.0; no software version bump or calculation execution.
- Checks: 111 relevant tests and 552 full regression tests passed; compileall,
  CLI version 0.3.6 and diff checks passed. Six added synthetic tests cover
  effective ADMMS settings, invalid/retained controls, legacy/config/CLI replay,
  TUI ordering and explicit disable/reset, and protected publication. The first
  regression found an unregistered child field in the menu coverage assertion;
  updating that assertion for the existing 122 editor resolved it.
- Native syntax/build acceptance, SCF convergence, approximation error, force
  accuracy and performance remain unverified; no CP2K or Multiwfn was executed.

### Stage 1: ordinary ADMM + RI-HFX

- Keep software at 0.3.6 by explicit user request throughout ADMM/RI-HFX development.
- Add ordinary ADMM + RI-HFX only for target 2026.2, PBE0 classic GPW Gamma,
  PERIODIC NONE, closed-shell RKS without explicit magnetism, OT, ENERGY and
  RI_METRIC HFX. Reject CDD bundles and unsupported combinations before publication.
- Reuse checked AUX_FIT resolver records as RI parent provenance; independent RI
  retains ORB parent behavior. Keep BASIS_PROJECTION, current purification,
  scaling NONE, DEFAULT correction and physical HF/XC settings. No ADMMS.
- Keep direct-only HF/MEMORY absent under RI, strict inactive controls and existing
  source/hardlink/sidecar/rollback protections. CLI/config/replay and menu
  121/122/223 share policy; effective review displays the actual parent role.
- Compatibility: opt-in only; independent direct/ADMM/RI behavior and defaults
  remain unchanged. Capability ri_hfx_admm becomes true with an explicit bounded
  ri_hfx_admm_scope; combination RI adds basis_parents. Schema remains 0.1.0.
- Software checks: 59 focused and 546 full regression tests passed; compileall,
  CLI version 0.3.6, 161 local Markdown file links, the new combination anchor
  and diff checks passed. Eight new synthetic combination tests cover generation,
  parent identity, physical settings, invalid scope, CDD exclusion, config/replay,
  CLI/TUI ordering and protected publication. The first full run found a prompt
  missing the required English-language instruction; an additive rule fixed it.
- Validation is synthetic software testing and local-source reinspection only;
  no CP2K/Multiwfn execution, native syntax/build acceptance, convergence,
  numerical approximation/error, force or performance certification.

## 0.3.5

### Returned-run hardening (version retained by user request)

- Keep software at 0.3.5 by explicit user request; schema remains 0.1.0.
- Fix hybrid deployment after user-returned native testing: automatic basis,
  AUX_FIT and potential files resolvable under the selected data root emit short
  runtime names; explicit overrides and unrelated method policies remain intact.
  Always emit T_C_G_DATA t_c_g.dat, avoiding its native 80-character limit.
  Preserve absolute checked source paths/hashes and source/hardlink protection;
  runtime CP2K_DATA_DIR or matching staged files are still required.
- Fix hidden hybrid ENERGY_FORCE vectors under global LOW verbosity: explicitly
  enable FORCE_EVAL/PRINT/FORCES ON to stdout in hartree/bohr. ENERGY/GEO_OPT
  output policies remain unchanged. Add force_output provenance, without a new
  CLI/config switch or schema bump.
- Add source-derived periodic HSE06 range preflight using the documented
  erfc(omega*r)/r=EPS_SCHWARZ equation and rounded-cell face spacing. Warn when
  it exceeds half the cell; never change omega, cell, screening or physical
  cutoff. Label the estimate non-runtime; RI can extend the range independently.
- Keep convergence, process exit, force accuracy, RI convergence and speedup as
  separate evidence levels. RI-HFX stays experimental; periodic HSE06 requires
  range/cell review. Private installation diagnostics are not distributed and no
  compiler/runtime defect, numerical-default repair or automatic rerun is claimed.
- Compatibility: affected hybrid input text changes intentionally; explicit
  file paths, method/solver/spin defaults, menu/basis IDs and schema 0.1.0 stay
  unchanged. Existing calculation artifacts and submission identities are not
  modified. Regenerate to new run paths when native checks are authorized.
- Software checks: 80 focused and 538 full regression tests passed, including
  eight new synthetic/CLI regressions. Compileall, retained CLI version 0.3.5,
  121 local Markdown file links, the updated documentation anchor and diff
  checks passed. All 448 returned-acceptance source hashes remained unchanged.
  No new CP2K execution, scheduler submission or installation.

### Initial implementation and refinements

- User-assigned version: add bounded PBE0/HSE06 Gamma RI-HFX for target 2026.2,
  classic MOLOPT/UCL GPW, NONE/XYZ, ENERGY/ENERGY_FORCE/GEO_OPT, RKS/UKS and
  OT/diag without smearing or +U. RI+ADMM and the other four hybrid RI profiles
  remain rejected; no UZH-PBE0, GAPW, non-Gamma or CELL_OPT expansion.
- Add menu 121 and --ri-hfx / --ri-basis-size / --ri-eps-filter /
  --ri-memory-cut with shared API/config/replay validation. Defaults remain
  RI-off; nondefault hidden/inactive requests fail instead of disappearing.
- Require actual checked ORB files; emit AUTO_BASIS RI_HFX MEDIUM by default,
  optional SMALL/LARGE/HUGE, SORT_BASIS EXP, RI_METRIC HFX and RI_FLAVOR RHO.
  Default metric parameters inherit the existing HF interaction potential. No manual
  RI basis, AUX_FIT reuse, numerical coefficients or new basis numbers.
- EPS_FILTER defaults to 1e-9; MEMORY_CUT defaults to 3 and is tensor batching,
  not a memory cap. Reject nondefault direct-only hf_memory with RI, omit
  HF/MEMORY and record null effective direct-memory/storage controls.
- Add hybrid acceleration matrix in docs and generator metadata; record RI
  parent/basis-size/operator/filter/batching/source identity in hfx.ri. Reuse
  complete HFX equality for CDD and existing protected publication. Fix review
  text to report actual ADMM/RI state rather than hard-coded off.
- Complete the same user-assigned 0.3.5 work with optional --ri-metric HFX/TRUNCATED
  and --ri-cutoff-radius [angstrom] across API/CLI/TUI/config/replay/CDD. HFX
  remains default; TRUNCATED requires an explicit radius, periodically bounded
  by half emitted-cell face spacing. No automatic 1.5 angstrom choice.
- Correct all RI modes to resolve/protect/hash and emit T_C_G_DATA, since target
  RI initialization checks it even for non-truncated operators. A supplied data
  directory must contain the table; unchecked runtime lookup remains disclosed
  for explicit ORB files without a data directory.
- Record full-path threshold expectations and origins (explicit, source-derived,
  native-default) in metadata/review, especially the distinct QS and HF/RI
  EPS_PGF_ORB paths. Keep QS/SCF numerical defaults and inactive restart policy.
- Existing direct-HFX/ADMM default input text and basis/menu IDs remain unchanged.
  Schema remains 0.1.0 with additive settings/metadata; no new dependencies.
- Initial-checkpoint verification: 112 focused tests and 524 full regression tests passed;
  compileall, CLI version, modified Markdown local file links and diff checks
  passed. Eight actual-data RI input-generation cases passed; 20 PBE/direct-HFX/
  ADMM input texts matched pre-change HEAD. These are software/data checks, not
  CP2K execution, native syntax acceptance, auxiliary convergence, speedup or
  scientific validation. No scheduler jobs, commit or push.
- Refinement verification: 118 focused / 530 full tests passed; 48 fresh
  actual-data CLI generation/replay cases and 10 expected CLI rejections passed,
  preserving targets/data. Twenty default PBE/direct-HFX/ADMM input texts still
  match the preserved pre-RI HEAD tree. Artifacts:
  PRIVATE_VALIDATION_ROOT/. No CP2K or new Multiwfn execution.

## 0.3.4

### ADMM auxiliary-library correction (version retained by user request)

- Fix ADMM auxiliary-library emission: require a nonempty matching orbital
  selection before applying the portable BASIS_MOLOPT_UZH alias. Auxiliary-only
  files retain their resolved paths instead of passing all() on an empty set.
- Cover emitted input filenames and manifest identity across data-directory,
  environment and explicit source selection, all four auxiliary sizes, shared
  ORB/AUX libraries and CLI generation. Preserve genuine UZH orbital aliases.
- Software remains 0.3.4 by explicit user request; schema stays 0.1.0. No method, solver, auxiliary
  registry, CLI/config or physical-default changes. Regenerate affected 0.3.4
  inputs to new paths; old inputs/results are not modified automatically.
- Fresh real-data generation without explicit orbital-file workarounds: 56/56
  cases passed, including 32 paired comparisons with Multiwfn 2026.10.18 and
  24 additional auxiliary-size cases. 92 focused and 510 regression tests,
  compileall and CLI version checks passed. Evidence is retained locally in
  PRIVATE_VALIDATION_ROOT/; historical failing artifacts are intact.
- Validation is input generation and software regression only; no CP2K
  execution, job submission, convergence or scientific-validity certification.

### Initial ADMM implementation

- Explicit user-assigned version. Add opt-in PBE0/HSE06 ADMM for target 2026.2,
  retaining classic MOLOPT/UCL GPW, Gamma, NONE/XYZ, ENERGY/ENERGY_FORCE/GEO_OPT,
  RKS/UKS and OT/diag without smearing or +U.
- Emit BASIS_PROJECTION, EXCH_SCALING_MODEL NONE and operator-consistent
  EXCH_CORRECTION_FUNC DEFAULT. Auto purification uses MO_DIAG for OT or NONE
  for diagonalization. Explicit incompatible purification fails without repair.
- Add independent AUX_FIT registry v1: immutable 200-203 / admm-dz, admm-dzp,
  admm-tzp, admm-tz2p, default admm-dzp when ADMM is enabled. Require actual
  orbital and auxiliary files; validate selected Gaussian payloads, aliases/q,
  source paths/hashes and conflicts across the full emitted ORB/AUX union.
  No auxiliary coefficients, q substitution or catalog-only auxiliary template.
- Integrate --admm / --admm-purification / --aux-basis / repeatable
  --aux-basis-file, menu 122/223, config/replay, magnetic KINDs and CDD identity
  checks. Protect auxiliary sources using the existing staged writers.
- Default ADMM remains off; existing orbital IDs, functional/xTB chooser numbers,
  pure-DFT/direct-HFX defaults and schema 0.1.0 remain unchanged. Reject inactive
  nondefault auxiliary requests and incompatible DFT/xTB combinations.
- RI-HFX, UZH-PBE0, GAPW, custom/per-element auxiliary names and ADMM for the
  other four hybrids remain outside this subset. Data checks do not establish
  physical pairing, native CP2K acceptance, convergence or scientific validity.
  No CP2K calculation or job submission is performed.
- Actual local-data audit: 32 water generator cases passed; 282/284 registered
  auxiliary entries passed structural checks. Ca admm-dz-q10 / admm-dzp-q10
  are rejected for descriptor/row-width mismatch; native handling is unverified.
  No data changes, silent coefficient dropping or automatic family substitution.
- Software checks: 136 focused and 509 full regression tests passed, along with
  compileall, version consistency, 159 relative Markdown file links and diff checks.
  These are generation/software checks, not native CP2K or scientific validation.

## 0.3.3

- Add BHandHLYP (50% HF), M06-2X (54% HF) and explicit-fraction PBEh through
  the shared direct-HFX generator; append chooser 19/20/21. Original DFT/xTB
  positions, basis IDs, physical defaults and protected writers are retained.
- BHandHLYP/M06-2X require --libxc-available. Emit their complete Libxc
  components and explicit HF, without double scaling. M06-2X records tau
  dependence and grid-convergence warnings.
- PBEh requires --pbeh-fraction A (dimensionless 0 < A <= 1; no default).
  Derive complementary PBE exchange/full correlation and HF from one profile.
  Reject malformed/non-finite/out-of-range or inactive retained fractions.
  Menu 120, CLI, config, replay and CDD share the same parameter/identity.
- Target remains CP2K 2026.2, GPW classic MOLOPT/UCL Gamma NONE/XYZ,
  ENERGY/ENERGY_FORCE/GEO_OPT, RKS/UKS and OT/diag without smearing or +U.
  Prefer matched potentials; otherwise all three new profiles use GTH-PBE,
  retaining approximation warnings and fixed q. No ADMM/RI-HFX or UZH-PBE0.
- M06-2X permits D3 (reference M062X), not D3(BJ); BHandHLYP/PBEh extra pair
  dispersion remains blocked pending a separate parameter/identity audit.
- Software 0.3.2 -> 0.3.3 is explicitly designated by the user; schema remains 0.1.0.
  Legacy configs default pbeh_fraction to null. All 21 referenced DFT choices
  now have bounded generation support, not full Multiwfn combination parity.
- Validation: 117 focused tests and 479 full regression tests passed; compileall,
  CLI version check and diff whitespace checks passed.
- User-authorized fresh generator comparison against Multiwfn 2026.10.18:
  64 pairs, all 128 generator processes exited 0. 62 pairs matched under documented
  numerical/default policies; two M06-2X-D3 cases retain an upstream reference-key
  mismatch (Multiwfn M06-2X versus the checked CP2K 2026.2 key M062X).
  All other checked XC/HF/data/geometry/task/spin/solver settings matched in 64/64.
  PBEh high-precision comparison explicitly allows upstream five-decimal rounding,
  not exact fraction identity. All 48 invalid-combination/overwrite checks passed.
  Raw inputs, commands, stdin, logs, hashes and JSON/CSV summaries are retained in
  PRIVATE_VALIDATION_ROOT/.
  No CP2K execution, native acceptance, convergence or scientific-validation claim.

## 0.3.2

### Family-potential correction (version retained by explicit user request)

- Correct standard hybrid family-potential selection: B3LYP uses GTH-BLYP;
  PBE0/HSE06 use GTH-PBE when no actual exact-hybrid entry is supplied.
  Family selection no longer requires --allow-pbe-potential. Prefer verified
  exact-hybrid entries, preserve fixed q and actual file/entry hashes, and reject
  missing family entries rather than crossing families (even with approval).
- Keep existing potential_functional/potential_approximation provenance: family
  potentials remain semilocal approximations, not exact-hybrid potentials.
  Warnings distinguish automatic family policy from user-approved PBE fallback.
  Other functionals retain their approval requirements. No schema change,
  XC/HFX composition change, CP2K execution or scientific-validation claim.
- Hide inactive menu 114 for these three hybrids, retaining hidden values for
  other functional selections. CLI/config compatibility is preserved.
- Validation: 44 focused and 476 full regression tests passed. Regenerated 63
  cp2kkit cases without approval and compared against preserved real Multiwfn
  2026.10.18 inputs: XC/HF, geometry/task/spin/solver and selected basis/potential
  payload checks passed for all cases, allowing documented numerical-policy
  differences. No new Multiwfn run or native CP2K validation in that comparison.
- Version retained at 0.3.2 by explicit user request. Fresh B3LYP retest ran both
  cp2kkit and Multiwfn 2026.10.18 for 21 cases without approximation approval:
  all semantic/data-payload checks passed, with known numerical-policy differences
  retained. Package/CLI/generated-manifest versions are 0.3.2; 21 focused and
  476 full regression tests passed. No CP2K execution or convergence claim.

### Initial direct-HFX implementation

- User-designated version: add PBE0 → HSE06 → B3LYP direct-four-center HFX
  input generation through the shared API/CLI/TUI/config/replay/writer.
  Preserve original 15 DFT positions and xTB 30/31/32; append local 16/17/18.
  Menu 120 edits HF controls; 121/122 remain planned RI-HFX/ADMM.
- Emit complete native XC/HF compositions: PBE0 25%; HSE06 25% short-range HF
  with matching XC/HF omega=0.11 bohr^-1; B3LYP 20% with explicit VWN3
  (Gaussian/Multiwfn convention, not the CP2K shortcut's VWN5).
- Initial scope: target CP2K 2026.2, GPW classic MOLOPT/UCL orbital bases,
  Gamma NONE/XYZ ENERGY/ENERGY_FORCE/GEO_OPT, RKS/UKS, OT/diag without smearing
  or +U. Existing density/CDD generation is reused. GAPW, CELL_OPT, non-Gamma,
  low-dimensional PBC, UZH-PBE0/custom orbital protocols, ADMM and RI-HFX are
  not enabled. BHandHLYP/M06-2X/configurable PBEh remain deferred.
- Isolated globals use COULOMB; periodic globals use TRUNCATED. Auto radius is
  min(6 angstrom, minimum emitted-cell face spacing/2.01), including skew cells.
  Explicit radii must be below half the minimum spacing; no automatic clipping,
  cell/solver/model changes or restart-dependent initial-P screening.
- Add --hf-eps-schwarz (default 1e-6), --hf-memory (512 MiB per MPI process,
  not total job memory), --hf-cutoff-radius [angstrom; periodic globals only].
  SCREEN_ON_INITIAL_P=F and EPS_STORAGE_SCALING=0.1. Nondefault inactive HF
  requests fail on pure DFT/xTB instead of being silently ignored.
- Reuse checked basis/potential resolution and explicit GTH-PBE approximation
  approval. UZH-PBE0 basis numbers remain unavailable with corrected reasons.
  For TRUNCATED, --data-dir requires/protects/hashes t_c_g.dat; without it,
  emit an unchecked runtime basename and warning. No numerical data bundled.
- Schema remains 0.1.0 with additive native XC/HFX metadata, units, effective
  operator/radius, resource policy and tagged-source provenance. Existing pure
  DFT/xTB input physics and protected publication semantics are unchanged.
- Validation is source/manual inspection and synthetic generation/regression
  tests only; no CP2K run, submission, native syntax acceptance, convergence
  or property-validation claim. No commit, push or package publication.

## 0.3.1

- GFN2 OT compatibility follow-up (version retained): reject OT generation
  for legacy CP2K targets 2025.2/2026.1 before publication; require explicit
  --scf diag/menu 320 instead of silently changing the solver. Shared version
  policy adds gfn2_ot_enabled; target 2026.2 retains OT generation without any
  runtime-certification claim. Legacy targets are conservatively restricted;
  private installation diagnostics are not distributed. Source observations do
  not certify a particular installed build or an unmodified official release.
  Add API/config/replay/CLI/TUI and no-publication regressions; schema stays 0.1.0.
  No new native calculation, CP2K patch or automatic resubmission in this fix.
- Parser compatibility follow-up, retaining 0.3.1 by explicit user request:
  accept `[hartree]` as well as `[a.u.]` on total FORCE_EVAL energy records.
  Preserve hartree values, source text/lines/hashes, complete numeric-token
  boundaries, malformed/non-finite handling and conservative quality rules.
  Add synthetic unit/boundary/segmentation and CLI regressions. This follow-up
  rechecks existing local native output only; no new calculation is run and no
  GFN2 runtime fix or non-SCC quality-rule change is implied. Schema stays 0.1.0.
- Add a distinct DFT/GFN-xTB method dispatch, not three fake XC functionals:
  30 GFN1-xTB, 31 GFN0-xTB and 32 GFN2-xTB match the inspected Multiwfn
  chooser. Keep existing DFT positions, function IDs and basis registry stable.
  Method chooser 1/110, model selector 140, tblite assertion 141 and accuracy 142
  share CLI/API/config/replay generation. Hybrids remain deferred.
- Expand compatibility within the user-designated 0.3.1 round: GFN1 supports
  2024.2/2024.3/2025.1/2025.2/2026.1/2026.2, GFN0 starts at 2025.1, and GFN2
  starts at 2025.2 with tblite linked. Reject unavailable upstream models without
  fallback. Emit legacy GFN1 filenames/no GFN_TYPE on 2024.x; legacy TBLITE T
  activation on 2025.2/2026.1, new backend/mixer/accuracy controls only on 2026.2.
- Keep H-Rn, isolated Gamma closed-shell ENERGY/ENERGY_FORCE/GEO_OPT. GFN0
  is non-SCC; GFN1 and target-2026.2 GFN2 support default OT/FULL_SINGLE_INVERSE
  or explicit diag. The earlier universal removal of the GFN2 diag-only gate is
  superseded by the legacy-target crash protection above. OT convergence uses EPS_SCF;
  native tblite SCC with diag on 2026.2 uses ACCURACY. Legacy GFN2 diag uses
  CP2K direct-P mixing. Unsupported nondefault ACCURACY requests fail explicitly.
- Pin target-specific parameter/D3 identities and source hashes. Reuse shared
  fixed-atom resolution with audited target references for xTB without relaxing
  the existing DFT gate; xTB EXTXYZ output starts at target 2026.1.
- Retain intrinsic model dispersion, use xTB reference occupations rather than
  GTH valences, omit DFT basis/potential/XC/grid/Poisson controls. Reject unsupported
  periodic/open-shell/CELL_OPT/density/CDD/+U, additional pair corrections, DFT
  overrides and parameter refits without automatically changing requested physics.
- Check pinned native model/D3 bytes via data_dir/CP2K_DATA_DIR, record/protect
  sources; unchecked runtime references and tblite built-ins remain unverified.
  Native PARAMETER filenames are char_t paths (quote when needed), distinct from
  DFT whole-line filenames. No production numerical parameters are bundled.
- Reuse geometry, optimization/constraint rendering and staged single-input writing.
  Keep replacement/JSON/symlink/data protection, default DFT physics and schema 0.1.0.
  Add synthetic model/invalid-combination/menu/CLI/replay/overwrite regressions.
  No CP2K/Multiwfn/tblite execution, build detection or scientific validation.

## 0.3.0

- Add ten non-hybrid XC profiles to the original five: PADE, BP86, TPSS,
  revTPSS, SCAN, r2SCAN, MN15L, HLE17, B97M-rV and BEEF-vdW. Reference
  Multiwfn 2026.10.1's actual XC/nonlocal definitions; preserve the original five
  chooser positions. Share canonical names/aliases across CLI, TUI, config and API.
- Emit complete B97M-rV (Libxc MGGA_XC_B97M_V + rVV10 b/C=6.0/0.01) and
  BEEF-vdW (native BEEFVDW + required LMKLL) definitions. Both retain intrinsic
  correlation when additional dispersion is none; reject extra D3/D3(BJ).
  Read/hash kernel files when data_dir is supplied and protect them from output
  replacement. Unchecked runtime filenames and source-byte-only checks are
  explicitly distinguished from numerical kernel/runtime validation.
- Gate all new profiles to target CP2K 2026.2. Require explicit Libxc-build
  assertions for meta-GGAs and BEEF-vdW (native shortcut needs Libxc PW92), as
  already required for RPBE. Initial meta-GGA/nonlocal subset: GPW Gamma
  ENERGY/ENERGY_FORCE/GEO_OPT without +U; reject GAPW/non-Gamma/CELL_OPT/+U
  rather than silently changing physics. Existing semilocal restrictions remain.
- Add audited header-only PADE/BP potential coverage and real BP86 -> GTH-BP
  mapping at unchanged q. Prefer actual matched potentials; missing matches need
  explicit PBE-approximation approval. UZH-PBE remains PBE-only. No production
  basis/potential/kernel coefficients or Fortran are bundled.
- Whitelist additional pair corrections per profile against the inspected CP2K
  tables: BP86/TPSS/revTPSS/SCAN allow D3 and D3(BJ), r2SCAN D3(BJ), MN15L D3;
  PADE/HLE17 allow neither. Retain the original five correction combinations.
- Add XC family/components, native shortcut/parametrization, zero exact exchange,
  kinetic-density/scope and nonlocal/kernel metadata. Lock nonlocal identity
  across density-bundle components. Schema remains 0.1.0; basis/menu registry v1,
  CLI/config/replay names and default PBE input text/physics are retained.
- Validation: 430 regression tests passed, none skipped. User-authorized actual
  generator testing against Multiwfn 2026.8.31 passed 95 paired H/O cases and
  79 negative CLI checks. Development reference remains Multiwfn 2026.10.1;
  the executed binary is a different version. Complete XC/nonlocal/dispersion
  semantics and selected H/O data payloads matched in the tested matrix.
  No CP2K execution, convergence/property certification, installation/new dependency,
  hybrid/HFX/ADMM, xTB, submission or package publication.

## 0.2.9

- Emit portable BASIS_MOLOPT_UZH / POTENTIAL_UZH names for default UZH-PBE
  inputs (UZH AE bases only change the basis reference). Keep explicit file
  overrides and resolved source/hash provenance; record emitted_data_files
  separately. Runtime generic aliases must resolve to the intended data.

- Suggest <source-stem>-CDD.inp when CDD is enabled with automatic TUI naming,
  including initially seeded CDD and subsequent source changes. Disabling CDD
  restores the ordinary name; explicit user paths and bundle collision protection
  remain unchanged.

- Return from successful input generation immediately without an extra
  Enter-to-return prompt; the parent application menu resumes automatically.

- Default whole-system multiplicity to electron-parity selection: even -> 1,
  odd -> 2, with neutral charge still the default. Use selected PP/AE electron
  counts minus charge; preserve explicit spin requests. Menu 102 supports auto
  and displays its effective value. Resolved input/JSON records an integer;
  CDD fragment states remain explicit. This does not predict ground-state spin.

- For all tasks, generator-main 0 directly validates/writes inputs without review
  or confirmation; optional JSON still follows 501. Category/602
  0 only returns, and w retains review/confirmation. Make 602 option 1 an immediate
  on/off toggle without an extra Boolean prompt.

- Make -3/601 a numbered cube selector (0 None, 1 Electron density), limited
  to implemented types. UKS also prints spin density; None clears both requests.
  Enabling CDD in 602 automatically enables the shared density request and blocks
  disabling it while CDD is active; disabling CDD retains density output.

- Simplify 602 option 4 to a single six-integer charge/multiplicity entry for
  whole/A/B, including the shared total state. Show all three pairs in the menu.
  Validate integer count, positive multiplicities and charge conservation before
  updating any values; Enter/back preserve the old values. CLI/schema unchanged.
- Omit the automatic per-atom listing when selecting fragment A in 602; prompt
  directly for indices. Explicit mapping reviews remain available through 3/5.
  Fixed-atom and magnetic editors retain their coordinate tables.

- Implement menu layout v1: compact common shortcuts, category browsing with full
  IDs, direct access from main/categories, origin-preserving edits and shared
  applicability. 500 is output/provenance; 600 is properties. Future/empty
  categories are not shown. No full-screen UI or new dependency.
- Migrate local 100+ function numbers explicitly. Old 112 ADDED_MOS becomes 341;
  new 112 is DFT+U. Old numeric TUI scripts need migration; semantic
  CLI/config/replay names and immutable basis registry v1 numbers are unchanged.
- Add category editors for existing source/data/cell/output/project/version
  controls, transactional custom file/alias pairs, and read-only summary 550.
- Add 602 / --density-difference for ENERGY GPW whole/A/B density input bundles.
  Require explicit fragment charges/multiplicities, nonempty complementary
  1-based partitions, charge conservation and component electron-count parity.
  Keep relative atom order, record CSV mapping and map magnetic atom seeds.
- Resolve whole-system geometry once; retain a common cell, PBC, origin
  convention and numerical settings. Freeze whole-system derived SCF defaults
  and NGRIDS policy across fragments; compare selected per-element basis,
  potential and data-source identities. Actual output CUBE grids remain unverified.
- Publish three inputs and mapping together, optional combined JSON, exclusively.
  Preflight collisions and roll back only our own files on ordinary publication
  errors/interrupts. No existing bundle target is replaceable; not a crash-atomic
  multi-file transaction. Ordinary single-input replacement policy is unchanged.
- Retain 0.2.8 numerical defaults, constraints, restart/comment policy and schema
  0.1.0. Menu-layout metadata and workflow settings/manifests are additive.
- No ghost basis, separate relaxation/centering, spin-density difference workflow,
  AE density semantics, arbitrary multi-fragment partition, CP2K execution,
  convergence certification, commit or publication is implied.
- Latest validation: 403 tests passed, none skipped, including new menu/workflow
  methods, migrated UI regressions and follow-up parity/cube/naming/navigation cases;
  compileall, CLI version, maintained-text/link and diff checks passed. Includes CLI subprocess and real PTY smoke, data-hash mutation,
  bundle collision/race/rollback, config/replay and shared-grid geometry checks.

## 0.2.8

### Uniform SCF threshold follow-up (version retained)

- Change ENERGY default EPS_SCF from 5e-6 to 1e-6 by explicit user request;
  all supported tasks now default to 1e-6. Apply equally to OT inner/outer and
  diagonalization. Explicit --eps-scf/API/config values still take priority.
- Keep task-dependent EPS_DEFAULT, physical settings and existing generated files
  unchanged. This deliberately differs from Multiwfn ordinary single-point defaults,
  not a claim of convergence or a 1e-6 hartree energy-error guarantee.
- Validation: 346 tests passed, including all-task/SCF/default/override checks.

### Grid, explicit OT, wavefunction backups and comment follow-up (version retained)

- Follow Multiwfn's NGRIDS emission branch: 5 only for effective classic non-SR
  TZVP/TZV2P/TZV2PX-MOLOPT-GTH, omitted otherwise (metadata null). Explicit
  element overrides use actual effective families; custom names are not inferred.
- Always emit OT ALGORITHM: PP STRICT / AE IRAC, including both legacy AE
  auto/native profile names. Manual selections still win; diag emits no OT.
  This all-AE IRAC policy is an explicit user extension, not Multiwfn equivalence.
- Set DFT/SCF/PRINT/RESTART BACKUP_COPIES 0 in all tasks, separately from MOTION
  restart backups. Wavefunction writing stays enabled; existing files are not
  modified by generation. Add effective wavefunction_output metadata.
- Retain only generator/Multiwfn opening comments. Remove explanatory comments
  and inactive restart directives without enabling restart reads. Keep filename
  suggestions in metadata/review (emitted=false). Numerical profile is now v4;
  schema and software versions stay 0.1.0 / 0.2.8.
- Validation: 345 tests passed, including eight additional policy regressions;
  no native calculation. Earlier 0.2.8 fixed-atom work follows below.

- Add optimization main-menu 9 Fixed atoms and CLI --fixed-atoms. Explicit
  1-based indices/ranges (1,3-5,8), off/none/0 clears; default off. Preserve
  existing menu IDs and all unconstrained input defaults.
- Share compact selection parsing and source-bound resolution across CLI, menu,
  config and replay. Reject invalid, duplicate, overlapping or out-of-bounds
  active selections; validate bounds before expanding ranges.
- Emit MOTION/CONSTRAINT/FIXED_ATOMS with COMPONENTS_TO_FIX XYZ and repeated
  bounded LIST lines for GEO_OPT/CELL_OPT. Active constraints currently require
  target 2026.2; ENERGY/ENERGY_FORCE retain but do not emit hidden selections.
- Display the loaded/expanded atom table and warn after source/frame changes:
  indices are retained, never silently remapped. Do not inherit source constraints.
- Explain fractional-coordinate semantics, particularly moving Cartesian positions
  during CELL_OPT, and warn when all atoms are fixed.
- Add settings.fixed_atoms and effective constraints metadata; schema remains
  0.1.0. Older configs default to unconstrained. Keep local source evidence
  distinct from installed/runtime verification; register Multiwfn references.
- Validation: 337 tests passed with no skips, including 22 focused synthetic
  constraint methods; compileall, CLI version, documentation links/text and diff
  checks passed. No CP2K execution.

## 0.2.7

### Restart and optimization-output follow-up (version retained)

- Replace active SCF_GUESS ATOMIC with commented SCF_GUESS RESTART and
  WFN_RESTART_FILE_NAME hints. Names follow PROJECT, .wfn for Gamma/.kp otherwise;
  no restart is read or enabled by generation.
- Emit BFGS/LBFGS TRUST_RADIUS [angstrom] 0.2 for GEO_OPT/CELL_OPT; expose
  --trust-radius / main-menu 133. CG hides/retains but does not emit the value.
- Add optimization trajectory format PDB/XYZ/EXTXYZ via --trajectory-format and
  main-menu -5, default XYZ. EXTXYZ is checked only for target 2026.2.
  Add MOTION/PRINT/TRAJECTORY and MOTION/PRINT/RESTART BACKUP_COPIES 0.
  Explain cell/precision loss and that zero backups does not disable restart writing.
- Record inactive restart_template and effective motion_output in the manifest;
  preserve hidden settings through config, menu and replay. Keep schema 0.1.0.
- Inspect Multiwfn's NGRIDS logic: only ibas 3/4/5 explicitly emit 5.
  Retain the user's separate universal NGRIDS=5 policy and omitted GAPW controls.
- Add 17 focused regression methods; native execution remains unverified.

### Universal five-grid/default-GAPW follow-up (version retained)

- Default NGRIDS to 5 for every basis, including pseudopotential SR. Use one
  shared constant for rendering and metadata; do not infer grid count from names.
- Stop emitting EPSFIT, EPSRHO0, EPSSVD, LEBEDEV_GRID and RADIAL_GRID in both AE
  profiles. Remove the 110/80 override; CP2K defaults now apply. Retain GAPW/ALL,
  core-inclusive electron counts and basis-aware/manual OT algorithm selection.
- Numerical profile_version=3; qs/kind metadata maps are empty and
  cp2k_default_controls records omitted settings, not guessed runtime values.
  CLI/menu descriptions and docs match the reduced profile. No old input rewrite
  or claim that default numerical controls are converged for any property.
- Validation: 298 tests passed with no skips, including all enabled builtin bases
  at NGRIDS=5 and every AE family/profile omitting the five controls. Historical
  regression restores only grid count/library quotes before checking old bytes.

### Earlier 0.2.7 implementation stages (historical)

### All-electron five-grid follow-up (version retained)

- Change AE NGRIDS from 4 to 5 in both auto/native profiles by explicit user
  request. Increment numerical profile_version to 2 for traceability; software
  remains 0.2.7. Rendering/review/JSON agree; PP SR/non-SR policy and requested
  CUTOFF/REL_CUTOFF remain unchanged. No old inputs are rewritten.
- Explain the local auto-profile QS split tolerances and KIND atom-centered grids:
  Multiwfn does not explicitly output these five parameters in ordinary AE setup.
  Their existing values are retained, not removed by inference from a question;
  native omits them. No accuracy/convergence or native-execution claim.

### Input-writing follow-up (version retained by explicit request)

- Emit BASIS_SET_FILE_NAME and POTENTIAL_FILE_NAME without quotes, using the
  shared whole-line filename serializer (literal internal spaces preserved;
  ambiguous comment/injection characters rejected). Physical defaults unchanged;
  default input bytes/hashes intentionally differ by library filename quoting.
- Default to input-only output. Add --write-json / main-menu 132 (off by default)
  for optional provenance JSON. generate_input still returns its manifest in memory;
  write_input's second return value is null when JSON is disabled.
- Permit replacement of existing regular .inp targets only, with staged atomic
  publication and menu confirmation. Refuse source/data aliases, symlinks,
  directories and existing non-.inp results. Optional JSON remains exclusive;
  its collision/serialization/publication failure preserves previous input.
  With JSON off, existing sidecars remain untouched and are warned potentially stale.
- Analysis/export/cube/plot writers and expensive calculation results remain
  protected. No CP2K execution or new dependencies.
- Validation: 295 tests passed with no skips, including 16 focused input-writing
  cases; compileall/version/docs/diff checks passed. Legacy input regression
  confirms only library filename quote removal changes the default text.

### D3 filename fix (version retained by explicit request)

- Fix generated D3/D3(BJ) `PARAMETER_FILE_NAME`: serialize a literal unquoted
  whole-line value rather than a quoted ordinary string. The inspected CP2K
  lchar_t parser can turn the first quote chunk into a blank prefix, triggering
  `The file name < ... dftd3.dat> has leading blanks.` in cp_files.F.
- Keep literal internal spaces and absolute paths. Reject leading/trailing
  whitespace, comment markers and injection characters rather than stripping or
  renaming user paths. The subsequent input-writing follow-up extends this
  whole-line serializer to BASIS_SET_FILE_NAME/POTENTIAL_FILE_NAME too.
- Preserve all methods/physics, analysis/schema/exit contracts and protected
  outputs. This D3 fix did not itself rewrite existing inputs. Add five synthetic path regressions;
  no CP2K execution or all-version parser compatibility certification.
- Validation: 279 tests passed with no skips; compileall, CLI version, local
  documentation links/text and diff checks passed.

### All-electron and OT additions

- Add immutable all-electron ORB choices 50-59: Pople, def2, pob and UZH-PBE-ae.
  Preserve all previously allocated numbers/IDs; split unused reservation 40-59.
- Selecting AE automatically derives GAPW, ALL nuclear potentials, real basis files
  and sum(Z)-charge electron counts. Validate actual ALL occupations/payloads and
  distinguish nuclear charge from pseudopotential q/valence metadata.
- Add versioned `gapw_profile=auto`: five grids (numerical profile v2), explicit native split tolerances,
  angular/radial grids 110/80, FULL_ALL and pob IRAC (otherwise STRICT for OT).
  `native` omits added numerical conveniences, not required GAPW/ALL semantics.
  Preserve user charge/spin, XC/dispersion, cutoff/rel_cutoff, SCF and periodicity;
  review/JSON/warnings disclose derived settings and unverified convergence.
- Add main-menu **110 ALGORITHM**, OT-only IRAC/STRICT with optional auto reset;
  explicit choices override the AE profile. Hide but retain for diagonalization.
  CLI `--ot-algorithm` and replay/config use the same setting and validation.
- Enable audited H-Kr subsets only: 332 basis/nuclear-potential pairs read from
  the supplied local CP2K tree (REVISION git:c92cc08; upstream equivalence not
  inferred from directory name). No coefficients/potential parameters bundled.
- First AE scope: Gamma ENERGY/ENERGY_FORCE/GEO_OPT; no mixed AE/PP, heavy ECP
  branches, AE +U, CELL_OPT/non-Gamma or GAPW density cubes. These are generator
  restrictions, not assertions that CP2K generally lacks these capabilities.
- Default PP input text/physics and protected writes remain unchanged. Generator
  JSON gains electron-model/nuclear-charge/profile fields and two settings;
  schema stays 0.1.0, analysis/CSV unchanged. No CP2K runtime certification.
- Validation: 274 unit/interface tests passed (20 AE/OT methods), no skips;
  compileall/version/docs/diff checks and 10 local reference hashes checked.
  Default PP water input bytes match the preceding committed generator.

## 0.2.6

### Permanent basis registry follow-up (version retained by explicit request)

- Add explicit immutable number/string-ID registry v1, independent of display
  order/filtering and real data aliases. Establish the numbering contract toward
  1.0.0, not a 1.0.0 release. Separate ORB/AUX_FIT/RI_AUX roles; only ORB is selectable.
  Reserve ranges, retain unavailable PBE0 IDs 30-32, and use custom ORB 900.
- Keep classic 1-5 meanings from the requested contract; allocate 6-9 and 20-22
  explicitly. Earlier menu list positions differ and are not silently reinterpreted.
  Accept legacy family-name configs/CLI, persist stable IDs and provide explicit
  legacy-version numeric migration. Registry-v1 metadata disambiguates the two
  editors sharing software 0.2.6; current numeric configs are rejected.
- Add audited SZV non-SR and paired UZH-PBE DZVP/TZVP/TZV2P, each UZH-PBE family
  matching all 71 existing fixed-q presets. Use real PBE/GGA aliases and paired
  potentials, not classic GTH_POTENTIALS renames. PBE0 headers do not enable hybrid
  templates; preserve the anomalous source header and exclude NA placeholders.
- Parse actual supplied basis/potential entries, aliases, q and numerical structure;
  reject header-only/partial/non-finite/conflicting-q entries. Reuse read-only
  hashing, directory discovery and protected writing; accept explicit files and
  CP2K_DATA_DIR. Reject differing alias content and final-library shadowing rather
  than guessing by file order. Emit deduplicated real paths; reject requests that
  need multiple potential files instead of silently merging/replacing protocols.
- Custom 900 accepts literal files/names, shares validation, records unknown basis
  q as unknown/unverified, and does not certify role/physical pairing. Show grouped
  scrolling choices and full pre-write KIND summaries. Record IDs/numbers, final
  names, q, real/requested paths, entry/full hashes and identifiable versions.
  No files yields unverified_template; data_checked never means runtime acceptance.
- Keep default input physics, q, spin/U, cutoff/SCF and analysis JSON/CSV unchanged.
  Schema remains 0.1.0; generator settings now serialize stable basis IDs and gain
  documented registry/source/validation metadata. No new input comment inventory.
- Validation: **254 tests passed, none skipped**, including 38 new registry methods;
  compileall, diff, version and documentation-link/text checks passed. Read-only
  real tagged data checks covered 213 UZH-PBE element/q pairs. Default synthetic-O
  input bytes match commit 229d09d. No CP2K/Multiwfn execution, dependencies added,
  submission, publication, commit or push. See [basis selection](docs/basis-selection.md).

### Initial explicit GGA and basis profiles

- Add native PBEsol/revPBE parametrized PBE and Libxc RPBE (GGA_X_RPBE + GGA_C_PBE).
  RPBE requires an explicit user assertion of target-build Libxc support; the tool
  does not install/probe Libxc or execute CP2K. New profiles require target 2026.2.
- Add TZVP-MOLOPT-SR-GTH, TZV2P-MOLOPT-SR-GTH and TZV2PX-MOLOPT-GTH. Header-only
  catalogs pin tagged v2026.2 URLs/hashes and actual element/q/file availability.
  Expand non-SR DZVP to Cu/Br and TZVP/TZV2P/TZV2PX to Br using UCL entries.
  The SR triple-zeta families cover 54 current preset elements, not H/C/N/O.
  Existing 71-element valence presets stay fixed; Mg-q2 does not replace Mg-q10.
- Add explicit --basis-overrides / menu 128 for element-specific mixed bases.
  Apply overrides to all split magnetic KINDs while preserving atom order, +U,
  charge and multiplicity. No implicit family/q fallback. Emit and independently
  check/hash each required basis library. NGRIDS follows actual KIND bases.
- Prefer checked matched-functional potentials, including B GTH-PBESOL-q3.
  Missing matches require --allow-pbe-potential / menu 129; record each approved
  PBE approximation explicitly. Never fabricate GTH names from new functional labels.
  --libxc-available / menu 130 is an assertion, not verified build compatibility.
- Whitelist none/D3/D3(BJ) per profile after checking the actual PBESOL/REVPBE/RPBE
  reference branches in tagged CP2K sources. Do not substitute PBE damping parameters.
- Retain default PBE/DZVP-SR, 400/55 Ry grids, charge/spin/SCF and protected writers.
  Schema remains 0.1.0 with additive settings, KIND file/potential metadata and
  method_profile source/build/approximation records. Existing single-library
  data_sources keys remain; extra basis sources use basis:<filename>.
- Reinspect Multiwfn outCP2Kinp XC/q-suffix/dispersion branches; record actual
  references/differences and unchanged custom authorization status. Read user
  modc.py only as a UZH migration reference; do not run/copy it or enable an unverified
  rename-based conversion. UZH protocol support was still planned at that stage;
  the registry follow-up above implements only the audited PBE subset.
- Explicit requested version 0.2.6. No Python dependencies added, calculation,
  package release or runtime/scientific certification implied.
- Initial profile-round validation: 216 tests passed, none skipped, including 23 new method/profile test
  methods, current-q family coverage, approvals/build assertions, multi-file headers/
  hashes, wrong-library/q rejection, combined RPBE/+U/AFM/mixed bases, CLI replay,
  menu edit/clear/retained hidden flags and collision protection. Compileall, diff,
  version and local-documentation checks passed.

## 0.2.5

### Parser correctness and shared interface operations

- BUG-1: replace the literal-backslash ENERGY suffix with a complete numeric-token
  boundary. Accept trailing whitespace and whitespace-delimited annotations while
  preserving original evidence lines/hashes. Adjacent garbage, incomplete exponents,
  non-finite values and missing completion/convergence remain rejected or not passed.
  Tests reproduced the old defect before the implementation fix.
- ARC-4: share structure suffix/name aliases, format recognition and reader dispatch
  between structure.py and menu discovery, including case-insensitive POSCAR/CONTCAR.
  Recognition is not content validation; non-XYZ frame restrictions remain unchanged.
- CLI-1: isolate menu_request and derive reserved command names from actual argparse
  registrations. Retain bare/path/--plain behavior; add explicit -- PATH handling for
  option-looking paths. Batch arguments/usage errors still belong to argparse;
  interactive entrypoints still require both stdin and stdout TTY.
- ARC-1: extract export_structure_files into export.py. CLI/menu call the same
  operation and receive paths/warnings directly, without argv round trips or stderr
  parsing. Preserve exact geometry/sidecar content, cell-loss permissions, exclusive
  creation, collision exit codes and multi-file exception rollback.
- Explicit requested version 0.2.5; schema remains 0.1.0. No scientific defaults,
  U-value dictionary, new dependencies, hard-link fallback or calculation execution.
  Remaining review items are planned in docs/roadmap.md, not claimed implemented.
- Validation: 193 tests passed, none skipped; focused boundary/registry/routing/export
  tests, full regression, compileall, diff, version and local-documentation links.
  This is synthetic/software regression, not CP2K runtime/scientific certification.

## 0.2.4

### Scrolling interactive workflow

- Group application actions into Structure/Calculation/Analysis, using continuous
  display numbers and separate stable IDs. Add real formula/atom/cell/angle/PBC
  summaries and full-path details. Unknown periodicity remains Unknown.
- Add independent quality/CUBE check/difference actions. Structure-dependent actions
  can load a file and resume; unsuccessful replacement preserves the prior structure.
- Keep all implemented input options together in one scrolling numbered menu,
  with fixed field numbers, current values, direct edits, compatibility feedback,
  preview/review, and explicit protected writing. Hide pressure outside CELL_OPT,
  padding unless effective PBC is NONE, smearing/empty orbitals for OT, and outer
  SCF for diag. Hidden fields cannot be selected; values are retained and validated.
  Remaining numbers stay fixed. OT review also omits inapplicable occupation fields.
  Remove the intermediate step-based workflow at the user's request; retain 0.2.4
  without an additional version bump.
- Move structure/frame to the header with s/f controls; remove output/project/target
  version from numbered settings. Default output is source-stem.inp; CLI overrides
  remain honored. Align corresponding main-menu IDs to inspected Multiwfn 2026.10.1:
  -7 PBC, -3 density cube, -1 task, 1–4 method/basis/dispersion/SCF, 6 smearing,
  8 k-points, 10 optimizer and 12 pressure. Unsupported upstream entries are omitted;
  remaining local controls use explicit 100+ extension IDs. Generator 0 reviews/
  generates with confirmation; -10 returns. Keep 0.2.4 without a further bump.
- Review includes physical/numerical/output settings, effective basis/potentials,
  source and absolute target paths, warnings, optional full input/replay details.
  Recover from collisions through a new-path prompt without overwriting.
- Add optional Rich ui extra, plain fallback, --plain and NO_COLOR; scrolling folded
  text only, no alternate screen/redraw/clearing. Add textual result statuses and
  distinguish successful parsing from calculation quality.
- Navigation migration: application main 0/q exits; ordinary submenu 0/back returns;
  generator 0 generates with confirmation and -10/back returns; q exits the whole
  session; cancel/Ctrl+C cancels operations; EOF exits cleanly. Parameter zero stays
  valid. Both stdin and stdout must be TTY; redirected menus fail without waiting.
  Use batch subcommands for machine-readable/redirected output.
- Explicit requested version 0.2.4; scientific defaults, batch contracts/exit codes,
  output protection and schema 0.1.0 unchanged. No calculation, publication, or
  CP2K runtime/scientific certification is implied.
- Replace menu 124/125 cell/data controls with actual DFT+U/magnetic initialization.
  Keep --cell/--data-dir CLI/API controls. New opt-in --dft-plus-u/--magnetism flags
  and menu prompts require explicit Ueff/L or UKS/element/atom spin seeds; opposite
  initial moments split same-element KIND labels without reordering geometry.
  Total charge/multiplicity stay unchanged; initial moments are not constraints.
  Ueff uses eV and MULLIKEN projectors, with no guessed U values. New requests are
  restricted to keyword-checked target 2026.2, not runtime-certified. UKS singlets
  also follow spin-density/two-spin empty-orbital rules. Default input text remains
  unchanged; schema 0.1.0 receives additive settings/KIND/reference metadata.
  Keep software 0.2.4 at the user's explicit request.
- Validation: 176 tests passed, none skipped, including a real POSIX PTY menu,
  navigation/state, generation equivalence, conflicts, collisions/rollback,
  independent export/CUBE/quality actions, plain/NO_COLOR/fallback, batch regression,
  and narrow layouts. Compileall, diff, version and local-link checks passed.

## 0.2.3

### English project content

- Translate all maintained Markdown titles/prose and development prompts into
  English, including architecture/schema/roadmap, the original MVP, and third-party
  notices/provenance. Consolidate the original MVP into the roadmap's historical
  planning section and remove the retired standalone file. Preserve original terms
  quotations, citations, scientific
  facts, source hashes, paths, and historical validation records.
- Require English development text by default in all agent templates; honor
  explicit communication-language requests and preserve user/original evidence.
- Keep legacy Boolean aliases through Unicode escapes without non-English
  literals in maintained source. Runtime behavior and input compatibility are unchanged.
- Update to 0.2.3 as explicitly requested; schema remains 0.1.0.
  No CP2K calculations, package publication, or runtime certification are implied.
- Full regression: 138 tests passed, none skipped; compileall, diff checks, and CLI
  version checks passed. Added maintained-language, local-link, English-prompt, and
  legacy-Boolean compatibility checks. Official quotations/source hashes are unchanged.

## 0.2.2

### Interaction changes

- Application title becomes `cp2kkit Main menu`; input editor title is
  `Main menu: current settings`.
- Translate all submenus, field labels, selection/validation prompts, status,
  previews, write confirmations, and cancellation messages into English.
- Menu numbers, operations, defaults, generated content, and overwrite protection
  stay unchanged; legacy Boolean aliases remain accepted.
- Version 0.2.2 was explicitly requested; retain the 0.2.1 format fixes and schema 0.1.0.
  No CP2K execution/runtime certification.
- Full regression: 134 tests passed, none skipped; new checks cover all submenus,
  previews/confirmation, and the application menu's English output.
  Compileall, diff checks, and CLI version checks passed.

## 0.2.1

### Fixes

- Remove floating-point display tails from EPS_DEFAULT and inner/outer EPS_SCF;
  use readable uppercase scientific notation such as `1.0E-12`/`1.0E-06`.
  Preserve custom EPS significant digits and existing numerical thresholds.
- Align CELL/COORD columns at eight decimal places, normalize negative zero,
  and preserve separators for oversized numbers. Add the geometry PBC comment.
  Omit unit keywords as requested, using CP2K's angstrom defaults.
- Generated-structure JSON matches the rounded text; original structure retains
  its precision. Reject cells made singular by rounding.
- Fix version increments C: 0.2.0 -> 0.2.1; A/B, schema 0.1.0, and CP2K target defaults unchanged.
  Geometry text/input SHA-256 changes; existing files are untouched. CP2K was not run.
- Full regression: 132 tests passed, none skipped. Compileall, diff/version checks passed.
  Added exact-format/custom-EPS/negative-zero/large-number/round-trip/singular-cell tests.

## 0.2.0

### Added

- `cp2kkit` opens the application menu; `cp2kkit STRUCTURE` loads a structure first.
  Load/change structures, generate inputs, export extXYZ, and report output quality.
- Standard-library Cartesian GJF/COM, CIF, VASP5 POSCAR/CONTCAR, `.vasp`, and
  `.poscar` readers alongside XYZ/extXYZ/restart.
- With diag+smearing and no explicit override, automatically set
  `ADDED_MOS = max(30, NINT(atom_count/2))`; write alpha/beta values separately for UKS.
- Configurable OT outer limit `--max-outer-scf`, default 20.
- `.agents/prompts/update-version-docs.md`, integrated with development rules,
  feature/Multiwfn templates, following the user's A.B.C convention.

### Defaults and interaction

- PROJECT changes from fixed `cp2kkit` to the structure filename without suffix; override allowed.
- CUTOFF/REL_CUTOFF change from 350/50 Ry to **400/55 Ry**.
- OT inner/outer defaults are **25/20**; diagonalization remains 128.
- Empty orbitals change from fixed 20 to the smearing heuristic, otherwise 0.
- Pressure appears only for CELL_OPT; isolated padding only for effective NONE.
  OT hides smearing/empty orbitals and rejects explicitly requested smearing or
  nonzero empty orbitals instead of silently ignoring them.

### Migration and limitations

- Existing batch commands remain. Application menus require TTY; scripts use subcommands.
- Reproduce old grid/project defaults with `--cutoff 350 --rel-cutoff 50 --project cp2kkit`;
  old OT inner limit with `--max-scf 128`; old diag empty orbitals with `--added-mos 20`.
  Do not pass nonzero empty orbitals to OT.
- GJF charge/multiplicity and POSCAR constraints are source metadata, not inherited
  CP2K settings. CIF requires explicit symmetry or declared P1; partial occupancy/disorder,
  VASP4 without elements, and GJF internal coordinates are rejected.
- The empty-orbital rule is Multiwfn's usual 300 K heuristic, not a guarantee for every
  system/temperature.
- Software becomes **0.2.0**; schema remains **0.1.0**, CP2K target default 2026.2.
- Full regression: 128 tests passed, none skipped; compileall/diff/CLI-version checks passed.
  Consistency tests cover package metadata/module, README/changelog, CLI, and generator.
- No CP2K/Multiwfn calculations. Synthetic fixtures are not scientific results;
  actual software certification and parameter convergence remain unverified.
