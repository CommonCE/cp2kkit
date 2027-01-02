# Exchange schema v0.1.0

Toolkit exchange exports include `schema_version: "0.1.0"` at the top level.
Plain settings mappings are requests, not exchange exports; selected-field
expectations are test artifacts, not complete exports. See the
[public contract index](contracts.md).
NaN/Infinity are prohibited. Unknown JSON values use null, CSV uses empty fields;
actual zero values remain zero.

## Version policy and 0.4.2 contract review

Software version and exchange version are independent. This round uses the
user-assigned software 0.4.2, not the unpublished 0.5.0 proposal. Schema remains
0.1.0: parser identity, observation evidence and normalized settings are optional
additions; legacy fields/types/meanings and CSV columns are retained. Consumers
must ignore unknown keys and tolerate new keys being absent from older producers.
A renamed/removed/reinterpreted field would require a separate schema-version
and migration decision, rather than silently reusing this contract. Conservative
text-quality fixes are documented separately from schema compatibility.
Structure and generated-input contracts are not changed by this batch.

## Thermochemistry: built-in (0.6.1) and external Shermo (0.4.5, extended in 0.4.7)

- **Built-in (`operation: "builtin_thermochemistry"`, `backend: "builtin"`,
  default since `0.6.1`):** uses schema `0.1.0` and reports `thermo_model`
  (`"ideal-gas"` or `"vibrational-only"`), `standard_state`, `temperature`
  (`K`), `pressure` (`atm`), `rotational_symmetry_number`,
  `rotational_symmetry_origin`, `linear`, `inertia`, `mode_count`,
  `damped_low_frequency_mode_count`, `low_frequency_treatment`
  (`"harmonic"`/`"grimme"`/`"truhlar"`), `low_frequency_cutoff` (`cm^-1` or
  `null`), `grimme_b_av_kg_m2`, `low_frequency_formula`, `frequency_scales`,
  Hartree `electronic_energy`, `zero_point_energy`, `thermal_corrections`
  (`U`/`H`/`G`), `corrected_totals` (`U`/`H`/`G`), `entropy`,
  `heat_capacity_cv`, `heat_capacity_cp`, per-channel `components`, `warnings`,
  and `cp2k_reference` (when invoked on CP2K files).
- **External Shermo (`operation: "shermo_thermochemistry"`):** uses schema
  `0.1.0`, separates printed reference energy, ZPE, corrections, and corrected
  totals (Hartree), and records conditions, `thermo_model`, `imode` (`0`/`1`),
  `standard_state`, `point_group`/`rotational_symmetry_number`/`linear` (`null`
  for `imode=1`), `warnings`, and line evidence. Managed runs add
  `cp2k_reference` (including selected-segment single-point smearing/entropy,
  atom-count, and periodicity provenance) and `external_run`; `shermo-read`
  omits both. See [thermochemistry contract](shermo-thermochemistry.md).

## Atomic population observations (software 0.6.1)

`operation: "population_observation"` uses schema `0.1.0` and records `parser`,
`software`, `software_version`, `run_type`, `source` (`path`/`sha256`/
`size_bytes`), `source_format` (`"cp2k_output"` or `"cp2k_voronoi"`),
`table_count`, `methods_found`, `all_complete`, `warnings`, and `tables[]`.
Each table carries `method` (`mulliken`/`lowdin`/`hirshfeld`/`voronoi`),
1-based `segment` and `occurrence`, `spin_polarized`, `heading`/`footer` line
evidence, nullable `step`/`time_fs`, `atoms[]` (`atom_index`, `element`, `kind`,
`net_charge`, and method/spin-specific `population`, `population_alpha`,
`population_beta`, `spin_moment`, `reference_charge`, `atomic_number`,
`radius_angstrom`, `voronoi_volume_angstrom3`, `z_eff`, `dipole_au`, `line`),
`reported_totals`, `computed_sums`, `charge_sum_discrepancy`, `complete`,
`diagnostics`, and `warnings`.

Long-form CSV (`populations --format csv`) uses fixed columns:
`source`, `method`, `segment`, `occurrence`, `step`, `complete`,
`spin_polarized`, `atom_index`, `element`, `kind`, `population`,
`population_alpha`, `population_beta`, `spin_moment`, `reference_charge`,
`net_charge`, `voronoi_volume_angstrom3`, `z_eff`, `line`.

## Vibrational result observations and IR spectra (0.4.4, extended in 0.4.7 and 0.6.1)

- `operation: "vibration_observation"` uses schema **0.1.0** without altering
  `Run` or input manifests. It carries selected `segment`/`block`, source and
  parser identity, frequency quantities in `cm^-1`, printed mode IDs/tokens,
  `periodicity`, `periodicity_sources`, `rotovibrational_vectors`, and
  independent textual completeness and program-end evidence. Since **0.6.1**,
  when `VIB|IR int (KM/Mole)` rows are present, JSON conditionally adds
  `ir_intensity_unit: "km/mol"` and `ir_intensities` (list aligned 1:1 with
  `modes`, `null` where absent); legacy CSV columns remain unchanged.
- `operation: "ir_spectrum"` (software **0.6.1**) uses schema **0.1.0** and
  records `source`, `segment`, `block`, `strict_vibration_passed`, `lineshape`
  (`"lorentzian"`/`"gaussian"`), `normalization`, `fwhm_cm_1`,
  `frequency_scale`, `range_cm_1`, `points`, `wavenumber_unit`,
  `peak_intensity_unit`, `broadened_intensity_unit`, `peak_count`,
  `excluded_nonpositive_count`, `max_broadened_intensity`, `peaks[]`,
  `warnings`, plus optional `csv_path`/`png_path` when exported (dense grid
  arrays live in the CSV columns `wavenumber_cm_1`,
  `intensity_km_mol_per_cm_1`, `relative_intensity`). See
  [vibrational results and IR spectra](vibration-results-contract.md).

## Electronic structure and work-function observations (software 0.6.2)

- `operation: "dos_analysis"` uses schema `0.1.0` and records `source_mode`
  (`"pdos_discrete"`, `"dos_raw"`, `"dos_curve"`, `"pdos_curve"`,
  `"kpoint_eigenvalues_bs"`), `sources[]`, `spin_polarized`, `energy_unit`
  (`"eV"`), `dos_unit`, optional `curve_units`, `energy_zero_requested`,
  `energy_zero_resolved`, `energy_reference_ev`, `e_fermi_ev`, `e_hoco_ev`,
  `gap_type`, `band_gap_ev`, `direct_gap_ev`, `vbm_ev`, `cbm_ev`, `broadening`
  (`source`, `lineshape`, `fwhm_ev`, `voigt_mixing`), `range_ev`, `points`,
  `kinds[]`, `warnings[]`, plus `curve_columns[]` and optional `csv_path`/
  `png_path` on export (dense grids live in the exclusive CSV `energy_ev` plus
  each curve column).
- `operation: "band_structure"` uses schema `0.1.0` and records
  `source`, `software`, `observed_energy_unit`, `energy_unit` (`"eV"`),
  `k_distance_unit` (`"angstrom^-1"` or `"b_vector_fractional"`),
  `k_distance_convention`, `spin_polarized`, `spins[]`, `occ_threshold`,
  `energy_zero_requested`, `energy_zero_resolved`, `energy_reference_ev`,
  `fermi_energy_ev`, `set_count`, `total_kpoints_per_spin`, `band_count`,
  `gap_type` (`"direct"`, `"indirect"`, `"metallic"`, `"no_unoccupied_bands"`,
  or `"unknown"`), `indirect_gap_ev`, `direct_gap_ev`, `vbm`, `cbm`,
  `direct_gap`, `spin_summaries[]` (including `crossed_bands[]`), `sets[]`,
  `ticks[]`, `warnings[]`, plus optional `csv_path`/`png_path` on export.
- `operation: "work_function"` uses schema `0.1.0` and records
  `potential_cube`, `fermi_provenance`, `potential_convention`,
  `sign_convention` (`Phi = V_vac - E_F` on CP2K native electron potential
  energy), `axis`, `mode` (`"single_plateau"` or
  `"dipole_corrected_dual_plateau"`), `energy_unit` (`"eV"`),
  `fermi_energy_hartree`, `fermi_energy_ev`, `vacuum_level_ev`,
  `work_function_ev`, `vacuum_std_ev`, `vacuum_lower_ev`, `vacuum_upper_ev`,
  `work_function_lower_ev`, `work_function_upper_ev`, `dipole_step_ev`,
  `dipole_step_position_angstrom`, `planes[]`, `validation`, `warnings[]`, plus
  optional `csv_path`/`png_path` on export.

## Generated input JSON: SCF, restart, Poisson, population, electronic, and surface controls (software 0.6.0–0.6.2)

Additive optional manifest keys under schema `0.1.0` (existing fields and
defaults remain unchanged):

- `poisson_solver_origin` (`0.6.0`): origin label (`user_explicit`,
  `task_preset`, or `default`) paired with existing top-level `poisson_solver`.
- `scf_controls` (`0.6.1`): resolved `eps_default` + `eps_default_origin`,
  `outer_scf_enabled`, nullable `mixing` (`method`, `alpha`, `beta`, `nbuffer`,
  `qk`, `qkappa`, `qm`, `origin`), and nullable `smearing` (`method`,
  `electronic_temperature_k`, `sigma_ev`).
