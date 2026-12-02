# Molecular orbital and ESP CUBE post-processing contract (software 0.5.1)

This contract defines the public Python API, CLI, TUI routes, output fields,
units, viewer bridge behavior, and scientific validation boundaries for
molecular orbital (`cube-mo`) and electrostatic potential (`cube-esp`) CUBE
post-processing introduced in software **0.5.1** (exchange schema **0.1.0**).
See the [public contract index](contracts.md) and [CUBE guide](cube.md).

## 1. Entry points

- **Python API:**
  - `cp2kkit.cube.check_cube`, `cp2kkit.cube.compare_cube_grids`
  - `cp2kkit.cube_mo.analyze_mo_cube`, `cp2kkit.cube_mo.analyze_mo_cubes`,
    `cp2kkit.cube_mo.resolve_display_iso`
  - `cp2kkit.cube_esp.analyze_esp_cube`
  - `cp2kkit.viewer`: `viewer_version`, `render_cube_png`, `view_mo_cube`,
    `render_mo_cube_png`, `esp_view_options`, `view_esp_surface`,
    `render_esp_surface_png`
- **CLI:**
  - `cp2kkit cube-mo PATH [PATH ...]`
  - `cp2kkit cube-esp PATH`
  - `cp2kkit cube-check PATH` (extended scalar recognition; density subtraction
    and density planar profiles keep their density-only scope)
  - `cp2kkit view [PATH]` (upgraded with headless `--render-png` and viewer
    style/camera/color-scale flags)
- **TUI (`cp2kkit` / `cp2kkit --plain`):**
  - Main **6 / 4**: `Analyze molecular orbital CUBE` (`cube_mo`)
  - Main **6 / 5**: `Analyze electrostatic potential (ESP) CUBE` (`cube_esp`)
  - Top-level main menu `1–7` and `6/1–6/3` remain unchanged.

## 2. Scalar recognition, units, and 0.4.1 behavioral migration

### Behavioral migration from 0.4.1

Software 0.4.1 intentionally left CP2K `-Quickstep-` `HARTREE POTENTIAL` and
`WAVEFUNCTION ...` CUBEs as `scalar_type="unknown"`, `scalar_unit="unknown"`.
Since **0.5.1**:

- CP2K `-Quickstep-` with title `HARTREE POTENTIAL` is recognized as
  `scalar_type="hartree-potential"`, `scalar_unit="hartree/e"`, with
  `potential_convention={"convention": "cp2k-v-hartree",
  "physical_esp_sign_factor": -1, "sign_conversion_applied": false}`.
- CP2K `-Quickstep-` with title matching
  `WAVEFUNCTION <mo_index> spin <spin_channel> [i.e. (HOMO|LUMO) (+|-) <offset>]`
  is recognized as `scalar_type="orbital-amplitude"`,
  `scalar_unit="bohr^(-3/2)"`, with `orbital_header` metadata.
- Derived outputs written by `cp2kkit` carry explicit producer metadata:
  - `cp2kkit cube-mo orbital-density`: `scalar_type="orbital-density"`,
    `scalar_unit="bohr^(-3)"`; `cube-check` integrates with
    `quantity="orbital_probability"`, `unit="dimensionless"` (volume reconciled
    to `bohr^3`).
  - `cp2kkit cube-esp <physical-esp|electron-potential>`:
    `scalar_type` in `("physical-esp", "electron-potential")` and `scalar_unit`
    in `POTENTIAL_UNITS[scalar_type]`. `sign_conversion_applied` describes
    that file's production step: `true` for an actual sign flip (factor `-1`),
    `false` for no flip (factor `+1`), or `null` for an older derived header
    without the field. It is independent of `physical_esp_sign_factor`,
    which describes the sign needed to convert the stored values to physical ESP.
- `cube-diff` and `cube-planar` continue to reject all non-density scalar types
  (`orbital-amplitude`, `orbital-density`, `hartree-potential`, `physical-esp`,
  `electron-potential`). Unrecognized titles (e.g., `TOTAL DENSITY`) remain
  `unknown`.
