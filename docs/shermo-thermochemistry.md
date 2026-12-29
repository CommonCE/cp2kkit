# Molecular and surface-mode thermochemistry (built-in RRHO/QH and external Shermo 2.6.2)

Since cp2kkit **0.6.1**, `cp2kkit thermochemistry` defaults to the pure-Python
standard-library **built-in RRHO and quasi-harmonic (`grimme` / `truhlar`)
backend** (`--backend builtin`, `cp2kkit.thermo_builtin`) when `--shermo` is
omitted, requiring no external executable. Supplying `--shermo /path/to/Shermo`
(or `--backend shermo --shermo ...`) retains the explicit external **Shermo
2.6.2** adapter unchanged, and `cp2kkit shermo-read` stays fully compatible.
Neither backend launches CP2K or runs automatically during ordinary `vibration`
inspection. Both backends enforce the same strict CP2K vibration, single-point
smearing/entropy, periodicity, and active-atom consistency gates for
`ideal-gas` and `vibrational-only` models.

Built-in quasi-harmonic conventions match Shermo 2.6.2 directly:
- **`grimme`** (matching Shermo `-ilowfreq 2`): computes Grimme (2012) free-rotor
  interpolation weight `w(nu)` and free-rotor entropy `S_R(nu)` at the unscaled
  wavenumber `nu`, applies `scale_s` only to the harmonic oscillator entropy
  `S_H(nu * scale_s)`, and keeps `ZPE`, `U(T)-U(0)`, and `CV` harmonic.
- **`truhlar`** (matching Shermo `-ilowfreq 1`): raises modes with unscaled
  `nu < omega0` to `omega0` (without multiplying the floor by scale factors) for
  `U(T)-U(0)`, `S_vib`, and `CV`, while keeping `ZPE` unraised harmonic.
- Unlike external Shermo's Fortran `F12.3` output-field limit, the pure-Python
  built-in backend accepts arbitrary finite positive pressures (including UHV
  low-pressure states such as `1e-6 atm`). In `ideal-gas` mode, pass
  `--symmetry-number` explicitly for symmetric molecules (default `sigma=1` with
  an explicit warning).

## Usage

```bash
# Built-in pure-Python backend (default in 0.6.1; supports harmonic, grimme, truhlar)
cp2kkit thermochemistry vibration.out \
  --energy-output larger-basis-single-point.out \
  --geometry optimized.xyz --frame 0 --element-masses O=15.994915 H=1.007825 \
  --multiplicity 1 --symmetry-number 2 --confirm-reference \
  --temperature-k 298.15 --pressure-atm 1 --low-frequency grimme -o thermo.json

# External Shermo 2.6.2 (ideal-gas, imode=0; supplying --shermo selects shermo backend)
cp2kkit thermochemistry vibration.out --shermo /path/to/Shermo \
  --energy-output larger-basis-single-point.out \
  --geometry optimized.xyz --frame 0 --masses-amu 15.994915 1.007825 1.007825 \
  --multiplicity 1 --confirm-reference --temperature-k 298.15 --pressure-atm 1 \
  --low-frequency grimme --frequency-scale 1 -o thermo.json

# Surface partial-Hessian vibrational-only model (builtin default; add --shermo for imode=1)
cp2kkit thermochemistry slab-freq.out \
  --thermo-model vibrational-only --active-atoms 181-183 \
  --energy-output slab-sp.out --geometry slab-optimized.extxyz --frame 0 \
  --element-masses Ga=69.7230 O=15.9994 H=1.0079 \
  --multiplicity 1 --confirm-reference --temperature-k 298.15 \
  --low-frequency harmonic --frequency-scale 1 -o surface-thermo.json

cp2kkit shermo-read existing-shermo-stdout.txt -o imported.json
```

### CLI, TUI, and Python entry points