- `restart_template` / `wavefunction_output` / `motion_output` (`0.6.1`):
  reflect explicit `scf_guess`, `wfn_restart_file` (`emitted`,
  `filename_emitted`), `restart_enabled`, and `restart_backup_copies` (`null`
  when writing is disabled).
- `population_output` (`0.6.1`): resolved `enabled`, `mulliken`, `lowdin`,
  `hirshfeld` (`enabled`, `self_consistent`, `shape_function`,
  `reference_charge`), and `voronoi` (`enabled`, `radii`, `libvori_available`).
- `electronic_structure_output` (`0.6.2`): resolved `dos` (`enabled`, `delta_e`,
  `nlumo`, `ndigits`, `pdos_enabled`, `pdos_components`, `ldos_atoms`, `curve`)
  and `band_structure` (`enabled`, `npoints`, `units`, `added_mos`, `file_name`,
  `kpoint_sets`, `segment_count`).
- `surface_controls` (`0.6.2`): resolved `centering` (`mode`, `emits_cp2k_section`,
  `center_point_angstrom`, `shift_angstrom`), `surface_dipole` (`enabled`,
  `direction`, `position_angstrom`, `switch`), and `work_function` (`enabled`,
  `axis`, `links_v_hartree_cube`).
- `electrochem_controls` (`0.6.2`): resolved `sccs` (`enabled`, `method`,
  `dielectric_constant`, `rho_min`, `rho_max`, `r_solv_angstrom`, `f0`, `beta`,
  `gamma`, `derivative_method`) and `gce` (`enabled`, `target_workfunction_ev`,
  `mixing`, `counter_charge`).

## Generated vibrational inputs (software 0.4.3, extended in 0.4.7)

The [consumer contract](vibration-contract.md) specifies public calls, normalized
settings, publication/errors and replay. The
[synthetic example](../examples/vibration-contract/README.md) checks selected
fields/types without freezing the entire manifest or requiring actual CP2K data.

Schema remains 0.1.0. Optional `settings.vibration_displacement_bohr` is a finite
positive number in bohr or null (auto); absence in old configs means auto. It is
not an angstrom value. Non-null requests outside VIBRATIONAL_ANALYSIS fail rather
than being ignored. `settings.eps_scf` retains its prior meaning; null now selects
the task preset for the new task only. Existing tasks and parser observations
retain their prior contracts.

Optional top-level `vibrational_analysis` is null for ordinary non-vibrational DFT
inputs and may be absent (including older manifests and xTB). For the new task
it records `scope` (`"molecular"` or `"periodic_partial_hessian"`, since 0.4.7),
`algorithm`, `displacement_bohr`, `displacement_origin`, `eps_scf`,
`eps_scf_origin`, `qs_eps_default`, `qs_eps_default_origin`, `nproc_rep`,
`nproc_rep_origin`, `fully_periodic`, `fully_periodic_origin`,
`intensities`, `thermochemistry`, `active_atoms`, `active_atom_count`,
`fixed_atom_count`, `stationary_point_verified`, `runtime_validated` and tagged
`sources` (URL/SHA-256).
Optional additions in the MT follow-up are `poisson_solver` (`MT` or `PERIODIC`),
`poisson_solver_origin` (`task_preset`) and `mt_box`: `cell_lengths_angstrom`,
`displaced_atomic_span_angstrom`, `minimum_lengths_from_atoms_angstrom`,
`check_scope` and `density_extent_verified` (false) for isolated molecular `MT`,
or `null` for periodic partial Hessians. They describe a necessary
atomic-envelope check, not an observed electronic-density size. Top-level
`poisson_solver` retains its meaning (the emitted effective solver); its value
changes only for the vibrational task. For periodic partial Hessians,
`constraints.enabled` is `true` while `motion_output.enabled` stays `false`.
Existing settings/config fields and schema 0.1.0 remain unchanged.

Optional `program_run_info` (true) and `program_run_info_origin` (task_preset)
record explicit native vibration diagnostics to stdout at global LOW verbosity.
They are print configuration, not parsed forces, stationarity or validation.
No new configuration setting or public observed-result field is introduced.

Origin labels distinguish user_explicit, task_preset and native_default_explicit.
Requested nulls remain null in settings, so replay does not turn presets into
user choices. The effective values are emitted explicitly. Validation flags stay
false; this is not an observed Hessian or frequency result. No legacy field type
or meaning changes. Unknown-key/optional-absence policy above still applies.

## Offline audit example boundary (0.4.1)

The [CUBE audit example](../examples/cube-validation/README.md) uses an explicitly
example-local `cube-audit-plan-v1` plan and `cube-audit-v1` report, not a public
CLI/API/data contract. Its report retains schema_version 0.1.0 and separate
scheduler/process records without changing core parse JSON: `exit_status` below
remains null. A report-written exit code is not an overall clean/scientific pass.
Missing evidence is null; true clean exit does not imply identity/accuracy checks.
External status captures and fixture excerpt metadata are not core parser output.

## Parse JSON

- `parser`: name/version of the exporting tool (added in software 0.4.2), not CP2K.
- `software`, `software_version`, `project`: output-derived; absent version/project is null.
- `source`: absolute path, sha256, size_bytes.
- `exit_status`: null; this version has no scheduler/process metadata.
- `segments`: file order; IDs start at 0.
- `parser_warnings`: unsupported formats, segments, or missing evidence.
- `settings`: top-level placeholder; current settings live in each segment,
  without implicit merging across segments.
- CLI parse embeds `quality`, using the report structure.