- All non-density, non-orbital-density types continue to report
  `raw_numerical_integral` in `cube-check`, never `electron_number`.

### CP2K 2026.2 orbital title offset quirk

In inspected CP2K 2026.2 `qs_scf_post_gpw.F`, occupied `MO_CUBES` titles print
`ivector - homo` (so `HOMO-1` prints `HOMO - -1`), and diagonalization
unoccupied `MO_CUBES` calls can print `LUMO + 2*homo` instead of `LUMO + 0`.
`CubeReader` treats `mo_index` and `spin_channel` as authoritative, preserves
`raw_frontier_label`, `raw_operator`, and `raw_offset` verbatim in
`orbital_header`, and sets `cp2k_offset_quirk=true` when `raw_offset < 0` or
`(raw_frontier_label == "LUMO" and raw_offset >= mo_index)`.

### CODATA 2018 unit constants

Consistent with `structure.BOHR_TO_ANGSTROM = 0.529177210903`:

- `HARTREE_TO_EV = 27.211386245988` (`1 hartree/e = 27.211386245988 eV/e`)
- `HARTREE_TO_KCAL_MOL = 627.5094740631` (`1 hartree/e = 627.5094740631 kcal/(mol*e)`)

## 3. Molecular orbital CUBE contract (`cube-mo`)

### Parameters and scope

- Requires `scalar_type="orbital-amplitude"`, `scalar_unit="bohr^(-3/2)"`, and
  a resolved spatial `length_unit` (`bohr` or `angstrom`); otherwise raises
  `KitError` (exit 2). Generic CUBEs require explicit `--scalar-type
  orbital-amplitude --scalar-unit 'bohr^(-3/2)'`.
- Optional `--iso VAL` (finite `> 0`), `--enclose-fraction F` (`0 < F < 1`,
  used as `primary_target_enclose_fraction`; default `0.85`), `--norm-atol TOL`
  (finite `>= 0`, default `0.02`).
- Single-input-only derived exports: `--write-density-cube PATH` (`|\psi|^2`
  CUBE + `<PATH>.json`) and `--planar-csv PATH` (`--axis x|y|z`, native-grid
  plane-averaged `|\psi|^2` CSV + `<PATH>.json`).
- Multi-input mode analyzes every input in caller order (`orbitals`) and builds
  a deterministically sorted `summary` list (`(spin_channel is None,
  spin_channel, mo_index is None, mo_index, path, input_index)`).

### Viewer isovalue selection

- `resolve_display_iso(report, iso_sign="both", explicit_iso=None)` takes a
  single-orbital report and returns `(iso, iso_source, warning_or_none)`.
  It returns an explicit value unchanged with source `explicit` and no extra
  warning. Otherwise it uses `default_display_iso_by_sign[iso_sign]`; a
  `null` result means cp2kkit omits `--iso`, not that the viewer will suppress
  surfaces. Existing `both` warnings are in the analysis report.
- For CLI viewing or rendering with `--iso-sign pos` or `neg`, a changed
  default warns that the threshold was adjusted for the requested lobe and
  that the probability estimate is unchanged. If no drawable default is
  available for that sign, a warning explains that no default isovalue was
  passed. The CLI records such warnings in the orbital's `warnings` and
  prints them to stderr. `--render-dir` resolves the threshold separately
  for each orbital. An explicit `--iso` bypasses sign-specific adjustments
  and warnings, even if the viewer cannot draw that threshold.

### Streaming metrics and outputs (`operation: "mo_cube_analysis"`)