- **Backend selection:** `--backend builtin` is the default when `--shermo` is
  omitted; passing `--shermo PATH` selects `--backend shermo` (combining
  `--shermo` with `--backend builtin` fails). Built-in-only options
  (`--low-frequency truhlar`, `--low-frequency-cutoff`, `--grimme-b-av`,
  `--symmetry-number`, `--scale-zpe`, `--scale-heat`, `--scale-s`, `--scale-cv`)
  are rejected under `--backend shermo` rather than silently ignored.
- **Explicit references:** Supply either `--masses-amu` (one mass per atom in
  XYZ order) or `--element-masses EL=MASS ...` (mutually exclusive; must cover
  every element in the XYZ frame; no built-in mass table), the 0-based XYZ
  `--frame`, spin `--multiplicity`, and `--confirm-reference`. Use
  `--energy-output` for composite thermochemistry (e.g., larger-basis single
  point on the **same** optimized geometry) and 1-based `--segment` / `--block`
  / `--energy-segment` when outputs are ambiguous.
- **TUI:** Main **7** opens the vibration observation directly; choose **t**
  for built-in thermochemistry or **s** for external Shermo 2.6.2 (select
  `ideal-gas` or `vibrational-only`, supply explicit geometry/masses, and
  confirm). The currently loaded structure is never reused implicitly, and a
  CP2K output modified since inspection is refused.
- **Python API:**
  - Built-in (`cp2kkit.thermo_builtin`):
    - `run_builtin_thermochemistry(output_path, geometry_path, *, frame, masses_amu=None, element_masses=None, multiplicity, temperature=298.15, pressure=1.0, scale=1.0, scale_zpe=None, scale_heat=None, scale_s=None, scale_cv=None, low_frequency=None, low_frequency_cutoff_cm_1=100.0, grimme_b_av_kg_m2=1e-44, symmetry_number=None, confirm_reference=False, segment=None, block=None, expected_source_sha256=None, energy_output=None, energy_segment=None, thermo_model='ideal-gas', active_atoms=None)`
    - `compute_rrho_from_modes(frequencies_cm_1, *, electronic_energy_hartree, multiplicity, thermo_model='ideal-gas', positions_angstrom=None, masses_amu=None, temperature_k=298.15, pressure_atm=1.0, symmetry_number=None, low_frequency=None, low_frequency_cutoff_cm_1=100.0, grimme_b_av_kg_m2=1e-44, scale_zpe=1.0, scale_heat=1.0, scale_s=1.0, scale_cv=1.0)`
  - External Shermo (`cp2kkit.thermochemistry`):
    - `run_shermo(output_path, geometry_path, *, executable, frame, masses_amu=None, multiplicity, temperature=298.15, pressure=1.0, scale=1.0, low_frequency=None, confirm_reference=False, segment=None, block=None, timeout=30, expected_source_sha256=None, energy_output=None, energy_segment=None, thermo_model='ideal-gas', active_atoms=None, element_masses=None)`
    - `read_shermo(path)`

  All functions return a report dictionary without writing files;
  `expected_source_sha256` optionally pins the selected CP2K bytes.

## Supported scope and provenance

- Two explicit thermal models (never auto-selected from PBC, atom count or filename):
  - **`ideal-gas` (`imode=0`, default):** isolated unconstrained molecular minimum,
    non-periodic XYZ frame, non-`XYZ` CP2K vibration report, `displacement_atoms`
    matching every XYZ atom in order, strictly positive frequencies with mode count
    `3N-5` or `3N-6` matching Shermo's linearity, default `--low-frequency grimme`.
    Uses `--energy-output` when provided, or the unique native vibration footer.
  - **`vibrational-only` (`imode=1`, added in 0.4.7):** selected-mode surface/adsorbate
    correction omitting translational and rotational contributions. Requires an
    explicit 1-based `--active-atoms` list/range matching `displacement_atoms`
    (indices, elements and order) in the full reference XYZ frame (periodic extXYZ
    or plain XYZ), no gas-phase `ROT|` projection, strictly positive modes with
    exact count `3 * active_atom_count`, and an explicit independent full-system
    single-point `--energy-output` (CP2K skips its molecular footer when atoms are
    frozen). Invokes Shermo with `-imode 1 -PGlabel C1` (bypassing molecular SYVA
    point-group detection on periodic slabs) and defaults `--low-frequency` to
    `harmonic`. Explicit `--low-frequency grimme` is permitted with an explicit
    warning that Grimme's free-rotor average moment-of-inertia convention is not
    calibrated to a periodic surface/adsorbate coordinate set; compare against
    `harmonic` independently.
