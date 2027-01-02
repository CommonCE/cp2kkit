# cp2kkit v0.6.2 architecture

## Design principles

The initial analysis MVP baseline is preserved in
[the archived original MVP baseline](history/roadmap-0.2-0.4.md#original-mvp-planning-baseline).
Later requirements add an [input-generation](input-generation.md) subset.
The [numbering/allocation guide](menu-numbering-draft.md) records implemented
menu layout v1 (introduced in 0.2.9, retained in 0.4.1) plus separately labeled provisional future features.
The current registry contains only implemented entries; no placeholder categories.
No submission system or deferred Bader/REPEAT/NEB post-processing is introduced.

1. **Read-only sources:** analysis never writes back to sources or runs CP2K.
   Only the explicit external thermochemistry operation invokes Shermo.
2. **Facts separate from judgments:** parsers, quality rules, display/export are independent.
3. **Evidence first:** absolute paths, SHA-256, byte sizes, lines, and original text.
4. **Conservative assessment:** null is unknown; unknown/failed/truncated cannot pass.
5. **No implicit selection/restart merging:** sort candidates by name, not time/size guesses.
6. **Exclusive exports by default:** see [safety and reproducibility](#safety-and-reproducibility)
   for the narrow exceptions for ordinary `.inp` generation and standalone PNG rendering.
7. **Minimal dependencies:** standard-library core, isolated optional plotting/Rich presentation, no ASE requirement.

## Optimization criteria and explicit trajectory association (0.4.9)

`parser.py` observes criteria separately from legacy FORCE_EVAL indexing;
`quality.py` treats malformed records and incompatible success evidence
conservatively. `trajectory.py` reuses the XYZ frame reader in `structure.py`,
classifies evidence on one selected output segment, and is shared by CLI and
TUI. Export and viewer code receive only the selected structure, not an entire
trajectory. `plot.py` exports a separate criteria CSV schema and retains the
existing exclusive PNG/CSV/JSON publication path. See the
[optimization observation contract](geo-opt-contract.md).

## Vibrational input task (0.4.3, extended in 0.4.6–0.4.7)

`vibration.py` owns the bounded task policy, numerical presets, source identities
and top-level finite-difference section. `inputgen.generate_input` validates new
requests before method/workflow dispatch, then checks the resolved basis,
constraints and boundary conditions. UKS and pair dispersion reuse the shared
generator paths and validation (0.4.6). The molecular MT preset checks the
emitted orthorhombic cell and displaced atomic envelope without changing
source/user cell or SCF choices; unavailable electronic-density containment is
explicitly unverified. Since 0.4.7, periodic `XYZ` surface partial-Hessian
requests reuse `constraints.py` (`FIXED_ATOMS`, fractional XYZ) with
`POISSON_SOLVER PERIODIC`, `FULLY_PERIODIC T`, skew-cell support and optional
`diag`/Fermi-Dirac smearing at Gamma. Existing geometry/data resolution,
provenance and staged publication remain shared. CLI/TUI expose semantic
settings, not copied science rules; config/replay retain optional requests and
distinguish effective presets. The task explicitly enables native
PROGRAM_RUN_INFO diagnostics at global LOW verbosity without adding output
interpretation or changing force calculations. This module is generation only,
with no task execution or automatic optimization-to-frequency chain. See
[task scope](input-generation.md#molecular-vibrational-inputs-043).

## Vibrational result observations and IR spectra (0.4.4, extended in 0.4.7 and 0.6.1)

`vibration_results.py` owns the bounded CP2K 2026.2 table parser (isolated
molecular and periodic `XYZ` partial-Hessian frequencies plus `VIB|IR int
(KM/Mole)` rows since `0.6.1`), textual completeness, threshold classification,
and deterministic JSON/CSV. `ir_spectrum.py` (0.6.1) adds pure-stdlib
Lorentzian/Gaussian broadening to CSV/JSON with optional Matplotlib PNG export.
See [vibrational results and IR spectra](vibration-results-contract.md).

## Thermochemistry (built-in 0.6.1 and external Shermo 0.4.5/0.4.7)

`thermo_builtin.py` (default since `0.6.1`) implements pure-stdlib RRHO and
Shermo-aligned quasi-harmonic (`grimme` / `truhlar`) thermochemistry for
`ideal-gas` and `vibrational-only` models. `thermochemistry.py` retains the
explicit external Shermo 2.6.2 adapter (`imode=0` / `imode=1`) and read-only
`shermo-read` stdout importer. Both share the same strict CP2K vibration,
single-point smearing/entropy, periodicity, explicit mass, and active-atom
validation gates without running CP2K or invoking Shermo automatically. See
[thermochemistry contract](shermo-thermochemistry.md).

## SCF, restart, and atomic population subdomains (0.6.1)

`scf_settings.py` (`EPS_DEFAULT`, OT `OUTER_SCF`, diagonalization density
mixing, and `FERMI_DIRAC`/`GAUSSIAN`/`METHFESSEL_PAXTON`/`MARZARI_VANDERBILT`
smearing), `restart_settings.py` (independent WFN/MOTION restart writing,
backup counts, and `SCF_GUESS`/`WFN_RESTART_FILE_NAME`), and `population.py`
(opt-in Mulliken/Lowdin/Hirshfeld/LibVori Voronoi print blocks) isolate new
input domains outside `inputgen.py` while keeping `0.6.0` defaults
byte-identical. `population_results.py` provides read-only RKS/UKS `.out`/`.log`
and LibVori `.voronoi` charge-table parsing with exclusive JSON/CSV export.

## Standalone X11 and headless viewer integration (0.4.8, extended in 0.5.1)

`viewer.py` discovers and invokes the optional companion `cp2kkit-viewer`
binary (maintained in a separate standalone repository; discovered via
`--viewer`, `CP2KKIT_VIEWER`, active Python environment `bin/`, or `PATH`) in
the foreground via `cp2kkit view`, explicit CLI `--view`/`--render-png` flags,
and interactive TUI `v`/`p` actions where supported. Headless `--render-png`
invocations bypass X11 `DISPLAY` checks. MO/ESP PNG exports are exclusive;
the direct `view` command forwards viewer options. The optional dependency
floor (`cp2kkit-viewer>=0.1.0`) is separate from the `0.2.1` baseline argument
set and `0.2.2` styling/color-scale options. See the [viewer contract](cube-mo-esp-contract.md#5-companion-viewer-bridge-and-headless-png-contract)
for version and validation limits.
Temporary `viewer-scene` JSON and CP2K input drafts are staged inside
disposable temporary directories and cleaned up automatically on close. Batch
CLI operations remain non-interactive by default; missing viewer binaries raise
`MissingDependency` (exit code 6). The viewer opens all inputs read-only and
never parses CP2K `.out` files or runs calculations.

## Electronic structure, surface, and electrochemistry subdomains (0.6.2)

`electronic_structure.py` (CP2K `2026.2` `&PRINT/&DOS` with `&CURVE`/`&PDOS`/
`&LDOS`, plus `&BAND_STRUCTURE`/`&KPOINT_SET`), `surface_settings.py` (explicit
`213` centering, `920` Bengtsson surface dipole correction, and `612`
work-function prep), and `electrochem_settings.py` (`901`–`903` SCCS
`ANDREUSSI`/`SAA_ANDREUSSI` and `921` explicit-constraint GC-SCF `&SCF/&GCE` +
`&PLANAR_COUNTER_CHARGE`) isolate new input domains outside `inputgen.py` while
keeping `0.6.1` default outputs byte-identical and rejecting missing CP2K
prerequisites explicitly. Read-only pure-Python post-processing lives in
`dos_results.py`, `band_results.py`, and `workfunction.py` (streaming
`v_hartree` CUBE planar average + Fermi level + dual-plateau dipole step), all
exporting exclusive CSV + schema `0.1.0` JSON and optional Matplotlib PNG.

## Optional local MCP adapter (0.5.4–0.6.2, tool contract 1.3.0)

`agent_workspace.py`, `agent.py` (thin facade over `_agent_common.py`,
`_agent_schemas.py`, `_agent_analysis.py`, and `_agent_input.py`),
`_agent_worker.py`, and `mcp_server.py` provide the optional local stdio MCP
surface (`tool-contract 1.3.0`) without adding core dependencies or changing
existing CLI/TUI/exchange contracts. Core modules (`io.py`, `discovery.py`,
`parser.py`, `quality.py`, `structure.py`, `structure_formats.py`,
`vibration_results.py`, `population_results.py`, `thermo_builtin.py`,
`dos_results.py`, `band_results.py`, `workfunction.py`,
`cube.py`, `inputgen.py`, `xtb.py`, `density_workflow.py`) never import Agent
or MCP modules; shared text/stream helpers and the ARC-3 generator pipeline
let the workspace boundary read verified bytes once via Linux `dir_fd` +
`O_NOFOLLOW` into shared domain logic. `mcp_server.py` lazily imports `mcp`
(`mcp>=2.3.0,<3`, exit `6` when absent), stays strictly read-only by default
(**12** read-only tools; `--allow-publish` adds exclusive `cp2kkit_publish_input`),
supports operator-pinned `--cp2k-data-dir` with host-path scrubbing, enforces
fixed budgets, and runs each tool call in a single-flight reapable worker
subprocess (`_agent_worker.py`). See [Agent MCP contract](agent-mcp-contract.md).

## Producer and consumer responsibilities

cp2kkit is an independent producer of CP2K domain data and evidence, not an
internal component of any downstream workflow platform. Its public Python API,
CLI and exchange schema must be useful to independent consumers.

- **cp2kkit owns:** CP2K output/settings and supported structure-format parsing;
  energy, convergence, method/spin and structure-source semantics within documented
  limits; units, source fingerprints and line evidence; generic API/CLI contracts.
- **Consumers own:** private business models, workflows and interfaces; links to
  their internal run/artifact objects; databases, persistence, queries and import
  policies; mappings from generic cp2kkit fields into those internal models.
- Consumer primary keys, database fields, ledgers and business states do not belong
  in the public exchange contract. A core `Run` is a parsed-output domain object,
  not a downstream database entity or an assertion of process success.
- Public installation and tests must work without an adjacent consumer repository,
  private fixtures, databases or credentials. Examples and adapters reuse public
  interfaces rather than adding consumer-specific dependencies to the core.

Project independence does not change third-party provenance, citations or terms;
see [third-party notices](../THIRD_PARTY_NOTICES.md). It does not establish
redistribution permission or assign a project license.

Public integration semantics are indexed in [consumer contracts](contracts.md).
Feature contracts describe existing interfaces, not a second validation layer
or private consumer model; executable baselines remain consumer-independent.

## Modules and dependency direction

```text
cli.py
 |-- discovery.py -- io.py / errors.py / output_records.py
 |-- parser.py ----- models.py / io.py / output_records.py / output_settings.py
 |-- quality.py ---- models.py / output_records.py (facts -> rules)
 |-- export.py ----- structure.py / io.py / models.py / quality.py (shared structure export/CSV)
 |-- structure.py -- models.py / io.py (independent geometry)
 |-- plot.py ------- export.py / quality.py / optional matplotlib
 |-- trajectory.py - parser.py / quality.py / structure.py (explicit frame association)
 |-- main_tui.py --- input_tui.py / structure.py / export.py (menu/load/grouped analysis adapters)
 |-- vibration_results.py -- parser.py (helpers) / models.py / io.py (frequency + IR intensity observations)
 |-- ir_spectrum.py -------- vibration_results.py / models.py / io.py / optional matplotlib (Lorentzian/Gaussian IR broadening & PNG)
 |-- thermochemistry.py ---- vibration_results.py / constraints.py / parser.py / quality.py / structure.py / models.py / io.py / errors.py
 |   Explicit external Shermo 2.6.2 thermochemistry (imode=0 and imode=1); read-only import of existing stdout.
 |-- thermo_builtin.py ----- thermochemistry.py / vibration_results.py / constraints.py / parser.py / quality.py / structure.py
 |   Pure-stdlib RRHO and quasi-harmonic (Grimme / Truhlar) thermochemistry (ideal-gas and vibrational-only; default CLI backend).
 |-- population_results.py - parser.py (helpers) / models.py / io.py (read-only Mulliken/Lowdin/Hirshfeld .out and LibVori .voronoi parser)
 |-- dos_results.py -------- parser.py / cube.py / models.py / io.py / optional matplotlib (read-only .pdos/.dos/.bs DOS broadening, CSV/JSON/PNG)
 |-- band_results.py ------- parser.py / structure.py / cube.py / models.py / io.py / optional matplotlib (read-only .bs band structure & VBM/CBM/gap, CSV/JSON/PNG)
 |-- workfunction.py ------- cube.py / parser.py / models.py / io.py / optional matplotlib (streaming v_hartree planar average, Fermi level, dipole step, CSV/JSON/PNG)
 |-- structure_formats.py (strict GJF/CIF/POSCAR; lazy dispatch from structure.py)
 |-- input_tui.py -- input_editor.py / inputgen.py / structure.py (TTY navigation/fields)
 |-- input_editor.py -- menu_registry.py (category/direct routing, aliases, drafts; same generator/writer)
 |-- presentation.py (scrolling text, optional Rich; no batch rendering)
 |-- inputgen.py --- structure.py / spin_settings.py / method_profiles.py / scf_settings.py / restart_settings.py / population.py / electronic_structure.py / surface_settings.py / electrochem_settings.py / models.py / io.py
 |   |-- scf_settings.py (EPS_DEFAULT, OUTER_SCF toggle, density mixing, and FERMI_DIRAC/GAUSSIAN/METHFESSEL_PAXTON/MARZARI_VANDERBILT smearing)
 |   |-- restart_settings.py (independent WFN/MOTION restart write switches, backup counts, and SCF_GUESS/WFN_RESTART_FILE_NAME controls)
 |   |-- population.py (opt-in Mulliken/Lowdin/Hirshfeld/LibVori Voronoi print controls with explicit Hirshfeld-I and RESP caveats)
 |   |-- electronic_structure.py (CP2K 2026.2 &PRINT/&DOS [&CURVE/&PDOS/&LDOS] and &BAND_STRUCTURE [&KPOINT_SET])
 |   |-- surface_settings.py (213 centering, 920 Bengtsson surface dipole correction, 612 work-function prep)
 |   |-- electrochem_settings.py (901-903 SCCS ANDREUSSI/SAA_ANDREUSSI and 921 explicit-constraint GC-SCF &GCE + &PLANAR_COUNTER_CHARGE)
 |   `-- vibration.py -- functional_registry.py / basis_registry.py / structure.py / errors.py
 |       Molecular and periodic partial-Hessian finite-difference task validation, presets and rendering; no execution.
 |-- xtb.py -- xtb_versions.py (GFN model/backend/count/data policy; tagged-version syntax and sources)
 |-- functional_registry.py (shared XC definitions/aliases, exact-exchange/nonlocal/build/dispersion/scope policy)
 |-- hybrid.py (shared HFX validation/operator/radius/data provenance and direct/RI rendering; no executor)
 |-- ri_hfx.py (bounded Gamma RI controls/AUTO_BASIS/metric identity and hybrid acceleration policy matrix)
 |-- admm.py -- auxiliary_basis.py (bounded projection/purification/correction and independent AUX_FIT registry)
 |-- auxiliary_basis.py -- basis_registry.py / basis_resolution.py / cp2k_data.py (checked auxiliary q/payload, final ORB/AUX file union)
 |-- method_profiles.py -- functional_registry.py / basis_resolution.py / data_catalog.py (XC, approvals, per-element resolution)
 |-- basis_registry.py (immutable allocated numbers/string IDs, roles/status, explicit legacy migration)
 |-- basis_resolution.py -- basis_registry.py / cp2k_data.py / data_catalog.py (ORB/potential protocol checks)
 |-- cp2k_data.py -- io.py / structure.py (actual aliases, selected payload/q checks, paths/hashes/ambiguity)
 |   Basis/potential/D3/nonlocal-kernel whole-line filenames use literal unquoted serialization.
 |-- basis_ui.py -- basis_registry.py / cp2k_data.py (one grouped scrolling basis-value list)
 |-- data_catalog.py (header-only names/q/files and pinned official source hashes)
 |-- all_electron_catalog.py (audited AE subsets, local reference identity; no parameters)
 |-- gapw.py (versioned derived numerical setup; explicit OT overrides win)
 |-- constraints.py (compact fixed-atom parsing, bounded active expansion, keyword evidence)
 |-- cube_output.py (2026.2 GPW Gamma potential/orbital print gates, metadata and child sections; no executor)
 |-- density_workflow.py -- inputgen.py / io.staged_files (whole/A/B bundle, shared generator, explicit mapping)
 |-- spin_settings.py (explicit Ueff/L parsing, collinear atom seeds, stable KIND splitting)
 |-- cube.py ------- models.py / io.py / structure.py (units; streaming checks/differences/grid alignment)
 |-- cube_mo.py ---- cube.py / io.py / models.py (streaming MO normalization, IPR, histogram iso, |\psi|^2/planar export)
 |-- cube_esp.py --- cube.py / io.py / models.py / structure.py (ESP sign/unit conversion, planar profiles, 2-slab MT Politzer surface)
 |-- cube_profile.py -- cube.py / io.staged_files (native-grid plane means/integrals; no charge partition)
 `-- viewer.py ----- io.py / errors.py / structure.py (foreground X11 and headless PNG launcher for cp2kkit-viewer)

mcp_server.py (optional cp2kkit-mcp entry; lazy mcp SDK, framed stdio, worker lifecycle)
 |-- agent_workspace.py -- io.py / discovery.py / errors.py (Linux dir_fd/O_NOFOLLOW boundary & budgets)
 |-- agent.py ------------ _agent_common.py / _agent_schemas.py / _agent_analysis.py / _agent_input.py (SDK-free facade & dispatch)
 |   |-- _agent_common.py  (constants, budgets, envelopes, argument/redaction helpers)
 |   |-- _agent_schemas.py (declarative JSON schemas, settings allowlists, ToolSpec registry)
 |   |-- _agent_analysis.py -- agent_workspace.py / discovery.py / parser.py / quality.py / structure.py / vibration_results.py / cube.py / population_results.py / thermo_builtin.py / dos_results.py / band_results.py / workfunction.py
 |   `-- _agent_input.py ----- agent_workspace.py / inputgen.py / density_workflow.py / structure.py
 `-- _agent_worker.py ---- agent.py / agent_workspace.py (internal one-shot pass_fds worker)

models.py: data model/schema version
io.py: strict reads, hashes, stable JSON, exclusive outputs
errors.py: domain exceptions/machine-readable exit codes
__main__.py / pyproject.toml: module/console-script entry points
```

Conventional src layout. No plugins, database, workflow engine, or configuration
framework yet; avoid complexity exceeding MVP value.

## Offline CUBE validation example (0.4.1)

`examples/cube-validation/audit.py` composes `parser.parse_output`, `cube.check_cube`,
structure constants and `io.staged_files`; it is not imported by the package CLI.
It reads explicit preparation/run paths and supplied accounting/process captures,
never contacts a scheduler or launches programs. Example-local recognition of OT
virtual blocks and saved sacct rows preserves line/hash provenance and unknowns.
The core parser/schema is unchanged; independent clean-exit evidence does not
become scientific validity or overwrite preparation identities. Full real results
stay outside Git; selected excerpts and synthetic fields cover regressions.
See the [example contract](../examples/cube-validation/README.md) and
[closeout boundaries](closeout-0.4.1.md).

## Hybrid hardening (0.3.5)

The shared hybrid module separates absolute checked source identities from runtime
data names. Only automatic files resolving to the same source under the selected
data root are rebased; explicit file overrides are not. Source/data publication
protection still uses absolute evidence, including hardlink checks. HSE06 range
preflight solves the documented screening equation and compares with rounded-cell
face spacing; its estimate is never a runtime observation or model repair.
Input generation explicitly enables FORCE_EVAL/PRINT/FORCES for hybrid
ENERGY_FORCE, independently of the retained global LOW verbosity. No execution,
stderr ingestion, scheduler integration or automatic SIGSEGV recovery is added.

## Density input bundle (0.2.9)

inputgen dispatches enabled workflows to density_workflow; that module calls the
same generator for each component with the workflow flag disabled. It does not
contain another chemistry parser/renderer. Resolve the whole geometry and derived
numerical defaults once, then select fragment subsets without centering or cell
reconstruction. Filter per-element requests to present atoms and explicitly map
magnetic @whole selectors to local indices. Compare selected per-element basis,
potential and source identities. Lock whole NGRIDS=5 when applicable; requested
common grids are not proof of matching produced CUBEs.

The ordinary generator manifest remains complete, extended with component manifests
and mapping; settings/replay/config remain semantic. CSV mapping is mandatory for
the bundle, JSON optional. bundle_paths is shared by writer, CLI and TUI. The
workflow reuses io.staged_files to preflight, stage and publish exclusively, rolling
back only owned inodes on ordinary errors/interrupts. No existing bundle input is
replaceable; no crash-atomic multi-file guarantee, calculation or subtraction.
See [workflow/schema](schema.md#generated-input-json-menuworkflow-additions-software-029).

## Result pipeline

```text
output/directory -> deterministic selection -> line format matching -> Run/Segment/Quantity/Evidence
                                                                     |-> quality_report
                                                                     |-> JSON/long-form CSV
                                                                     `-> PNG/data CSV/manifest
```

- `output_records.py` shares CP2K record signatures across discovery, parsing
  and quality. Full start banners and non-increasing optimization/MD steps
  split segments; full end banners record completion, not process exit.
- Energies retain record indices and nullable calculation steps.
- ENERGY records accept explicit `[a.u.]` or `[hartree]` labels (case-insensitive);
  both are stored as hartree without numerical conversion. Other units remain
  unsupported. Values require a complete numeric token followed by whitespace or line end.
  Whitespace-delimited annotations are accepted; adjacent garbage/incomplete exponents
  are not prefix-parsed. Evidence retains the entire original line and byte hash.
- Associate each energy with the preceding SCF summary, never the previous step's success.
- Each energy adds step-line and pending SCF-summary evidence. Multiple summaries
  are marked ambiguous rather than claiming a unique SCF association. Unsupported
  records retain step/SCF context and consume pending summaries too.
- Segment last_observed_energy is a full Energy observation; legacy final_energy
  remains its Quantity. Neither establishes the final optimized state. No final
  candidate or structure-matching engine is implemented.
- Historical SCF failures remain evidence even after recovery.
- Do not infer process exit codes or charge/spin from total energies.
- Preserve original settings strings and ordered settings_records (including
  duplicates); output_settings.py normalizes only exact printed charge,
  multiplicity, spin-treatment and GPW/GAPW QS-method labels with per-field status
  and sources. Conflicts/unsupported records remain unknown and generate warnings.
  uks comes only from the printed spin branch, not multiplicity or electron counts.
  Cross-input merging and complete model reconstruction remain future work.
- Normalized settings describe observations in a segment, not a proven settings
  identity for each energy/FORCE_EVAL. They do not alter the existing text-quality
  rules or certify model fitness.

Positive quality requires normal completion, final electronic convergence, SCF
convergence associated with the final energy, an energy, supported run type, and
no errors/historical SCF failures. GEO_OPT/CELL_OPT also need geometry success evidence.
Maximum-step failures override generic geometry-end markers. An explicit `NO`
flag on the last step with criteria blocks positive quality even when incomplete
flags leave the aggregate null.

## Structure pipeline

```text
XYZ/extXYZ/restart/GJF/CIF/POSCAR -> Structure (angstrom/cell/PBC/source)
                                  |-> extXYZ (preferred, preserves cell)
                                  `-> plain XYZ (known cell loss requires permission)
Both exports also write a complete structure JSON sidecar through
export.export_structure_files(Structure, output, fmt, allow_cell_loss), returning
output/sidecar paths and structured warnings. CLI and menus call this same operation;
the menu no longer imports cli, constructs argv or extracts warnings from stderr.
Existing exclusive creation, cell-loss permission and exception rollback are retained.
structure_format/is_structure_path share the suffix/name aliases used by reader
dispatch and menu discovery. Recognition does not validate file contents.
```

Support explicit vectors or ABC/ALPHA_BETA_GAMMA, UNIT, SCALED, KIND/ELEMENT.
Do not guess labels, drop damaged final frames, or expand CP2K preprocessing.

## Input-generation pipeline

```text
structures -> Structure + InputSettings -> prepare_input (read-only plan)
           -> render_input (deterministic text) -> build_manifest (schema 0.1.0)
           -> plan_output_files / publish_input -> new input/JSON
```

Since `0.6.0` (**ARC-3**), `inputgen.py`, `xtb.py`, and `density_workflow.py`
separate validation and data resolution (`prepare_input` returning frozen
`DFTInputPlan`, `XTBInputPlan`, or `DensityDifferencePlan`) from deterministic
text rendering (`render_input`), schema `0.1.0` manifest assembly
(`build_manifest`), and protected publication (`plan_output_files`,
`protected_source_paths`, `publish_input`). Draft validation (`input_editor.py`)
and Agent preview/publication (`agent.py`) share this same pipeline without
constructing full input text merely to validate, while `generate_input` and
`write_input` retain their exact public signatures and byte-identical outputs.

functional_registry defines the 15 non-hybrid profiles plus six hybrid profiles, aliases, exact XC
components/native shortcuts, build/dispersion requirements and intrinsic nonlocal
assembly. It is dependency-light and shared by basis policy, CLI, TUI and generation,
not a parallel generator. method_profiles resolves explicit XC branches, per-element basis overrides and fixed-q
catalog entries; inputgen still orchestrates physical validation, rendering and
protected writes. Multiple basis files are emitted/checked independently. Matched
potentials are preferred; explicit approval is required for a GTH-PBE approximation.
RPBE, all meta-GGAs and BEEF-vdW (native shortcut using Libxc PW92) require a
user Libxc-build assertion, not runtime/build detection. Meta-GGA/nonlocal scope
is GPW Gamma ENERGY/ENERGY_FORCE/GEO_OPT without +U. Required nonlocal terms
are separate from additional pair dispersion. Kernel source bytes/hashes and
emitted filenames are recorded separately from runtime/numerical validation;
CDD compares whole/A/B nonlocal identity before protected publication. Method
metadata distinguishes catalog references from installed-data hashes and preserves
actual potential library identity. No generic input-rewriting migration is introduced.
hybrid.py validates explicit HF controls and resolves direct-four-center HFX
operator/radius/resources and optional t_c_g.dat byte provenance. inputgen renders
its HF section alongside ordered native XC parameters or Libxc components.
resolve_functional requires explicit PBEh fraction and derives a single effective
profile for XC/HF/metadata, without mutating the shared registry. M06-2X shares
the kinetic-energy-density flag/warnings with the semilocal meta-GGAs. Its D3
reference M062X is separate from canonical profile ID M06-2X. No extra Libxc
semilocal scaling or automatic exact-exchange inference is introduced. Hybrid
scope is target 2026.2, GPW classic MOLOPT/UCL, Gamma, NONE/XYZ,
ENERGY/ENERGY_FORCE/GEO_OPT without +U/smearing. Periodic global hybrids use
face-spacing-bounded truncated Coulomb; isolated ones use full Coulomb; HSE06
uses matching XC/HF omega=0.11 bohr^-1. ADMM is separately opt-in for
PBE0/HSE06 since 0.3.4. Version 0.3.5 separately enables PBE0/HSE06 Gamma
RI-HFX through ri_hfx.py. Version 0.3.6 combines ordinary ADMM and RI only
for PBE0 GPW Gamma NONE RKS OT ENERGY / metric HFX, without explicit magnetism
or CDD. UZH-PBE0 remains excluded. Existing density/CDD and staged publication are reused. HF control
edits at menu 120 share CLI/config/replay semantics; inactive nondefault requests
fail rather than silently disappearing. Defaults add no HF section to pure DFT.
ADMM assembly lives in admm.py, not the XC definitions or HF operator resolver.
It retains the direct four-center backend but uses the smaller AUX_FIT basis.
Solver-derived purification is explicit in the effective model, never a solver
repair. auxiliary_basis.py owns separate immutable 200-203 IDs/numbers using
the existing BasisOption/AUX_FIT role and Libraries Gaussian parser; ORB choices
are unchanged, RI_AUX remains rejected. Actual ORB/AUX source files are mandatory,
with selected-entry/q checks and duplicate checks across the final emitted union.
Only used files are emitted, deduplicated, hash-recorded and writer-protected.
Kinds carry aux_fit metadata; CDD compares per-element auxiliary identity and
global ADMM settings as well as HFX identity. No calculation is invoked.
RI-HFX requires actual ORB sources and delegates auxiliary construction to
CP2K via AUTO_BASIS RI_HFX, with SORT_BASIS EXP. With ordinary ADMM the parent
is AUX_FIT: inputgen passes the already resolved auxiliary records to ri_hfx,
which checks complete parent identity and records it without duplicate parsing.
Static combination gates live in validate_ri_hfx; resolved spin/magnetism/PBC
are checked by resolve_ri_hfx. Existing method gates retain GPW/classic/Gamma
and no +U/smearing policy. density_workflow rejects combination CDD at entry,
before component generation or publication. Stage 2 resolves explicit
admm_variant=ADMMS in admm.py to charge-constrained projection/NONE/MERLOT,
with DEFAULT correction. It is bounded to isolated PBE0 RKS OT ENERGY with or
without HFX-metric RI; resolved PBC/spin are checked before auxiliary resolution.
The default BASIS_PROJECTION variant and old config meaning are retained; no
variant follows automatically from RI. Expanded keywords avoid ADMM_TYPE override
semantics. The RI basis role is distinct from
AUX_FIT/RI_AUX; no manual RI library resolver or new basis numbers are introduced.
The effective hfx object carries RI basis size/parent/metric identity, tensor
filtering and batching; the existing CDD HFX equality check covers these fields.
Default RI metric HFX inherits the shared operator/omega/radius; explicit
TRUNCATED has a required independent radius, bounded using emitted-cell face
spacing for XYZ. All RI operators resolve/protect the shared T_C_G_DATA table
because RI initialization checks it even without truncation. Full-path threshold
metadata separates explicit input, source-derived QS precision and native RI
defaults; qs_eps_default is shared with rendering. None is runtime evidence.
HF/MEMORY is omitted
under RI and effective direct-only resources are null; nondefault retained
hf_memory is rejected. Hybrid manifests include a generator-policy capability
matrix, not executable/build detection. All interfaces share these checks.

Do not inherit original electronic settings. Unknown PBC, electron/spin conflicts,
and unsupported combinations are rejected. Element presets explicitly match
basis/potential valence counts; optional local data checks verify names/hashes.
Omitted whole-system multiplicity resolves from selected PP/AE electron-count parity
minus charge (even 1, odd 2); explicit values are preserved. This is not a prediction
of ground-state spin. Default UZH references use portable BASIS_MOLOPT_UZH /
POTENTIAL_UZH aliases, while resolved paths/hashes and emitted_data_files remain
separate manifest evidence. Explicit data-file overrides are preserved.
No calculation or Multiwfn/adjacent-source dependency.

The initial registry-v1 follow-up retained software 0.2.6 by explicit user request. Basis
numbers are permanent allocated IDs, not tuple positions; stable strings are
persisted in settings/replay. Legacy names are normalized at boundaries, numeric
migration needs explicit legacy version information, and registry-v1 configs never
infer old positions from software 0.2.6 alone. Actual files override header catalogs;
missing/ambiguous/q-incompatible entries are rejected without physical repairs.
All emitted libraries are checked for cross-KIND alias shadowing. One potential
file must represent all KINDs; no automatic library merge/replacement is performed.
[The basis guide](basis-selection.md) specifies source precedence, UZH-PBE pairs,
custom 900, unknown-q/templates and unavailable/retired/reserved roles. Auxiliary
roles are modeled separately but not selectable. Selected-entry data checks and
recognized reference pairs are separate from native acceptance and scientific fitness.

The line-oriented input editor maintains drafts, performs local type/range checks,
and rechecks changes through the shared generator without repairing physical conflicts.
menu_registry owns full IDs, category, aliases, semantic key, label and editor;
shared visible_fields rules provide applicability. Main, category and direct
routes all dispatch the same entry/editor/state, including source/data/output
controls. Category 0/back returns without publication; edits and read-only previews
return to their origin. Generator-main 0 invokes the shared validator/writer directly,
without review/confirmation; w reviews first and requires explicit y/yes. Successful
generation returns immediately without a pause. Automatic TUI output naming follows
the source stem and CDD toggle (.inp / -CDD.inp), unless explicitly overridden.
Function layout v1 is independent of immutable basis registry v1 and atom indices;
value prompts do not dispatch function IDs. Old 0.2.8 extension numbers migrate
explicitly, without ambiguous aliases or changes to semantic CLI/config fields.
Hidden requests remain retained and scientifically validated. Presenter handles
folding/optional Rich, Menu handles prompts, and editor/application dispatch the
existing business APIs. Source/frame changes warn about retained atom selections,
never remap identities. Collision recovery can choose a new target.
Complete batch calls stay noninteractive; stdin/stdout TTY are required for menus.
Bare cp2kkit/cp2kkit STRUCTURE opens the grouped application menu. cli.menu_request
handles this syntax separately from batch parsing; command names come from actual
argparse registrations, not a second list. A single unknown word retains path
semantics. -- PATH (optionally preceded by --plain) treats PATH literally, including
leading hyphens; invalid mixed arguments still go through argparse usage errors.
Both streams must still be TTY. --plain/NO_COLOR
disable styling. EOF/q exits the session; Ctrl+C cancels an operation (exits at main).
Default physical settings are unchanged. Library filenames are now unquoted;
JSON is opt-in (501/--write-json), existing regular .inp replacement is permitted.
write_input returns (input_path, nullable_json_path, warnings). Optional JSON is
completed before input publication, so its collision/failure preserves old input.
Sources/data/symlinks and all other output workflows remain protected. IDs 112/103 request
explicit Ueff/L and collinear magnetic initialization; 210 edits orthorhombic cell
lengths, 230-234 edit data sources, also accessible in the basis chooser. spin_settings validates and maps element/atom selectors without changing
charge/multiplicity or source geometry. Split KIND labels retain ELEMENT-specific
basis/potential/U. Only target 2026.2 is checked for these opt-in features. The 0.2.6 GGA/basis profiles
also require target 2026.2. Menu 221 configures explicit element basis overrides;
114 approves unmatched-functional PBE potentials; 113 asserts target Libxc support.
114/113 follow functional applicability while preserving hidden values. NGRIDS uses
shared resolve_ngrids over actual effective basis IDs: only classic non-SR
TZVP/TZV2P/TZV2PX emit 5; others omit it and record null.
Menu 324 configures OT IRAC/STRICT (hidden/retained for diag); 225 selects the
legacy AE auto/native names (same explicit IRAC default). PP OT explicitly
emits STRICT; manual selections override either model. Electron-model classification precedes spin validation.
AE uses Z rather than PP valence, with null PP q/valence fields. Effective GAPW
settings (numerical profile v4) omit explicit QS split tolerances and KIND atomic
grids in both auto/native modes. Empty qs/kind and cp2k_default_controls record
this omission without guessing runtime values. Other settings are rendered by the
same generator, and disclosed in review/JSON. No automatic physical-state repair. Schema 0.1.0 gains additive raw settings, generated
KIND mapping, method/catalog/file identity and reference metadata.

Restart hints, motion output and radius handling also live in inputgen, not in
CLI/TUI forks. Trajectory format (-5) is visible for GEO_OPT/CELL_OPT; radius
(403) only for BFGS/LBFGS optimization. Hidden requests persist in settings/replay;
restart_template and motion_output distinguish hints/raw requests from emitted
controls. Restart filenames derive from resolved PROJECT and Gamma/non-Gamma
naming, not the .inp output path. Suggestions remain metadata/review only, not
commented input directives. Only generator/Multiwfn header comments remain.
SCF and MOTION explicitly disable restart backups, not restart writing. No restart
is opened by generation.

Menu 9 / `--fixed-atoms` applies to supported optimization tasks and is also
used (and required) by the bounded 0.4.7 periodic surface partial-Hessian
vibrational workflow; it delegates to `constraints.py` and the same `inputgen`
writer, while remaining inactive and unemitted outside supported optimization
and surface-vibration tasks. Selections stay compact until checked against the
active loaded structure; repeated LIST lines keep emitted input bounded.
Source/frame changes retain indices with a warning, never infer identity
remapping. Explicit fractional XYZ constraints and inactive requests are
distinguished in metadata. No source/POSCAR constraints are implicitly inherited.

## GFN-xTB dispatch (0.3.1)

InputSettings.method defaults to DFT, preserving old configs/default text.
generate_input dispatches xTB to xtb.py before GPW/GAPW electron/basis resolution;
xTB never calls BasisResolver or GPW density generation. resolve_geometry and
motion_lines remain shared with DFT; write_input retains its source/data/staged
publication protections. Model electron counts, intrinsic dispersion, native
parameter hashes and tblite build assertion/accuracy are explicit, not a second
interpretation of GTH q. xtb_versions.py pins tagged 2024.2-2026.2 capabilities
and source hashes; unsupported model/version pairs fail before publication.
Legacy/new parameter filenames and tblite activation/mixer/accuracy layouts stay
separate. OT remains available for GFN1; GFN2 OT generation is gated by the shared
version profile to target 2026.2 only as a conservative compatibility policy. Legacy targets
2025.2/2026.1 require explicit diag; unsupported default/explicit/retained OT fails
in the shared generator before publication, without changing SCF choices.
The 2025.2 gate is conservative, not native validation. gfn2_ot_enabled records
generator policy, not build detection. convergence_control/accuracy_role describe
OT versus native SCC semantics.
No parameter coefficients or external process is used.

Chooser 1/110 appends upstream xTB 30/31/32 while retaining old DFT positions.
140/141/142 share semantic model/build/accuracy fields, CLI and replay. Hiding an
inapplicable field never clears it; generation rejects conflicting nondefault
DFT/density requests. xTB review uses model semantics, never claims a GPW basis,
Poisson solver or installed backend version. Initial scope and manifest branch
are described in [generation](input-generation.md#gfn-xtb-methods-031) and
[schema](schema.md#generated-input-json-gfn-xtb-branch-software-031).

## Potential and orbital output (0.4.1)

InputSettings, CLI, config/replay and menu 601/607-610 share cube_output.py.
Raw request checks run before method/workflow dispatch, so hidden xTB requests
cannot disappear. Effective checks use the resolved electron/spin model and SCF
settings. The single DFT/PRINT wrapper combines enabled density, potential and
orbital sections with shared stride and final-step cadence. No default solver,
occupation, physical model, filename or hybrid scope is changed. Potential
metadata records the native opposite-to-ESP sign; orbital metadata records
amplitude units and per-spin counts, never verified virtual-state convergence.
CDD components inherit explicit output requests through the existing generator;
a component failing the same scope/count checks prevents bundle publication.

## Cube pipeline

```text
CUBE -> CubeReader (header/streamed scalars/byte hash) -> statistics -> check JSON
aligned density streams -> subtraction/statistics -> staged cube/JSON -> exclusive publication
orbital amplitude CUBE -> cube_mo -> O(1) moments/scaled IPR/histogram -> staged |\psi|^2/CSV + sidecars
potential [+ density] CUBEs -> cube_esp -> sign/unit/planar/2-slab MT -> staged ESP cube/CSV + sidecars
MO/ESP CLI: output + DISPLAY preflight -> analysis/snapshot artifacts -> checked PNG render -> CLI JSON -> optional GUI
```

CubeOptions states producer/spatial/scalar meaning; unknown is not electron count.
Bohr-normalized grids provide comparisons; scalar unit conversion does not move
samples. No registration/interpolation. Different atom counts are valid; preserve
AB atom fields. Step-vector determinant gives voxel volume.
io.staged_files preflights, stages in the same directory, and publishes exclusive
hard links. Rollback removes only outputs still owned by the operation. MO/ESP
CUBE and CSV sidecars describe analysis, not later viewer results. The separate
render phase checks analyzed CUBE hashes before launch and original rendered
input hashes after a successful PNG render; final CLI JSON can include the
verified PNG metadata. These phases are not a single transaction: render errors
can leave analysis sidecars and earlier verified batch PNGs, and a late GUI
error can leave final JSON as well. DISPLAY is preflighted only for `--view`.
See [cube guide](cube.md) and [MO/ESP contract](cube-mo-esp-contract.md) for formats/physics/validation.

## Safety and reproducibility

- No current-time metadata in normal JSON/CSV: identical inputs/paths stay reproducible.
- Hash raw bytes; moving files changes paths, not content hashes.
- Lines/energy/SCF record indices are 1-based; segments 0-based.
- Plot manifests record PNG/CSV hashes, axes, parsed data, and quality.
- Multi-file rollback is supported; power-loss transaction atomicity is not promised.
  Exclusive publication (analysis exports, JSON sidecars, CDD bundles, and
  derived CUBEs/PNGs) must never overwrite existing targets; the only narrow
  exceptions are atomic replacement of an existing regular `.inp` target in
  ordinary single-input generation (never sources, data files, or symlinks) and
  explicit `--overwrite` for regular PNG targets in standalone
  `cp2kkit view --render-png`.
- Schema changes update docs/tests; do not add large scientific binaries/results.

## Validation strategy

Standard-library unittest covers normal/truncated/nonconverged outputs, zeros,
exponents, provenance, ambiguity/duplicate outputs, restart segmentation,
cell/PBC/unit round-trips, damage, collisions/rollback, and plot-data consistency.
Evidence is **synthetic format regression**, not actual CP2K version certification.
A real-file version matrix remains a release prerequisite.