- **O(1)-memory compensated pass:**
  - `amplitude_statistics`: `value_count`, `minimum`, `maximum`, `max_abs`,
    `signed_integral` (raw), `unit: "bohr^(-3/2)"`.
  - `normalization`: `l2_norm` ($\int |\psi|^2\,dV$, dimensionless),
    `expected_norm: 1.0`, `deviation_from_unit`, `norm_atol`,
    `within_tolerance`, `positive_lobe_weight`, `negative_lobe_weight`,
    `positive_fraction`/`negative_fraction` (`null` if `l2_norm == 0`),
    `phase_arbitrary: true`. Deviation beyond `norm_atol` emits a warning
    without rescaling.
  - `localization`: periodic-shift-invariant
    `inverse_participation_volume_bohr3` and
    `inverse_participation_volume_angstrom3` ($V_{\text{IPR}} = N_2^2 / \int
    |\psi|^4\,dV$, `null` if the sampled norm is zero). Accumulation uses
    compensated sums of second and fourth powers relative to the running
    peak amplitude, rescaling both sums at each new peak. The common scale
    cancels from the ratio; this avoids squaring unscaled voxel probabilities
    solely to compute $V_{\text{IPR}}$. Norm and other metrics still use the
    unscaled squared amplitudes. The report also includes `raw_grid_centroid_angstrom`,
    `raw_grid_std_angstrom`, and `raw_grid_rms_radius_angstrom` (`null` if
    `l2_norm == 0`). Raw-grid moments do not unwrap periodic boundaries and are
    explicitly warned as origin/wrap-dependent.
  - `isosurface_analysis`: exact `enclosed_fraction`, `enclosed_probability`,
    `enclosed_volume_angstrom3`, `positive_voxel_count`, and
    `negative_voxel_count` when `--iso` is supplied (`null` otherwise); plus
    `recommended_isosurfaces` for `(0.50, 0.80, 0.85, 0.90)` using a fixed
    2600-bin log-spaced magnitude histogram over `[1e-10, 1e3]`
    (`method: "log_histogram_estimate"`, `null` if a target falls in the
    underflow bin). `primary_recommended_iso` is the probability-enclosure
    estimate for the primary target, not a drawing threshold.
  - `default_display_iso` is the separate display threshold in `bohr^(-3/2)`
    for `--iso-sign both` (the CLI default and the TUI behavior). It retains
    the estimate if either sign of the threshold lies strictly inside the
    sampled field range. Otherwise it uses 99% of the peak magnitude or,
    for a one-sign field, the larger of that and the midpoint of its
    magnitude range, but only if that candidate is strictly interior for
    at least one sign. It is `null` for a constant field, a missing estimate,
    or a fallback that fails the strict-interior check in binary64.
    `default_display_iso_adjusted` is `true` when an available estimate
    differs from this threshold, including a change to `null`. The report
    warns about adjustments, constant fields, or an unavailable interior
    default when a nonconstant field has a recommendation. Multi-input summary rows
    retain the primary recommendation and the `both` display threshold.
  - `default_display_iso_by_sign` records the default magnitude for each
    sign choice: `both` equals `default_display_iso`, and `pos`/`neg` use
    the sampled magnitude range of the requested sign, clipping the lower
    bound at zero when the sampled field spans that boundary. They retain
    the primary estimate if strictly inside that range, otherwise use its
    midpoint if strictly inside. The selected value is `null` if there is
    no estimate, the field is constant, the requested sign is absent, or
    there is no representable interior midpoint. These binary64 analysis-space
    thresholds do not change the probability estimates or guarantee a rendered
    mesh. The companion viewer can round distinct values to the same `f32`
    amplitude and cannot build a CUBE isosurface on a singleton-axis grid.