- Both models require a strict CP2K 2026.2 vibration report and reject explicit
  SCF nonconvergence text in the pre-table segment. Text checks do not certify
  convergence, an actual minimum, geometry match or numerical accuracy.
- An explicitly supplied single-point output must have a selected `ENERGY` or
  `ENERGY_FORCE` segment with one total energy in Hartree, a unique associated
  converged SCF summary and text quality passing (including a program-end
  marker and no damaged energy records). Printed multiplicity, when available,
  must agree. Within that selected segment only (unselected segments in
  multi-segment outputs do not interfere):
  - **Electronic entropy / smearing gate:** if the selected segment reports a
    nonzero Fermi-Dirac `Electronic entropic energy` (`-T_e S_e`), a nonzero
    Gaussian/Methfessel-Paxton/Marzari-Vanderbilt `Smearing free energy
    correction` (a numerical smearing correction, kept distinct from physical
    electronic entropy), a `Total energy (extrapolated to T->0)` or `Total
    energy (extrapolated to sigma->0)` differing from `Total FORCE_EVAL` energy,
    or a recognized-but-damaged/unsupported record (including missing colon,
    broken unit bracket, unsupported unit or trailing tokens), `run_shermo`
    rejects the run before launching Shermo. No automatic extrapolation
    substitution or correction subtraction is performed, and raw `ENERGY` parser
    semantics are unchanged. Explicit zero (`0.0` / `-0.0`) is accepted;
    genuinely unprinted records stay `status: "missing", value: null` (never
    rewritten to zero).
  - **Full-system consistency gate:** if the selected segment prints a total
    atom count (`- Atoms:`), it must use the native colon format and equal the
    **full** reference XYZ atom count (not `active_atoms`). If it prints
    `CELL|`/`POISSON| Periodicity`, it must use native whitespace-only
    separation (rejecting non-native punctuation such as `Periodicity: XY`),
    be internally consistent, and agree with the selected vibration segment
    periodicity, the reference XYZ periodicity (when known), and `ideal-gas`
    (`NONE`). Damaged, conflicting or contradicting records are rejected before
    Shermo launches; genuinely unprinted records remain `missing` without
    guessing, and `--confirm-reference` does not bypass or replace these checks.
  This route does not require the frequency output to print a reference energy,
  and does not fall back to the frequency output on failure.
  In `ideal-gas` mode without a single-point output, the unique native vibration
  footer `kJ/mol` value is converted with the CP2K v2026.2 `physcon.F` convention.
  Ordinary force-evaluation energies from the vibration run are never substituted.
- Printed multiplicity from the vibration segment must also match the request.
  If both selected segments report charge, the values must agree. Conflicting
  or unsupported printed charge/multiplicity records are rejected before Shermo
  launches. Missing records are not inferred; the caller still asserts that
  both sources describe the same electronic state.
- The `.shm` has coordinates in angstrom, explicit caller-supplied masses in amu,
  signed wavenumbers in cm^-1 (all positive for this scope), reference energy in
  Hartree, and one electronic level at 0 eV with degeneracy equal to the supplied
  multiplicity. No excited levels, mode deletion or imaginary-frequency
  reinterpretation.