Segments contain started/completed, scf_converged, geometry_converged, run_type,
evidence, diagnostics, settings, energies, scf_iterations, final_energy, wall_time,
and unparsed_energy_records (evidence for unsupported/damaged energy lines).
As of software 0.5.3, started/completed reflect full banner records rather than
marker substrings, and diagnostics retains only recognized header lines with the
original text and location. See the [observation contract](geo-opt-contract.md#state-axes).
final_energy is the last successfully parsed energy. If energy lines remain
unparsed, it is not a reliable final result; energy_usable=false for that segment.

Quantity:

```json
{
  "value": -12.3,
  "unit": "hartree",
  "source": {
    "path": "/absolute/path/run.out",
    "line": 10,
    "text": "original source line"
  }
}
```

Energy fields: segment, index, nullable step, quantity, and its associated scf_converged.
Software 0.4.2 adds nullable step_source/scf_source, scf_evidence (list), and
scf_association (preceding_summary/ambiguous/unknown). Segment additions are
last_observed_energy (full Energy or null) and unparsed_energy_context (list).
See [GEO_OPT contract](geo-opt-contract.md) for exact semantics, null/absence,
compatibility policy, limitations and consumer migration. No final candidate
energy is exported in parse JSON.

Software 0.4.9 adds optional `optimization_steps` (ordered array with 1-based
`index`, nullable explicit `step`, metadata and criteria), `last_optimization_step`
(last such observation or null), and `unparsed_optimization_records` (line
evidence array). Each optional criterion object retains nullable `value`,
`limit`, `unit`, `converged`, `source`, `limit_source` and `converged_source`.
`all_cartesian_converged` and `all_observed_converged` are nullable booleans; they
summarize only printed flags. Step sizes use bohr, gradients hartree/bohr, and
pressure bar. Older exports may omit all additions.
Total FORCE_EVAL records accept `[a.u.]` and `[hartree]` unit labels
(case-insensitive); both serialize as `hartree` without numerical conversion.
Original evidence retains the printed label. Unsupported units and malformed
records remain unparsed; energy extraction alone does not imply convergence.
This compatibility fix does not change schema 0.1.0.
SCF counts use iteration; wall_time uses s; coordinates/cells use angstrom.
A malformed or unrepresentable value on a recognized wall-time line leaves
`wall_time` null and adds a parser warning, rather than retaining a numeric
prefix or an earlier measurement.
Settings retain original strings, source, and nullable unit; unknown semantics are
not automatically converted to numbers. Added in software 0.4.2:

- `segments[].settings_records`: file-ordered `{key, value, unit, source}` records
  for lines recognized by the existing settings matcher, retaining duplicates.
  Legacy `settings` still keeps the latest value per key; software_version retains
  its separate existing settings entry and is not a synthetic settings record.
- `segments[].normalized_settings`: charge, multiplicity, spin_treatment, uks and
  qs_method. Each has `{value, unit, status, sources}`; status is missing, parsed,
  unsupported or conflicting. Non-parsed values are null, not defaults. Sources
  include every recognized matching line. Charge is an integer in elementary_charge
  (+1 means one electron removed), multiplicity a positive dimensionless integer.
  spin_treatment is RKS/UKS/ROKS; uks is a Boolean from that exact printed branch
  (false includes ROKS, not automatically RKS). qs_method supports GPW/GAPW only and
  is not a complete calculation method. Other representations remain unsupported.
- No magnetization/electron-difference/multiplicity substitution, XC reconstruction,
  cross-segment inheritance or per-energy method identity is established. Conflicts
  generate parser_warnings but do not redefine the existing text-quality rules.
  See [source references, examples and limitations](geo-opt-contract.md#normalized-settings).

## CSV

Long-form record types are energy and scf_iterations; missing data do not become invented rows.

Fields:
`schema_version, software, software_version, project, source_path, source_sha256,
segment, run_type, segment_status, energy_usable, scf_converged, settings_json,
record, index, step, value, unit, source_line, source_text`.

energy_usable is conservative segment quality, not certification of physical validity.
SCF-count rows have empty energy_usable/scf_converged. settings_json is ordered
JSON preserving parsed settings/evidence. Plots use index when step is absent;
index is not cumulative MD time.

## Quality JSON

Top-level status: passed or not_passed.
Segment status: passed, failed, or incomplete_or_unknown.
Electronic and geometry convergence are independent. ENERGY may have
geometry_converged=null with geometry_required=false.

Reports include reasons, energy_usable, evidence arrays, original provenance, and
limitations. Optional segment additions in software 0.4.9 are
`optimization_step_count` and `last_optimization_criteria` (null or a step,
aggregate flags and named criteria with nullable value, limit, unit and flag).
The last criteria observation need not be the last optimization record. In
software 0.5.3, an explicit false flag on that step can make GEO_OPT/CELL_OPT
quality `failed` despite a geometry completion marker, even if the aggregate is
null. The original flag line is included in report evidence. Command success
and calculation quality are separate.

## Trajectory step match JSON (0.4.9)

`operation: "trajectory_step_match"` uses schema 0.1.0, with `parser`, output
`source`, `trajectory_source`, `segment` (1-based), `segment_id` (zero-based),
`requested_step` and `energy_tol_hartree`. Frame metadata retains zero-based
`frame_index`, one-based `line_start`/`line_end`, raw `comment`, nullable
`trajectory_step`/`trajectory_energy_hartree`, `atom_count`, `has_cell` and
`has_pbc` as resolved by the existing XYZ reader; coordinates are not embedded.
CP2K 2026.2 EXTXYZ `Time=` is recognized for metadata validation, not used to
pair frames. `matches` holds same-step unique pairs, their status, signed energy
difference, output evidence, number of FORCE_EVAL energies, ambiguity flag and
nullable aggregate convergence flags. The additive `output_energy_selection`
is `force_eval`, `opt_summary`, `opt_summary_line_search`, `ambiguous` or
`unavailable`. Disagreeing FORCE_EVAL energies can use the explicit
`OPT| Total energy [hartree]` summary only with preceding same-step agreement
and no disagreeing post-summary reevaluation for that step.

Optional `output_atom_count` is the agreed native `- Atoms:` count from the
selected output-file segment, or null if unavailable, malformed, conflicting,
or supplied only as a parsed `Run`. `output_atom_count_sources` lists evidence
for all valid records, including conflicting ones, and is empty if none were
observed. Each pair's `atom_count_matches` is null for an unknown output count,
true for agreement, or false for `status: atom_count_mismatch`. That status
skips the energy comparison (`energy_diff_hartree` is null) and fails strict
matching. A count match does not verify element order or coordinates.

`frames_missing_step`, `duplicate_trajectory_steps`, `unmatched_output_steps`
and `unmatched_trajectory_frames` distinguish absent and ambiguous evidence.
`converged_final_step` is a matched entry or null, with `converged_final_status`,
`converged_final_reasons`, `strict_passed` and `warnings`. See the
[matching contract](geo-opt-contract.md#explicit-trajectory-association-049).

## Structure JSON

symbols, positions, cell (3x3 row vectors or null), pbc (three Booleans or null),
coordinate_unit, cell_unit, atom_count, source, frame.
XYZ frame indices start at 0; restart frame is null.
XYZ source includes selected-frame line_start/line_end.
Export sidecars add export_format/warnings.
Unknown periodicity is not non-periodic; a cell-less XYZ has pbc=null.
Formats explicitly establishing non-periodicity, such as GJF without TV, can record false flags.
The extXYZ writer rejects a known cell with unknown periodicity rather than
inventing PBC flags.

## Plot manifest

source, kind, x_label, y_label, segments_connected=false, data/path/sha256,
image/path/sha256, run, quality.
For `energy` and `scf`, CSV retains both legacy record types and kind chooses
the plotted subset. Since 0.4.9, `plot --kind convergence` produces a separate
criteria CSV with one row per observed step/criterion, retaining the nullable
explicit step, observation index, values, units, flags and line/text evidence.
The CSV preserves zero observations even when omitted from the log plot. The
Python writer rejects unsupported kinds before creating files. Plot segments
independently without cross-segment connections.

## Generated input JSON: menu/workflow additions (software 0.2.9)

Schema stays 0.1.0; these are additive settings/manifest fields. Analysis/CSV
semantics, immutable basis registry v1 and semantic CLI/config names do not change.
Numeric 0.2.8 TUI extension scripts require explicit migration.

- settings.multiplicity accepts null for automatic whole-system parity selection;
  generated input and manifest settings resolve it to an integer (even electrons 1,
  odd electrons 2, after charge). Explicit values are preserved; fragment
  multiplicities remain required integers, not automatic spin predictions.
- emitted_data_files records the literal input references for basis (list),
  potential (string) and dispersion (string or null). Default UZH references use
  BASIS_MOLOPT_UZH / POTENTIAL_UZH; data_sources and KIND source evidence retain
  the independently resolved paths/hashes. Explicit file overrides are preserved.
- generator.menu_layout_version=1: function-navigation layout, not a basis registry,
  schema or CP2K runtime version. The same metadata is present in batch generation.
- Settings: density_difference Boolean (default false), fragment_a_indices compact
  1-based whole-system selection (default off), fragment_a_charge,
  fragment_b_charge, fragment_a_multiplicity, fragment_b_multiplicity (default null).
  Disabled workflows retain requests without applying them. Enabled workflows
  require explicit integer fragment states and nonempty complementary partition.
- generate_input continues returning (whole_input_text, manifest). For a workflow,
  density_difference contains enabled, expression, density_meaning, both expanded
  index lists, atom_index_base=1, atom_mapping, common_grid_policy,
  magnetic_seed_policy, ghost_basis=false, charge_conserving=true,
  runtime_validated=false and cube_grid_match_verified=false.
- components.whole/fragment_a/fragment_b are complete ordinary generator manifests,
  including settings, source/data identities, generated geometry, KINDs, input_text,
  input_sha256, electron counts, units, density output and validation boundaries.
  Their density_difference setting is false to prevent recursive workflows.
  Fragment source metadata adds derived_fragment and whole_atom_indices.
- Workflow settings retain raw global electron_density toggles; components explicitly
  enable density output. Resolved numerical defaults and per-element requests are
  inherited from the whole calculation; fragment atom-seed indices are explicitly
  mapped. Under UKS, electron/spin output channels remain coupled.
- method_profile.ngrids_selection distinguishes effective orbital basis policy from
  a whole-system workflow lock. If whole NGRIDS=5, both fragment inputs emit 5,
  including subsets whose own basis policy would omit it; otherwise all omit it.
  This does not verify actual CUBE grid equality or change ordinary defaults.
- atom_mapping records whole_index, element, fragment A/B, fragment_index and
  generated position_angstrom. CSV columns are whole_index, element, fragment,
  fragment_index, x_angstrom, y_angstrom, z_angstrom; coordinates have eight decimals.
- write_input retains (whole_path, nullable_combined_json_path, warnings). Use
  density_workflow.bundle_paths(settings, output) to enumerate all targets.
  Output must end in .inp: derive -fragment-A.inp, -fragment-B.inp and -atom-map.csv
  from its stem. The combined JSON is optional, at <whole-output>.json, and adds
  density_difference.output_paths (absolute paths for this publication).
- All requested bundle targets are exclusive, preflighted and staged. Ordinary
  error/interrupt rollback removes only our published inodes; no crash-atomic
  transaction claim. Existing JSON with JSON disabled is retained and warned.
  Ordinary single-input replacement permission does not extend to bundles.

The workflow is ENERGY GPW valence density only, charge conserving, without
ghosts/separate relaxation/centering, spin-density difference inference or native
execution. Actual reference-state fitness and produced CUBE grids remain unverified.
See [input generation](input-generation.md#two-fragment-density-difference-inputs-029).

## Generated input JSON: density extension

Schema 0.1.0 adds channels/optional fields without changing existing result semantics.
TUI and regular CLI share a manifest. Generator-main 0 validates/writes directly;
w reviews and requires confirmation; category/602 0 returns without writing.
Complete batch calls write noninteractively.
Final settings record actual selections, not UI/session histories; schema is unchanged.
Auto project/multiplicity/max_scf/added_mos resolve to actual values, not null:
multiplicity uses explicit-electron parity after charge (even 1, odd 2);
project uses the source basename without suffix; OT inner default 25, diag 128;
diag+smearing empty orbitals default to `max(30, NINT(atom_count/2))`, otherwise 0.
max_outer_scf is the OT outer limit (20 default), unused by diag.
CIF symmetry expansion, GJF charge/multiplicity, and POSCAR selective dynamics
are source_structure.source metadata, not inherited CP2K settings/constraints.
Since software 0.2.1, CELL/COORD text has eight decimals; generated_structure matches
written angstrom values, while source_structure retains original precision.
Fields/units/schema 0.1.0 are unchanged.

- target_version/settings.cp2k_version: requested syntax target, default 2026.2.
  runtime_version=null/runtime_validated=false: not an executed software version.
- settings.electron_density/spin_density/cube_stride: raw requests; unrequested stride is null.
- density_output: effective enabled/electron_density/spin_density; both densities
  are true under UKS. Includes stride (three positive integers), each
  (QS_SCF/JUST_ENERGY/GEO_OPT/CELL_OPT), add_last, append, filename_override.
  Disabled stride/each/add_last are null; no PRINT is added.
- density_meaning: GPW pseudopotential valence electron density;
  spin_convention: alpha minus beta.
- spatial_unit=bohr, scalar_unit=e/bohr^3, stride_unit=grid index increment.
- reference_version, source (version-fixed official source URL), definition_sha256,
  manual_source identify checked syntax definitions. Unavailable 2024.3 manual
  address yields null; checked tagged source is used.
- syntax_reference_checked/runtime_validated describe density-print validation,
  not certification of the entire generator.

## Generated input JSON: potential/orbital CUBEs (software 0.4.1)

Schema remains **0.1.0**; additions do not reinterpret density or result fields.

- settings.hartree_potential / mo_cubes: Boolean, default false.
- settings.mo_nhomo / mo_nlumo: nonnegative integer per-spin counts, default 1/1.
  Both zero when enabled, nondefault inactive counts and unsupported states fail.
- settings.cube_stride: still nullable, now shared by all enabled CUBE sections.
- extra_cube_output.potential / orbitals: effective enabled, full section path,
  nullable stride/each/add_last, append=false, filename_override=null,
  spatial_unit=bohr, reference_version=CP2K 2026.2, manual_source, source URLs/
  SHA-256, syntax_reference_checked=true and runtime_validated=false.
  Disabled records still describe the checked reference, not emitted sections.
- potential: native electron+ion meaning, scalar_unit=atomic unit of electrostatic
  potential, physical_esp_sign_factor=-1, sign_conversion_applied=false.
- orbitals: nhomo/nlumo (null if disabled), write_cube, signed-amplitude meaning,
  scalar_unit=bohr^(-3/2), spin_channels (restricted or alpha/beta; [] disabled).
  virtual_state_source is post-SCF OT eigensolver or SCF added orbitals, null
  without requested virtuals; virtual_convergence_verified=false.
- Source definitions/implementation identity is not proof of runtime output,
  available virtual basis capacity, sign conversion, convergence or accuracy.
  CDD component manifests inherit this additive object through the same generator.

Existing CUBE analysis scalar types/units are unchanged; potential/orbital fields
remain unknown to those analyzers, not electron-density assertions.
See [controls and scientific limits](input-generation.md#potential-and-frontier-orbital-cubes-041).

## Generated input JSON: hybrid hardening (software 0.3.5)

Schema remains **0.1.0**; no settings or CLI/config fields are added.

- `force_output` records `explicit_print`, nullable `section`, `destination` and
  `unit`, plus `runtime_validated=false`. Explicit printing applies only to hybrid
  ENERGY_FORCE: FORCE_EVAL/PRINT/FORCES, __STD_OUT__, hartree/bohr. False means no
  explicit print override, not that forces are zero or never computed.
- Automatic hybrid basis/potential references resolvable under the selected data
  root use short filenames; explicit files retain their paths. Existing UZH aliases
  remain intact. `data_sources` and KIND/method source identities retain absolute
  checked paths/hashes. `emitted_data_files` describes literal runtime references,
  not files proven to exist on another machine. T_C_G_DATA uses t_c_g.dat while
  `truncated_gamma_source` retains the checked absolute source when available.
- `method_profile.hfx.short_range_cutoff_estimate` is null for non-screened
  hybrids. For HSE06 it contains `value_angstrom`, `selection=source_derived`,
  `derivation`, `runtime_observed=false`, nullable
  `half_minimum_cell_face_spacing_angstrom` and `exceeds_half_cell`, and `scope`.
  NONE has no cell bound (null); XYZ uses half the minimum rounded-cell face
  spacing. The equation is erfc(omega*r)/r = EPS_SCHWARZ with r in bohr. RI can
  independently extend the range; a false warning flag is not runtime or physical
  validation. No explicit exchange cutoff, omega or screening change is implied.
- Generator manifests still set runtime_validated=false. Historical returned-run
  observations are documented separately, never substituted for per-input checks.

## Generated input JSON: explicit ADMMS (software 0.3.6 Stage 2)

Schema remains **0.1.0**. Additive `settings.admm_variant` defaults to
`BASIS_PROJECTION` when absent, retaining legacy configs and generated-input text.
The other supported value is `ADMMS`; it requires `admm=true` and the bounded
isolated PBE0 GPW classic Gamma RKS OT ENERGY scope, without magnetism or CDD.
RI remains independently selected and requires metric HFX when combined.
Unknown/null/non-string variants and inactive nondefault variants fail.

Enabled `method_profile.admm.variant` records the selection. ADMMS resolves
`method=CHARGE_CONSTRAINED_PROJECTION`, `purification=NONE`,
`exchange_scaling_model=MERLOT`, `exchange_correction_functional=DEFAULT`.
Auto purification has `purification_selection=variant-derived`; explicit NONE
has `explicit`. MO_DIAG fails rather than being overridden. Ordinary ADMM keeps
its previous effective values and solver-derived/explicit origin.
Capabilities add `admm_variants` and the restrictive `admms_scope`; the effective
`generator_scope` is bounded for ADMMS even without RI. AUX_FIT/RI parent records,
HF/XC identity and resource null semantics are unchanged. Replay retains the
variant and effective model. No runtime validation is implied.

## Generated input JSON: ordinary ADMM + RI-HFX (software 0.3.6)

Schema remains **0.1.0**; existing semantic settings and replay need no new
configuration fields. Both approximations remain opt-in. Together they require
target 2026.2 PBE0 classic GPW Gamma NONE closed-shell RKS OT ENERGY / metric HFX,
without explicit magnetism or CDD. Independent modes retain their existing scope.

- `method_profile.hybrid_acceleration_capabilities.ri_hfx_admm` becomes true and
  the additive `ri_hfx_admm_scope` string qualifies the exact bounded intersection.
  Combined `method_profile.generator_scope` uses this same bounded scope rather
  than the broader independent-hybrid description. This is generator policy,
  not runtime capability detection.
- Combined `hfx.admm` and `hfx.ri_hfx` are both true; `algorithm=ri_gamma`.
  The ordinary `method_profile.admm` effective model is unchanged (apart from
  the additive variant identity above). Physical
  fraction/operator/correction and direct-resource null semantics are retained.
- `hfx.ri.basis_parent_role=AUX_FIT` in combination mode. The enabled-only,
  additive `basis_parents` object maps each element to the resolved record also
  stored at `kinds[*].aux_fit`: registry ID/number/version/role, basis name/q,
  basis_file, basis_source (path, file SHA-256, selected entry_line/entry_sha256),
  data_validation and physical_pairing_validated=false. Unknown, unchecked or
  incomplete parent identity fails instead of becoming an ORB default.
- Independent RI keeps `basis_parent_role=ORB` and its existing identity in
  kinds/data_sources; no per-element parent map is added to its HFX identity,
  preserving independent-mode CDD whole/fragment equality behavior.
- No generated RI coefficients or physical/runtime validation is represented.
  Config and manifest replay re-resolve current checked data, not cached trust.

## Generated input JSON: RI-HFX and acceleration policy (software 0.3.5)

Schema remains **0.1.0**. Old configs default to ri_hfx=false,
ri_basis_size=MEDIUM, ri_eps_filter=1e-9, ri_memory_cut=3, ri_metric=HFX and
ri_cutoff_radius=null. TRUNCATED requires an explicit finite positive radius
[angstrom]; HFX rejects an independent radius. Periodic TRUNCATED RI radii are
strictly bounded by half the emitted cell's minimum perpendicular face spacing.
Nondefault RI controls when disabled, malformed values, unsupported combinations
and nondefault direct-only hf_memory with RI fail before publication.
Settings serialize semantic fields, never new basis/function menu numbers.

- Hybrid-only method_profile.hybrid_acceleration_capabilities records target
  version, common scope, supported profile lists for direct_hfx/admm/ri_hfx,
  ri_metrics=[HFX,TRUNCATED], ri_truncated_radius_policy,
  ri_hfx_admm (false in 0.3.5; true with the bounded scope above in 0.3.6),
  uzh_pbe0_protocol=false, ri_basis_policy and
  runtime_validated=false. It describes generator policy, not a build probe.
- Enabled RI changes hfx.algorithm to ri_gamma and hfx.ri_hfx to true;
  hfx.admm remains false for independent RI (true in the bounded combination above). Fraction, operator, omega/radius, screening and
  truncated-table identity retain their existing definitions. All RI modes now
  resolve/protect/hash and emit T_C_G_DATA because RI initialization checks it,
  even for non-truncated operators. The existing hfx_truncated_gamma keys under
  data_sources/emitted_data_files refer to this shared initialization table.
- hfx.max_memory_mib_per_mpi_process and hfx.eps_storage_scaling are null:
  direct HF/MEMORY is not emitted. settings.hf_memory=512 is an inactive raw
  default, not an effective RI allocation.
- Enabled-only hfx.ri records basis_role=RI_HFX, basis_generation=AUTO_BASIS,
  basis_size, basis_parent_role=ORB (AUX_FIT in the combination above), parent-source-only basis_validation,
  sort_basis=EXP, metric (HFX default or TRUNCATED), effective_metric_operator,
  effective_metric_omega_bohr_inverse and effective_metric_cutoff_radius_angstrom.
  A null short-range cutoff means CP2K determines it, not zero or infinite range.
  metric_parameter_policy records inheritance or explicit independent RI truncation.
  metric_cutoff_exclusive_limit_angstrom is the periodic independent-radius bound,
  otherwise null. The metric omega is null when not applicable (TRUNCATED).
  truncated_gamma_requirement explains the shared initialization-table requirement.
- ri.thresholds maps full keyword paths to {value, unit, selection, emitted,
  derivation, keyword_reference_version, runtime_observed=false}. selection is
  explicit_input, source_derived or native_default. QS/EPS_PGF_ORB is derived
  from sqrt(QS/EPS_DEFAULT), while HF/RI/EPS_PGF_ORB is independently 1e-5 by
  native default. These expected values have inspected-source provenance through
  ri.source_hashes/source_identity, not measured runtime evidence. EPS_DEFAULT,
  EPS_FILTER, EPS_FILTER_2C, EPS_SCHWARZ and EPS_SCF are also recorded.
- ri also records eps_filter (dimensionless), memory_cut (batching factor),
  ri_flavor=RHO, two_center_matrix_functions=CHOLESKY (native default),
  keyword_reference_version, inspected local source identity/hash map and false
  build_verified/runtime_validated. Source identity is not an official-tag certificate.
- Actual ORB source files/entries/hashes remain in kinds and data_sources.
  No generated auxiliary coefficients, numerical validation, manual RI basis,
  manual AUX_FIT-for-RI substitution or new auxiliary registry number is implied.
- Existing CDD complete hfx equality checks include the RI model across whole/A/B;
  split KINDs reuse their resolved ORB data. This is not actual CUBE/reference-state
  compatibility, convergence, timing or scientific validation.

## Generated input JSON: ADMM / AUX_FIT (software 0.3.4)

Schema stays **0.1.0**. Legacy configs default to admm=false,
admm_purification=null, aux_basis=admm-dzp and aux_basis_files=[].
These fields are additive; numeric auxiliary settings have no implicit orbital
migration. aux_basis_files must be a list of literal paths. Nondefault ADMM
controls while disabled, and all active ADMM requests outside PBE0/HSE06 DFT
target 2026.2, fail instead of disappearing.

- settings retains requested purification (null means auto) and independent
  auxiliary stable ID/file overrides. Effective OT purification is MO_DIAG;
  diagonalization uses NONE. Explicit MO_DIAG with diag fails.
- Enabled-only method_profile.admm records enabled, method=BASIS_PROJECTION,
  purification, purification_selection=explicit/solver-derived,
  exchange_scaling_model=NONE, exchange_correction_functional=DEFAULT,
  operator-consistent correction_policy, auxiliary_registry_version=1,
  keyword_reference_version, local source identity/hash scope and reference
  locators/hashes. build_verified/runtime_validated remain false.
- method_profile.hfx.admm becomes true when enabled; algorithm remains
  direct_four_center and ri_hfx remains false. Its fraction, operator,
  omega/radius/data and resource semantics are unchanged.
- Every generated KIND (including split magnetic labels) gains aux_fit:
  id, number, role=AUX_FIT, registry_version, basis (real alias), basis_file,
  basis_q, basis_source (path/bytes/hash/entry line/entry hash),
  data_validation=data_checked and physical_pairing_validated=false.
  Disabled ADMM adds no aux_fit or method_profile.admm object.
- method_profile.basis_files and emitted_data_files.basis include the
  deduplicated used ORB/AUX union. data_sources records every emitted auxiliary
  file, reusing the basis source-key scheme and protected writers.
- Density bundles compare per-element aux_fit identity and global admm model
  across whole/A/B. Actual CUBE compatibility and scientific validity remain
  unverified. Selected bytes/q and source hashes do not certify a CP2K build,
  native acceptance, physical pairing or convergence.

## Generated input JSON: direct HFX (software 0.3.2, extended in 0.3.3)

Software 0.3.2 retains this schema: standard hybrid family potentials record
`kinds.*.potential_functional=BLYP` for B3LYP or `PBE` for the other five hybrids, with
`potential_approximation=true` (not an exact-hybrid potential). The existing
`method_profile.potential_approximations` list includes affected elements even
though family selection no longer requires explicit approximation approval.
Actual exact-hybrid entries remain preferred and set the flag false.


Schema remains **0.1.0**; these are additive generator settings/profile metadata,
not changes to analysis records. Legacy configurations default new fields.

- settings.functional additionally accepts PBE0/HSE06/B3LYP (16/17/18) and,
  since 0.3.3, BHANDHLYP/M06-2X/PBEH (19/20/21). settings.pbeh_fraction
  defaults to null; PBEH requires an explicit finite dimensionless value in
  (0, 1]. Other DFT/xTB methods reject non-null values.
  settings.hf_eps_schwarz defaults to 1e-6, hf_memory to 512 [MiB per MPI process],
  hf_cutoff_radius to null (automatic, angstrom). Nondefault controls on pure
  DFT/xTB fail instead of silently being ignored. Method definitions (fraction,
  HSE06 omega, VWN3) are not arbitrary user-editable XC fragments.
- Hybrid method_profile.family is hybrid-GGA (M06-2X: hybrid-meta-GGA,
  kinetic_energy_density=true); exact_exchange_fraction is 0.25
  for PBE0/HSE06, 0.20 for B3LYP, 0.50 for BHANDHLYP, 0.54 for M06-2X,
  or the requested PBEH fraction. native_shortcut=null. BHANDHLYP/M06-2X use
  xc_backend=Libxc, libxc_required=true and ordered xc_components; other hybrids
  use CP2K-native, libxc_required=false and empty xc_components.
  **xc_parameters** records ordered native component names and keyword/value
  strings, including VWN FUNCTIONAL_TYPE=VWN3 and effective PBEH SCALE_X/SCALE_C
  (empty for the two Libxc hybrids). dispersion_reference is M062X for
  M06-2X D3, rather than its canonical profile ID. generator_scope records the
  bounded GPW/classic/Gamma/NONE-or-XYZ task policy.
- Hybrid-only method_profile.hfx records algorithm=direct_four_center, fraction,
  interaction_potential=COULOMB/TRUNCATED/SHORTRANGE; omega and omega_unit
  (0.11, bohr^-1 for HSE06; null otherwise), cutoff_radius_angstrom (periodic
  global hybrids only), cutoff_policy and minimum_cell_face_spacing_angstrom.
  Automatic radius is min(6 angstrom, minimum emitted-cell face spacing/2.01);
  settings retains null while hfx records the effective radius.
- hfx also records eps_schwarz, screen_on_initial_p=false,
  max_memory_mib_per_mpi_process, eps_storage_scaling=0.1, admm=false (true only with the explicit 0.3.4 ADMM option),
  ri_hfx=false, build_verified=false and runtime_validated=false.
- truncated_gamma_file/source and data_validation distinguish not_required,
  not_checked and source_bytes_only. If a data directory is supplied, the
  truncated table has a protected absolute path/raw-byte SHA-256/size in
  data_sources.hfx_truncated_gamma; otherwise it is an unchecked basename.
  emitted_data_files.hfx_truncated_gamma records the same effective filename.
  No table is needed for direct COULOMB/SHORTRANGE without RI. Since 0.3.5
  the emitted table reference is always t_c_g.dat; absolute checked source paths
  remain provenance only.
- hfx.keyword_reference_version=2026.2 and sources contain inspected tagged-source
  URLs/hashes. Static references, build requirements and bytes are not executable
  support, numerical-table validity, derivative accuracy or scientific validation.
  Existing data_sources/quality/protection semantics are unchanged.

## Generated input JSON: non-hybrid XC additions (software 0.3.0)

Schema remains 0.1.0; analysis/CSV and existing config/replay names are unchanged.

- settings.functional uses one of 15 canonical non-hybrid IDs (PBESOL, REVPBE,
  R2SCAN, B97M-RV, BEEFVDW, etc.). Documented aliases normalize on generation;
  previous names remain accepted. Software 0.3.3 enables six
  hybrid IDs as documented above; xTB is a separate method branch since 0.3.1.
- method_profile adds family, xc_components (ordered emitted Libxc subsections;
  empty for native/parametrized shortcuts), native_shortcut, pbe_parametrization,
  exact_exchange_fraction=0.0, kinetic_energy_density and generator_scope.
  xc_backend can be CP2K-native, Libxc or CP2K-native + Libxc (BEEFVDW).
  libxc_required applies to the native BEEFVDW shortcut too. build_verified and
  runtime_validated remain false; true user assertions do not prove availability.
- nonlocal_correlation records enabled, type (RVV10/LMKLL), kernel_file,
  parameters (B97M-rV [6.0, 0.01], otherwise null), parameter_names/unit,
  cutoff_Ry=null (omitted/native default), cutoff_policy, kernel_source,
  kernel_validation (not_checked or source_bytes_only), runtime_validated=false.
  Disabled profiles have null type/kernel/parameters. It is independent of
  settings.dispersion: none disables additional pair corrections, not required
  nonlocal correlation in B97M-rV/BEEF-vdW.
- data_sources.xc_kernel is present only for a checked supplied-data-directory
  kernel, with absolute path, raw SHA-256 and size_bytes. kernel_source repeats
  this evidence; source_bytes_only does not certify a numerical kernel.
  emitted_data_files.xc_kernel records the emitted absolute path or unchecked
  basename (null for semilocal methods). Existing basis/potential/dispersion
  fields retain their meanings. Kernel files/aliases become protected data sources.
- Canonical BP86 maps to actual GTH-BP names; kinds.potential_functional remains
  BP86 for a match, PBE for an approved approximation. No invented GTH-BP86 tag,
  implicit PBE fallback, automatic q or charge/spin change.
- CDD component manifests retain the same XC and nonlocal/kernel identity;
  inconsistent kernel hashes fail before publication. Native acceptance,
  numerical grids and scientific reference fitness remain unverified.

## Generated input JSON: method profiles (software 0.2.6)

Schema stays 0.1.0; additions do not imply changes to default physical settings.

- settings.basis_overrides: ordered canonical [element, basis ID] pairs in registry v1
  (legacy family names remain accepted on input), [] by default.
  Element names must be present and unique; the fixed valence q is not overridden.
- settings.allow_pbe_potential / libxc_available: false by default. These are explicit
  user approval/assertion flags, not detected runtime facts or an automatic fallback.
  Hidden UI values are retained; raw assertions may be true even for a native profile.
- kinds[label] retains basis/potential/valence_electrons and adds basis_file,
  potential_functional and potential_approximation (Boolean). Labels may be split
  magnetic kinds; every kind of an overridden element receives the same basis.
  File identity matters: identical basis/potential aliases in different libraries
  do not establish identical coefficients/protocols.
- method_profile records canonical functional, XC backend, libxc_required,
  libxc_user_asserted, build_verified=false, dispersion_reference (null when disabled),
  ordered basis_files, potential_file and potential_approximations (element list).
  catalog_reference_version=2026.2 and catalog_sources {url, sha256} identify fixed
  inspected header/keyword bytes, not installed files or a tested build.
  runtime_validated=false remains distinct from keyword/header checks.
- data_sources retains basis/potential/dispersion keys for the first selected basis
  library and legacy roles. Each additional basis library adds basis:<filename>,
  with its own absolute path/raw-byte sha256/size_bytes. method_profile.basis_files
  lists the actual emitted paths (absolute with data_dir, basenames otherwise).
  kinds.basis_file identifies the emitted file (registry v1: resolved absolute path
  for actual files, catalog basename for templates). Supplied hashes are separate
  from catalog reference hashes; explicit files/environment directories can be
  checked even without data_dir.
- New functionals/families, UCL coverage extensions and nonempty element overrides
  require target 2026.2. Older target profiles still support the original requests.
  Failed approval/availability checks occur before protected output creation.
- source/generated structure geometry and symbols are unchanged by these method
  requests. No inferred spin, q, missing basis substitution or source-file rewriting.
  Default generated physics is retained; software-version and additive metadata differ.

## Generated input JSON: basis registry v1 (software remains 0.2.6)

This follow-up retains schema 0.1.0 and all analysis/CSV contracts. Generator
settings now serialize semantic basis IDs instead of family labels; both forms
remain accepted on input. See [numbering and migration](basis-selection.md).
Software 0.2.6 alone does not distinguish legacy positional menus from registry v1.

- settings.basis: canonical stable string ID (default molopt-sr-dzvp).
  settings.basis_overrides values use the same ID domain. No persisted menu positions.
- settings.basis_files/potential_files: explicit source-path arrays, [] by default;
  custom_basis_file/custom_basis_name/custom_potential_file/custom_potential_name:
  nullable literal strings. Inactive custom settings are retained, not applied to
  other families. These fields are data selectors, not new computational methods.
- basis_selection: {id, number, registry_version: 1}. The number is informational,
  not a substitute for settings.basis. Loading a registry-v1 sidecar with numeric
  settings is rejected rather than migrated as legacy software 0.2.6.
- kinds[label] additionally records basis_id/basis_number, basis_role=ORB,
  basis_kind_type=pseudopotential, basis_protocol, nullable basis_q, potential_q
  and potential_q_source (occupations or catalog), potential_file, basis_source,
  potential_source and data_validation. All split KINDs inherit the element's
  selected basis/potential/q without changing spin/U or atom order.
- Actual basis_source/potential_source objects contain resolved path, requested_path
  and requested_paths (including symlink spellings), raw sha256/size_bytes,
  entry_line (1-based) and entry_sha256 (header-q/payload-token fingerprint).
  Sources are null for catalog-only templates. data_version is identified only
  through an exact pinned whole-file hash; otherwise null. reference_url is
  present only for a recognized reference. Unrecognized unused headers are
  preserved as unrecognized_headers [{line,text}], not repaired or certified.
- protocol_pairing is reference_pair (recognized UZH reference bytes), catalog_pair
  (both files unresolved), unverified_pair (UZH bytes not both recognized),
  classic_family (intended classic profile), or custom_user_asserted. These are
  not execution/convergence judgments; q agreement does not prove physical fitness.
- basis_validation: status=data_checked or unverified_template, explicit selected-
  entry scope, runtime_validated=false and runnable_verified=false. data_checked
  requires both actual selected files and known matching q; it is not a check of
  every block in those files, physical suitability or native CP2K acceptance.
- Additional source keys still use basis:<basename>; basename collisions use
  basis:<resolved-path> to preserve both identities. Only actually used basis
  references are emitted, deduplicated by real path. Different potential files
  cannot silently be merged into the one POTENTIAL_FILE_NAME keyword.

Metadata and full summaries stay in JSON/review rather than extra input comments.
The bundled catalog remains header metadata only, not installed data or parameters.
No runtime validation is inferred from a filename, version, hash or successful export.

## Generated input output policy (0.2.7 follow-up)

JSON is opt-in, not a default file: settings.write_json=false by default;
--write-json or menu 501 enables it. generate_input still returns (text, manifest)
in memory. write_input returns (input_path, sidecar_path_or_null, warnings).
Existing regular .inp may be replaced; optional JSON remains exclusive and its
failure/collision must leave an existing input unchanged. Existing JSON is never
removed or updated when the option is off (stale-sidecar warning is returned).
Other workflows and schema/analysis/CSV contracts are unchanged. Filenames for
basis, potential and D3 libraries are serialized unquoted as whole-line values;
input_sha256 and input_text reflect that deliberate formatting change, with
scientific settings unchanged. Source/data/symlink protections still apply.

## Generated input JSON: all-electron and OT additions (0.2.7)

Analysis/CSV and schema 0.1.0 are unchanged. Settings add `ot_algorithm` (null for
auto, otherwise IRAC/STRICT) and `gapw_profile` (auto/native, effective for AE).
Old configs without these fields use defaults. Registry v1 is extended additively
with 50-59; no previously allocated number/ID changes meaning.

- `explicit_electron_count`: charge-adjusted electrons in the selected model.
- `electron_count_model`: pseudopotential_valence or all_electron.
- `valence_electron_count`: unchanged integer for PP; null for AE, not a misleading
  full-electron count under a valence label.
- AE KINDs: nuclear_charge=Z, nuclear_charge_source=nuclear_occupations or
  atomic_number_catalog, explicit_electrons=Z; basis_q, potential_q,
  potential_q_source, potential_functional and valence_electrons are null.
  protocol_pairing=all_electron_nuclear_charge; potential_approximation=false.
- `method_profile.qs_method`: GPW/GAPW; `ngrids`: emitted count or null when omitted;
  `ot_algorithm`: effective IRAC/STRICT for OT, null for diag. Hidden raw settings
  are retained but must not be confused with effective settings.
- `method_profile.gapw`: null for PP, or versioned profile/qs/kind/ot_algorithm/
  ngrids/automatic_settings/preserved/convergence_verified=false. Derived entries
  record setting/value/reason; explicit OT overrides carry source=user. Numerical
  profile v4 has empty qs/kind maps: cp2k_default_controls lists omitted EPSFIT,
  EPSRHO0, EPSSVD, LEBEDEV_GRID, RADIAL_GRID and NGRIDS for AE without guessing
  runtime values. method_profile.ngrids is 5 only for an effective classic non-SR
  TZVP/TZV2P/TZV2PX-MOLOPT-GTH basis; null otherwise. Both legacy AE profiles
  default to explicit IRAC; PP defaults to explicit STRICT. Manual overrides win.
- AE catalog_reference_version is null: catalog_sources identifies exact local
  paths/hashes/REVISION and does not infer upstream equivalence. Actual source
  records may identify recognized local bytes with reference_path/source_revision;
  official reference_url remains reserved for recognized tagged bytes.
- AE data_checked requires both actual selected entries, valid no-q orbital
  payloads and ALL nuclear occupations equal to Z. It is not proof of orbital
  fitness, native execution or convergence. All runtime/runnable flags stay false.

## Generated input JSON: optional electronic extensions

Schema remains 0.1.0; the following fields are additive. Older inputs without new
requests retain the same generated input text. Existing input-settings metadata now
also records `dft_plus_u` (empty array by default) and `magnetism` (null by default).

- `settings.dft_plus_u`: array of [element, L, Ueff_eV] entries. One present element
  per entry, L=0/1/2/3, finite nonnegative Ueff=U-J in eV.
- `settings.magnetism`: null means automatic UKS from multiplicity; [] explicitly
  requests UKS without local seeds; [selector, moment] entries request UKS plus
  initial moments. Selectors are element symbols or @1-based atom indices.
  Element defaults are overridden by atom selectors. Zero and negative moments
  are actual values. Moments are initial alpha-minus-beta electron numbers.
- When +U or explicit magnetism is requested, `electronic_extensions` records
  effective UKS, atom_kinds (ordered labels matching generated COORD), atom_index_base=1,
  initial-spin convention, U units, projector method, keyword-reference version/URLs,
  and runtime_validated=false. Current reference/target restriction is CP2K 2026.2.
- `kinds` is keyed by generated KIND label (not necessarily an element symbol).
  For extensions it adds actual element, nullable initial_magnetization and optional
  dft_plus_u {L, U_minus_J, unit, method}. Split same-element kinds retain their basis/
  potential and all receive the element's requested Hubbard correction.
- Source/generated structure symbols remain chemical elements; generated COORD
  KIND labels are recorded separately in electronic_extensions.atom_kinds.
  Positions/cell/order remain governed by the existing eight-decimal geometry contract.
  Parsed restart KIND labels/moments are not implicitly inherited.
- Total charge/multiplicity are never derived from initial local moments. An explicit
  UKS singlet is distinct from default RKS; density_output.spin_density and the
  generated two-spin ADDED_MOS follow effective UKS rather than multiplicity alone.

## Generated input JSON: fixed atoms (software 0.2.8)

Schema stays 0.1.0; existing analysis/CSV and optional JSON write policies are
unchanged. Missing settings in old configs default to off.

- settings.fixed_atoms: compact text, default 'off'. Explicit positive 1-based
  indices/ranges are sorted deterministically; off/none/0 normalize to off.
  Hidden selections remain requests, not evidence of emitted constraints.
- constraints.enabled: true only when GEO_OPT/CELL_OPT has a nonempty, validated
  selection. DFT active constraints require target 2026.2; the separate xTB
  branch uses audited target-specific references on checked 2024.2-2026.2 releases.
- constraints.fixed_atoms: ordered expanded active indices, [] when disabled.
  Bounds are checked against the loaded structure before expansion. Inactive
  selections are not expanded and are checked when optimization becomes active.
- constraints.index_base=1; index_reference identifies generated_structure atom
  order after source symmetry expansion/frame selection. Atom order, geometry,
  KIND splitting, charge and spin are unchanged.
- components_to_fix='XYZ', coordinate_space='fractional' when active, otherwise
  null. CELL_OPT therefore does not pin absolute Cartesian positions.
- keyword_reference records the inspected supplied local CP2K revision,
  definition file/hash and target; null when disabled. It does not assert
  installed data/binary identity or native acceptance.
- runtime_validated=false. The generator does not inherit source constraints,
  remap atom identities, execute CP2K or certify convergence.

## Generated input JSON: restart and motion output (software 0.2.7)

Schema remains 0.1.0. These additive fields are available in the in-memory
manifest/review and optional JSON; the default writer still creates input only.

- settings.trust_radius: positive finite number, default 0.2; units.trust_radius
  is angstrom. settings.trajectory_format is PDB/XYZ/EXTXYZ, default XYZ.
  Hidden values remain raw requests, not evidence of active output.
- restart_template: filename follows PROJECT with -RESTART.wfn for Gamma or
  -RESTART.kp for non-Gamma. scf_guess=RESTART is a metadata-only suggestion;
  enabled=false, emitted=false, filename_commented=false, guess_commented=false.
  Neither hint is emitted or enabled. CP2K's guess default applies until edited.
  naming_basis describes default restart naming, runtime_verified=false.
  This is not evidence that the file exists or is compatible with the calculation.
- motion_output.enabled: true for GEO_OPT/CELL_OPT, false otherwise.
  trajectory_format and restart_backup_copies=0 describe emitted MOTION/PRINT
  controls; both are null outside optimization.
  trust_radius_angstrom is the effective BFGS/LBFGS radius, null for CG and
  non-optimization tasks, even when settings.trust_radius retains a value.
- wavefunction_output records restart_enabled=true, restart_backup_copies=0,
  section=FORCE_EVAL/DFT/SCF/PRINT/RESTART, runtime_validated=false. This describes
  output controls, not proof of an existing or successfully written wavefunction.
- No trajectory cadence or filename override is imposed. SCF and MOTION each
  explicitly set backup count 0, without disabling restart writing.
  Static keyword/naming checks are not native acceptance or convergence proof.

## Generated input JSON: GFN-xTB branch (software 0.3.1)

Schema remains 0.1.0; analysis contracts are unchanged. Consumers of generator
JSON must branch on settings.method (absent in old configs means DFT) /
method_profile.family before interpreting DFT-specific fields.

- settings adds method (DFT/GFN1-xTB/GFN0-xTB/GFN2-xTB), tblite_available Boolean
  and xtb_accuracy (positive dimensionless, default 1.0). Raw inactive DFT
  defaults are retained; they are not an effective xTB basis/XC/grid.
- method_profile for xTB records family=GFN-xTB, model, upstream_number 30/31/32,
  qs_method=XTB, backend, backend_version=null, tblite_required/user_asserted,
  self_consistent, solver, scc_mixer, convergence_control, intrinsic_dispersion,
  accuracy/unit/accuracy_role, effective_max_scf, parameter_source and data_validation.
  version_compatibility records legacy_gfn1, legacy/new parameter filename,
  modern_tblite, extxyz and target-specific tagged-source URLs/SHA-256 hashes.
  Additive gfn2_ot_enabled is a generator-policy Boolean: true only for target
  2026.2, not a detected runtime capability. Legacy GFN2 OT requests are rejected
  before publication; explicit diag remains required on 2025.2/2026.1. Build/runtime flags
  remain false. count_reference records native/tblite source hashes and the
  reference tblite version; expected_data_sha256 records pinned native files.
  Source reference versions do not establish an installed version.
- explicit_electron_count subtracts charge from model reference occupations;
  electron_count_model=xtb_reference_occupation and electron_reference_counts
  records each element. valence_electron_count=null: these are not GTH valences.
- basis_selection id/number are null (registry_version stays 1),
  basis_validation.status=not_applicable; kinds is empty. poisson_solver=null.
  GPW/GAPW XC, nonlocal, kernel and density objects are not reused for xTB.
- effective_eps_scf=null and effective_max_scf=null for non-SCC GFN0.
  GFN1/2 record emitted CP2K SCF thresholds/limits. GFN2 OT uses CP2K EPS_SCF
  for orbital convergence. Only 2026.2 diagonalization/native SCC uses ACCURACY
  for SCC convergence (not equivalent to EPS_SCF). On 2026.2 OT, accuracy_role
  is numerical setup only; legacy GFN2 targets have accuracy/unit/role=null and
  emit no ACCURACY/SCC_MIXER keyword. Default raw xtb_accuracy stays 1.0.
- data_sources records checked native model/D3 absolute paths/byte hashes;
  emitted_data_files.xtb records actual runtime filenames. data_validation is
  source_bytes_checked or unverified_template for native models, backend_unchecked
  for tblite built-ins. Source-byte checking does not certify a parameter model.
- Source/generated structures, angstrom geometry, coordinate translation,
  constraints, wavefunction_output, motion_output, input_text/input_sha256,
  references and warnings retain their meanings. xTB constraints.keyword_reference
  uses the selected target's tagged definition/hash. All writing still uses the
  shared non-destructive publication policy.
- Initial model/task/spin/PBC restrictions are in the
  [xTB guide](input-generation.md#gfn-xtb-methods-031). No calculation is executed.

## Cube check JSON

- schema_version/source: absolute path, raw-byte sha256, size_bytes.
- comments: two lines; atom_count/atoms: 1-based index, atomic_number, atom_field,
  position. Raw fields, including zero, do not identify potentials/valence counts.
- origin, shape (positive dimensions), signed_counts (original signs), vectors
  (three grid step rows). Header values remain in file units, interpreted by
  length_unit, not implicitly standardized to angstrom.
- sample_span_vectors=(N-1)*v, quadrature_span_vectors=N*v; not a cell derived from
  atom bounding boxes.
- voxel_volume: value=abs(det(vectors)), unit=spatial unit cubed.
- dialect, nullable length_unit, scalar_type, scalar_unit, interpretation.
  unknown is an explicit enum, not zero or proof of density. interpretation records
  requests, pre-assertion inference, and spatial/scalar evidence.
- expected_value_count, traversal (X outer/Y middle/Z inner), statistics, warnings,
  supported_format.
- validation.format_valid=true only after complete reading/checks.
  calculation_settings_verified/real_cp2k_runtime_validated remain false.

Statistics include value_count/minimum/maximum/sum/sum_unit/integral/positive_integral/
negative_integral. Integrals have value/unit/quantity/convention; negative contributions
retain their sign. Known electron density with compatible units uses
quantity=electron_number/unit=electron; spin uses spin_excess_electrons without automatic
magnetic-moment conversion. Unknown scalars/spatial units use raw_numerical_integral,
with units of raw scalar times spatial volume. All use scalar sum times absolute
step determinant, without endpoint weighting, normalization, or data correction.
Damaged/unsupported files exit through existing CLI errors, not format_valid=true JSON.

## Cube difference JSON sidecar

- operation=density_difference; expression subtracts all remaining fields from rho[0];
  expression_sources are ordered paths.
- inputs: ordered full check reports with independent hashes/atoms/grids/units/integrals.
- output: path/sha256/size_bytes, electron-density-difference or spin-density-difference,
  scalar_unit/length_unit/shape/origin/vectors, atoms_from=rho[0],
  atom_fields_preserved=true.
- canonical_grid: normalized bohr comparison grid; output retains AB's numeric grid/units.
- tolerances: grid_atol_bohr, grid_rtol, nonzero_integral_warning_electrons.
- grid_deviations: per-fragment maximum origin/vector components and conservative
  farthest-sample bounds; max_grid_component_deviation_bohr spans all origin/step components.
- density_conversion_factors_to_output_unit: conversion to AB scalar units.
- statistics: output range/sum/integrals and positive/negative contributions.
- generator/warnings/validation: version, physical/numerical limits, and unverified
  calculation-settings/runtime status.

Cube comments encode type/spatial/scalar units/traversal for independent rereading,
not certification of the original calculation. See [the cube guide](cube.md).

## Cube planar profile JSON sidecar (software 0.4.0)

Additive report type; schema stays 0.1.0. Existing report contracts are unchanged.

- operation=planar_density_profile; generator records the software version.
- input: full cube-check report, source byte hash, header, units and statistics.
- axis=x/y/z selects a native grid index, not necessarily a Cartesian direction.
- normal_cartesian: dimensionless unit vector oriented toward increasing index.
- plane_spacing_angstrom: absolute perpendicular step projection;
  quadrature_plane_area_angstrom2: cross-product area times both plane counts;
  origin_projection_angstrom: input origin dotted with the oriented normal.
- planes: zero-based index, distance_angstrom, mean_density_e_per_angstrom3,
  slab_electrons and cumulative_electrons (full-slab sum through current plane).
- total_integral_electrons: final cumulative integral, not a charge-transfer claim.
  Spin fields use alpha-minus-beta excess electrons; meanings come from input.
- density_unit=e/angstrom^3, integral_unit=electron; no electric-charge sign flip,
  periodic recentering, endpoint weighting, interpolation or normalization.
- output: CSV absolute path, exact-byte sha256 and ordered column names.
- warnings/validation: no calculation-settings or charge-transfer certification.

CSV and `<output>.json` are published exclusively using shared staged output;
source parsing must finish successfully, and ordinary failures remove only this
operation's owned output inodes. See [profile conventions](cube.md#5-native-grid-plane-profiles-040).

## CUBE check scalar recognition update (software 0.5.1)

Schema remains **0.1.0**. Additive scalar types (`orbital-amplitude`,
`orbital-density`, `hartree-potential`, `physical-esp`, `electron-potential`)
and units (`bohr^(-3/2)`, `bohr^(-3)`, `hartree/e`, `eV/e`, `kcal/(mol*e)`,
`hartree`, `eV`, `kcal/mol`) supplement existing density types without changing
`cube-diff` or `cube-planar` density-only rules.

- `orbital_header`: nullable dict (`mo_index`, `spin_channel`,
  `frontier_kind`, `raw_frontier_label`, `raw_operator`, `raw_offset`,
  `cp2k_offset_quirk`) for recognized CP2K `WAVEFUNCTION` titles, else `null`.
- `potential_convention`: nullable dict (`convention`,
  `physical_esp_sign_factor`, `sign_conversion_applied`) for recognized CP2K
  `HARTREE POTENTIAL` or `cp2kkit cube-esp` headers, else `null`.
  `sign_conversion_applied` is `true` if the file's production step flipped
  the sign, `false` if it did not (including native CP2K), and `null` for
  older derived ESP headers that omit the field. It is not the sign factor
  for converting the stored values to physical ESP.
- `orbital-density` with `bohr^(-3)` and known length unit reports
  `statistics.integral.quantity="orbital_probability"` (`unit="dimensionless"`);
  all amplitude and potential CUBEs retain `raw_numerical_integral`.

## MO CUBE analysis JSON (software 0.5.1)

Additive `operation: "mo_cube_analysis"` under schema **0.1.0**; see
[MO and ESP contract](cube-mo-esp-contract.md#3-molecular-orbital-cube-contract-cube-mo).

- Single-input reports carry `input`, `orbital_header`, `amplitude_statistics`,
  `normalization`, `localization`, `isosurface_analysis`, `warnings`,
  `validation`, and optional `density_cube`, `planar_csv`, and `rendered_png`.
- In `localization`, both participation-volume fields use compensated
  accumulation of second and fourth powers relative to the running peak
  amplitude; the scale cancels from the volume ratio. They are `null` when
  the sampled norm is zero.
- In `isosurface_analysis`, `primary_recommended_iso` and
  `recommended_isosurfaces` are probability-enclosure estimates.
  `default_display_iso` is the separate binary64 analysis-space threshold
  for `both` in `bohr^(-3/2)`, or `null` if the field is constant, there is no
  estimate, or the fallback is not strictly inside the sampled range for
  either sign.
  The boolean `default_display_iso_adjusted` is `true` when a non-null
  recommendation differs from that threshold, including a change to `null`.
  `default_display_iso_by_sign` adds `both` (equal to `default_display_iso`),
  `pos`, and `neg`. The single-sign values retain the primary recommendation
  if strictly inside the requested sign's magnitude range, use a strictly
  interior midpoint otherwise, or are `null` when no threshold is available.
  These binary64 values do not change the probability estimates or guarantee
  a mesh: `f32` rounding and singleton axes can prevent viewer rendering.
  When viewing or rendering with a single-sign default, the CLI adds a warning to that orbital's
  `warnings` and stderr if the threshold is adjusted or omitted.
- MO CLI and TUI PNG exports add `rendered_png.iso` (the magnitude passed in
  `bohr^(-3/2)`, or `null` if no `--iso` was passed), `rendered_png.iso_sign`
  (`both`, `pos`, or `neg`), and `rendered_png.iso_source` (`explicit`,
  `primary_recommended_iso`, `default_display_iso`,
  `sign_adjusted_default_display_iso`, or `none`). Explicit thresholds are
  passed unchanged. The existing `path`, `sha256`, `size_bytes`,
  `viewer_version`, and `command` fields are unchanged.
- Multi-input reports carry ordered `orbitals` (each a complete single-orbital
  report) and deterministically sorted `summary` rows (`spin_channel`,
  `mo_index`, `path`, `input_index`), with both `primary_recommended_iso` and
  `default_display_iso` per row.

## ESP CUBE analysis JSON (software 0.5.1)

Additive `operation: "esp_cube_analysis"` under schema **0.1.0**; see
[MO and ESP contract](cube-mo-esp-contract.md#4-electrostatic-potential-esp-cube-contract-cube-esp).

- Records `input`, `potential_convention`, `output_convention`,
  `applied_sign_factor`, `unit_conversion_factor`, `raw_statistics`,
  `converted_statistics`, `warnings`, and `validation`.
- Optional sections: `esp_cube`, `planar_csv` (`min_plane_mean`,
  `max_plane_mean`), `density_input` + `grid_comparison` + `surface_analysis`
  (Politzer-Murray descriptors `sigma_pos_sq`, `sigma_neg_sq`, `sigma_tot_sq`,
  `overall_variance`, `nu`, `nu_sigma_tot_sq`, `pi_internal_charge_separation`,
  `mpi_molecular_polarity_index`, discrete vertex extrema, and
  `suggested_color_ranges`), and `rendered_png`.
- Exact shared-face triangles at `density == iso` count once, both between
  tetrahedra within a cell and across cell boundaries. The lower-index cell
  owns the triangle if both neighboring cells emit it. Both barycentric
  weights are computed directly from the distances to the isovalue, with
  half-scaled differences for an overflowing span. Areas use cell-local
  coordinates before adding the world origin for reported positions.
  Two-pass streaming retains `O(N_y * N_z)` memory.
- Positive and negative area and variance terms group whole triangles by
  the sign of their mean potential, without splitting at zero. They can
  omit small opposite-sign regions even if a vertex extremum has that sign.
- `rendered_png.command` can include a temporary signed-count color CUBE
  used for viewer unit compatibility. That path is removed after launch
  completes; staging leaves sources and scalar payload unchanged. Viewer
  overlay colors use trilinear sampling, not the report's piecewise-linear
  Marching-Tetrahedra interpolation or quantitative color ranges.

### MO/ESP viewer provenance and publication

The MO and ESP CLI/TUI bridges check the analyzed primary and mapped color
CUBE SHA-256 digests before launching, using the converted ESP artifact
hash when that file is selected. If staged, the color digest is checked
against the source stream used to build the staged copy. PNG export checks
the original rendered input paths again after the viewer returns, deletes
the PNG on a failed check, and emits no PNG metadata for that render. This
is change detection, not OS snapshot isolation. Interactive launches check
only before opening. `launch_viewer` accepts `--render-png=PATH`, rejects an
empty target in that form, and forwards the split form to the companion.

The CLI checks paths and required `DISPLAY` first, publishes analysis
artifacts and their snapshot sidecars next, then renders PNGs and emits
final CLI JSON. Sidecars omit later viewer-selection warnings and PNG
metadata. A failed render can leave earlier analysis artifacts and verified
batch PNGs without final JSON. A late `--view` error can leave all earlier
outputs intact. Viewer 0.2.2 rejects `NATOMS=0`, cannot mesh singleton-axis
CUBEs, and requires atom alignment for mapped ESP in addition to spatial
alignment. The optional `>=0.1.0` dependency floor is not the headless
feature baseline. See the [viewer contract](cube-mo-esp-contract.md#5-companion-viewer-bridge-and-headless-png-contract)
for the `0.2.1`/`0.2.2` feature and test coverage.