- `--planar-csv` columns: `index`, `distance_angstrom`,
  `mean_orbital_density_per_angstrom3`, `slab_probability`,
  `cumulative_probability` (same oriented-normal skew-cell geometry and
  `MAX_PLANES = 100000` limit as [planar density profiles](cube.md#5-native-grid-plane-profiles-040)).
- `validation` always records `format_valid: true`,
  `scf_convergence_verified: false`, `virtual_convergence_verified: false`,
  `phase_arbitrary: true`.

## 4. Electrostatic potential (ESP) CUBE contract (`cube-esp`)

### Sign convention and unit resolution

- `--potential-convention auto|cp2k-v-hartree|physical-esp` (default `auto`):
  - `auto` accepts recognized CP2K `HARTREE POTENTIAL` (`cp2k-v-hartree`) and
    `cp2kkit cube-esp` derived CUBEs (`physical-esp` or `electron-potential`).
  - Untagged/generic CUBEs fail under `auto` (`KitError`, exit 2); the caller
    must explicitly declare `--potential-convention` and (if non-atomic units)
    `--scalar-unit`.
  - Explicit conventions conflicting with a recognized header fail (`KitError`).
- `--output-convention physical-esp|electron-potential` (default `physical-esp`):
  - `physical-esp`: $+1e$ probe convention (`applied_sign_factor = -1` when
    converting from CP2K `v_hartree`). Canonical units: `hartree/e` (aliases
    `au`, `hartree`), `eV/e` (aliases `eV`, `V`), `kcal/(mol*e)` (alias
    `kcal/mol`).
  - `electron-potential`: $-1e$ electron potential energy convention (retains
    CP2K sign). Canonical units: `hartree`, `eV`, `kcal/mol`.
- Both `raw_statistics` and `converted_statistics` report exact population
  `minimum`, `maximum`, `mean`, `std`, `value_count`, and `unit`.

### Optional derived artifacts

- `--write-esp-cube PATH`: streams converted CUBE + `<PATH>.json` via
  `staged_files`, allowing lossless round-trips into `cube-check` or `cube-esp`.
- `--planar-csv PATH` (`--axis x|y|z`): exports native-grid skew-cell plane
  statistics (`index`, `distance_angstrom`, `mean_potential`, `min_potential`,
  `max_potential`, `std_potential`, `unit`) plus `min_plane_mean` and
  `max_plane_mean`. **Limitation:** periodic potential zero is
  reference-dependent; no vacuum plateau, dipole correction, Fermi level, or
  work function is inferred.

### Density-isosurface ESP quantitative analysis (`--density-cube`)

- Validates `--density-cube` has `scalar_type == "electron-density"` and aligns
  with the potential grid via `compare_cube_grids` (`--grid-atol 1e-6` bohr,
  `--grid-rtol 0`); `--density-iso` must be finite and positive (default
  `0.001` in `e/bohr^3`, matching the density-unit convention).
- Uses streaming two-X-slab 6-tetrahedra Marching-Tetrahedra (`MAX_SURFACE_TRIANGLES
  = 2_000_000`, `O(N_y * N_z)` memory) over two consistent streamed passes
  (aborting with `ParseError` if either source changes between passes).
  Edge interpolation computes both barycentric weights directly from the
  distances to the isovalue, using half-scaled differences if the density
  span overflows. It does not obtain either weight by subtracting the other
  from one. It retains exact endpoint intersections. Triangle areas use
  cell-local Cartesian displacements, so a large common origin translation
  does not collapse the area. The cell origin is added only for reported world
  positions, which still have binary64 rounding limits.
  An exact `density == iso` triangle shared by two Kuhn tetrahedra in one
  cell counts once, using a cell-local set of corner triples. Across cell
  boundaries, the lower-index cell owns an exact triangle emitted by both
  neighbors. A triangle emitted by only one cell, as on a monotonic
  exact-face crossing, is retained. Ordinary interior crossings are unchanged.
  Reported fields include:
  - `triangle_count`, `density_iso_e_per_bohr3`, `unit`
  - `total_area_angstrom2`, `positive_area_angstrom2`,
    `negative_area_angstrom2`, `positive_area_fraction`, `negative_area_fraction`
  - `surface_min` / `surface_max`: discrete vertex extrema on the extracted
    surface (`value`, `unit`, `position_angstrom`, and unwrapped `nearest_atom`
    with 1-based `index`, `atomic_number`, `symbol`, `distance_angstrom` or
    `null` if `atom_count == 0`).
  - `overall_average`, `positive_average`, `negative_average` (area-weighted
    triangle means; `null` when the corresponding sign area is zero).
  - Murray & Politzer (2011) surface descriptors:
    - `overall_variance`: pooled area-weighted variance around `overall_average`
    - `sigma_pos_sq`, `sigma_neg_sq`: sign-resolved area-weighted variances
      (`null` if that sign area is zero)
    - `sigma_tot_sq`: `sigma_pos_sq + sigma_neg_sq` (when `total_area > 0`,
      treating missing sign term as `0.0`; `null` if zero triangles)
    - `nu`: $\sigma_+^2 \sigma_-^2 / (\sigma_{\text{tot}}^2)^2$ (`null` if
      either sign area is zero or both variances are zero)
    - `nu_sigma_tot_sq`: $\nu \cdot \sigma_{\text{tot}}^2$ (`null` if `nu` is
      `null`)
    - `pi_internal_charge_separation`: $\frac{1}{A}\sum A_k |V_k - \bar{V}_S|$
    - `mpi_molecular_polarity_index`: $\frac{1}{A}\sum A_k |V_k|$ (Liu, Lu &
      Chen 2021)
  - `suggested_color_ranges`: area-weighted histogram estimates
    (`percentile_2_98`, `symmetric_98`, and `full_range`).
- **Sign grouping approximation:** Triangles that straddle zero potential
  are assigned by triangle-mean sign, not split along the zero-potential
  line. A small opposite-sign region can therefore be omitted from that
  sign's area and variance terms even when `surface_min` or `surface_max`
  has that sign.
- `validation` always sets `format_valid: true`,
  `calculation_settings_verified: false`, `work_function_verified: false`,
  `all_electron_nuclear_esp: false`. No periodic surface wrapping is applied.

## 5. Companion viewer bridge and headless PNG contract

- **Headless rendering:** `viewer.launch_viewer` bypasses `require_x11_display()`
  whenever `--render-png` (or `--render-png=...`) is present, allowing batch
  `cp2kkit view --render-png`, `cp2kkit cube-mo --render-png/--render-dir`,
  `cp2kkit cube-esp --render-png`, and TUI `6/4` & `6/5` `p` PNG export with
  `DISPLAY` unset. The launcher normalizes `--render-png=PATH` to two
  arguments before invocation and rejects an empty `PATH` in that form.
  Interactive `--view` / TUI `v` still require `DISPLAY`.
- **Anti-double-flip guarantee for ESP:**
  - When `--write-esp-cube` is supplied, `viewer.esp_view_options` selects the
    newly exported converted CUBE with `flip_color_sign=False`.
  - Without a converted export, `flip_color_sign` is set to
    `applied_sign_factor == -1`. The viewer flag affects mapped colors,
    not standalone potential lobes.
  - With `--density-cube`, `esp_view_options` converts `density_iso` from
    `e/bohr^3` into the density CUBE's native scalar unit (`e/angstrom^3` when
    applicable), passes `--iso-sign pos`, maps potential via `--color-cube`,
    and defaults `--colormap` to `rwb`.
  - The viewer samples the overlay trilinearly, while the report interpolates
    linearly within the Marching-Tetrahedra mesh. Even the sign at the same
    spatial point can differ. The PNG is a visualization, not a quantitative
    reproduction of the report's extrema, sign areas, or suggested color ranges.
- **Color CUBE spatial units:** The viewer resolves the overlay units from
  the color CUBE's own header, independently of the primary density CUBE.
  ESP passes the resolved potential unit as `color_cube_length_unit` to
  `view_cube` / `render_cube_png`. If the header and signed counts are not
  safe for both viewer 0.2.1 and 0.2.2, the bridge streams a temporary copy
  with positive counts for bohr or negative counts for angstrom. Origin,
  step vectors, atoms and scalar payload are preserved; neither input is
  modified and no sign or scalar conversion is done by staging. The copy
  is removed after the foreground viewer exits, including on errors.
  `rendered_png.command` records the actual invocation, so a staged color
  path in that command is not reusable. Generic calls that omit
  `color_cube_length_unit` keep viewer-side unit inference.
- **Viewer input constraints:** Successful analysis does not imply viewer
  acceptance. Viewer 0.2.2 rejects `NATOMS=0`, does not generate isosurfaces
  on singleton-axis grids, and checks atom alignment for mapped ESP in
  addition to grid alignment. Use corresponding atom counts, elements, order,
  and positions for the overlay and primary CUBEs. The analysis grid check is
  spatial only; it does not certify viewer atom alignment.
- **Version compatibility:** `cp2kkit` stays pure Python. `cp2kkit-viewer>=0.1.0`
  is the optional dependency floor, not a promise that every version at that
  floor supports headless or mapped CUBE rendering. Bridge unit regressions mock
  both the `0.2.1` baseline argument set and `0.2.2` styling/color-scale
  arguments; bounded synthetic headless smoke checks (`DISPLAY=` unset) were
  recorded for `0.2.1` (base MO `--iso-sign pos` and mixed-unit angstrom/bohr
  ESP overlay without `0.2.2`-only flags) and `0.2.2` (expanded options and
  render-provenance matrix), without certifying interactive X11 rendering or
  older versions down to `>=0.1.0`. The `0.2.2` flags `--iso-palette`,
  `--color-range`, `--color-symmetric`, and `--colorbar-label` are forwarded
  only when explicitly requested.
- **Overwrite protection & provenance:** `render_cube_png` and CLI preflight
  (`_preflight_cube_outputs`) reject existing paths and dangling symlinks (exit
  5 `OutputExists`) before invoking the viewer, forbid `--overwrite` during
  `cube-mo`/`cube-esp` PNG exports, reject duplicate `--render-dir` stems before
  creating the directory, and record `rendered_png` (`path`, `sha256`,
  `size_bytes`, `viewer_version`, `command`) inside the JSON report. MO
  CLI and TUI PNG exports also record `iso` (magnitude in `bohr^(-3/2)`,
  `null` if `--iso` was omitted), `iso_sign` (`both`, `pos`, or `neg`), and
  `iso_source`: `explicit`, `primary_recommended_iso`, `default_display_iso`
  (adjusted `both` default), `sign_adjusted_default_display_iso` (adjusted
  single-sign default), or `none`. These are additive invocation fields,
  not measurements of surfaces drawn by the viewer.
- **Input byte verification:** MO and ESP CLI/TUI workflows pass the
  analyzed source SHA-256 digests (or the produced ESP artifact digest when
  it is selected) as `expected_sha256` for the primary CUBE and
  `color_cube_expected_sha256` for a mapped overlay. Python viewer entry
  points accept those keywords optionally. The bridge checks the raw bytes
  before launch; if the overlay needs staging, it hashes the same source
  stream used to make the staged copy, including the original header.
  After a successful PNG render, it checks the original primary and overlay
  paths again, even when the overlay was staged. A failed recheck removes the
  unverified PNG and raises `ParseError`; no PNG metadata is returned.
  Interactive viewing checks only before launch. These checks detect changes
  at their read boundaries but do not provide OS snapshot isolation or prove
  what a subprocess read if a direct path changes and is restored between
  checks. Direct `cp2kkit view` does not analyze or fingerprint CUBEs.

## 6. Errors, filesystem protection, and non-goals

- Exit codes remain: `0` success, `2` usage/`KitError`/I/O/missing `DISPLAY`,
  `4` malformed/truncated/mutated CUBE (`ParseError`), `5` existing target or
  dangling symlink (`OutputExists`), `6` missing `cp2kkit-viewer` executable
  (`MissingDependency`).
- Source CUBEs are always opened read-only. Derived CUBEs and CSVs use
  `staged_files` alongside their `<artifact>.json` sidecars; `-o/--output`
  uses `new_file`.
- CLI publication order for `cube-mo` and `cube-esp`: (1) check output
  collisions and, when `--view` is requested, require a nonempty `DISPLAY`;
  (2) analyze and exclusively publish any derived CUBE/CSV files and their
  analysis-snapshot sidecars; (3) render requested PNGs; (4) emit the CLI
  JSON; (5) launch the optional interactive viewer. Sidecars do not gain
  later CLI viewer-selection warnings or `rendered_png`. If PNG rendering
  fails, the CLI does not emit the final JSON; earlier analysis artifacts
  and already verified batch PNGs can remain. If the interactive viewer
  fails after preflight, the command can return an error while retaining
  the already published analysis, PNGs, and JSON. A configured `DISPLAY`
  is not proof that the viewer can connect.
- Passing checks verify CUBE format integrity, deterministic grid arithmetic,
  and tool invocation; they do **not** establish CP2K SCF convergence, virtual
  orbital convergence, basis-set completeness, work functions, or all-electron
  nuclear ESP accuracy.