- Single positive temperature (default 298.15 K), pressure (default 1 atm;
  recorded from Shermo's printed running parameters, unused in `imode=1` U/H/G
  because translation and `PV` are omitted), and a shared positive scale for
  ZPE, thermal vibration, entropy and CV (default 1). In `ideal-gas` mode, Shermo
  determines point group and rotational symmetry; review those values for nearly
  symmetric geometries and isotopes. No pressure/temperature scans, solution
  standard-state conversion, ensembles, periodic phonon q-point integration,
  adsorption free-energy subtraction or transition-state thermochemistry.
- Invocation is local, without a shell, in a new temporary directory with
  stdin closed and a timeout (default 30 s). Only use a trusted executable;
  the working directory is not an OS sandbox. `-noset` isolates calculations
  from local/external `settings.ini`; no arbitrary native arguments are accepted.
  The exchange and scratch files are removed on return. Zero exit alone is
  insufficient: require the version banner, settings, mode-specific `imode=0` or
  three `imode=1` markers, complete numeric totals (including `U == H` equality
  for `imode=1`), and check managed settings and mode count against the request.
  `shermo-read` parses both supported `imode=0` and `imode=1` stdout formats
  without asserting a CP2K association or process exit. It reports the printed
  totals, not any supplemental concentration-corrected line.

## Result and errors

Both backends emit schema `0.1.0` JSON independent of CP2K parse and generator
manifests, with distinct Hartree `electronic_energy`, `zero_point_energy`,
`thermal_corrections` (`U`/`H`/`G`), and `corrected_totals` (`U`/`H`/`G`):

- **Built-in (`operation: "builtin_thermochemistry"`, `backend: "builtin"`):**
  includes `thermo_model`, `standard_state`, `temperature` (`K`), `pressure`
  (`atm`), `rotational_symmetry_number` + `rotational_symmetry_origin` (`null`
  in `vibrational-only`), `linear`, `inertia`, `mode_count`,
  `damped_low_frequency_mode_count`, `low_frequency_treatment`,
  `low_frequency_cutoff` (`cm^-1` or `null`), `grimme_b_av_kg_m2` (`float` or
  `null`), `low_frequency_formula`, `frequency_scales` (`sclZPE`/`sclheat`/
  `sclS`/`sclCV`), `entropy`, `heat_capacity_cv`, `heat_capacity_cp`,
  per-channel `components` (`translation`/`rotation`/`vibration`/`electronic`),
  `warnings`, and `cp2k_reference` (when called via `run_builtin_thermochemistry`).
- **External Shermo (`operation: "shermo_thermochemistry"`):** preserves line
  evidence at Shermo's display precision, `thermo_model`, `imode` (`0`/`1`),
  `standard_state`, `point_group`, `rotational_symmetry_number`, `linear`
  (`null` for `imode=1`), `source` (stdout hash/bytes), `warnings`, and (for
  managed runs only) `cp2k_reference` + `external_run` (executable, argv,
  timeout, exit status, bounded stderr excerpt). `shermo-read` omits
  `cp2k_reference` and `external_run`.
- **Shared `cp2k_reference` provenance:** records vibration source/block,
  `periodicity`, `thermo_model`, `hessian_atom_scope` (`"full_molecule"` or
  `"partial_active_atoms"`), `active_atoms`, reference XYZ frame, explicit
  masses and multiplicity, normalized `reference_state`,
  `printed_electronic_energy` (vibration footer when present, else `null`), and
  `selected_electronic_energy` (`cp2k_single_point` with selected-segment
  `atom_count`, `periodicity`, `electronic_entropic_energy`,
  `smearing_free_energy_correction`, `extrapolated_t0_energy`, and
  `extrapolated_sigma0_energy` provenance, or `cp2k_vibration_footer`).

CLI defaults to stdout; `-o` creates an exclusive new file and warnings go to
stderr. Exit codes: **2** usage/invalid reference/timeout/nonzero tool exit,
**3** CP2K ambiguity, **4** unsupported or incomplete output, **5** target
collision. Failure publishes no file. Automated tests use synthetic records and
mocked Shermo processes; see [third-party notices](../THIRD_PARTY_NOTICES.md#shermo)
for the reviewed Shermo source and terms.
