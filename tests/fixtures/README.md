# Fixture provenance

Files directly in this directory are hand-written, synthetic format fixtures.
Two provenance-tracked subdirectories contain separately documented **real CP2K
format evidence**:

- [cube-native-041 excerpts](cube-native-041/README.md): selected verbatim lines
  from real CP2K stdout and CUBE headers with original source hashes and 1-based
  line locators (not complete logs or full scalar CUBE grids).
- [cp2k-2026.2-real](cp2k-2026.2-real/README.md): anonymized, boilerplate-trimmed
  real **CP2K version 2026.2** (`git:c92cc08`) outputs and a `.restart` file
  covering single-point `ENERGY`, converged `GEO_OPT`, max-step `GEO_OPT`
  failure, SCF non-convergence `[ABORT]`, and `&CELL`/`&TOPOLOGY`
  `MULTIPLE_UNIT_CELL 1 1 1` restart parsing (with truncated and two-segment
  restart-chain cases derived in temporary test directories).

Do not classify either subdirectory as synthetic, confuse header-only excerpts or
anonymized/trimmed files with unaltered full calculation archives, or reuse any
fixture energy as a scientific result.

The CUBE cases in `tests/test_cube.py` are hand-written synthetic fields created
only in temporary test directories. Their expectations are derived from
constant-field determinant quadrature and manual pointwise subtraction, not CP2K
calculations.

## Anonymized real-fixture intake matrix

When adding or extending distributable, anonymized real CP2K output or restart
fixtures under a dedicated provenance-tracked subdirectory (never overwriting
the hand-written synthetic files at the root of `tests/fixtures/`):

- **Required provenance:** record the CP2K version string, run type, original
  pre-anonymization byte SHA-256, anonymization/trimming steps (never relabel
  edited bytes as the original hash), and exact validation scope in that
  subdirectory's `README.md`.
- **Privacy and hygiene:** remove hostnames, absolute filesystem paths, user
  names, scheduler/job IDs, CPU/machine identifiers, execution timestamps,
  credentials, and local installation diagnostics before committing. Keep raw
  large outputs outside Git.
- **Evidence matrix status:**

| Category | Evidence needed | Status (CP2K 2026.2) | Primary checks exercised |
|---|---|---|---|
| Single-point (`ENERGY` / `ENERGY_FORCE`) | Clean converged run with `PROGRAM STARTED AT` / `PROGRAM ENDED AT`, settings block, SCF summary, and `Total FORCE_EVAL` | Covered (`cp2k-2026.2-real/water_sp_passed.out`) | Parser settings normalization, strict quality `passed` |
| SCF failure and truncation | Unconverged SCF (`SCF run NOT converged` / `[ABORT]`) and mid-run truncated output lacking `PROGRAM ENDED AT` | Covered (`cp2k-2026.2-real/water_scf_abort.out` + truncated test slice) | Conservative `not_passed` / `failed` / `incomplete_or_unknown` verdicts |
| Geometry optimization (`GEO_OPT` / `CELL_OPT`) | Converged optimization with `OPT\|` criteria and max-step failure (`MAXIMUM NUMBER OF OPTIMIZATION STEPS`) | Covered (`GEO_OPT`: `water_opt_passed.out`, `water_opt_maxstep.out`; `CELL_OPT`: `si2_cell_opt_passed.out`, `si2_cell_opt_maxstep.out`) | Last-step Cartesian + pressure criteria checks, contradiction handling, trajectory matching |
| Restart chain | Concatenated or step-reset multi-segment output and corresponding `.restart` structure | Covered (`cp2k-2026.2-real/water_opt.restart` + concatenated two-segment test case) | Segment isolation, non-inferred restart continuity, strict restart reader (`MULTIPLE_UNIT_CELL 1 1 1`) |
| Atomic populations (`MULLIKEN` / `LOWDIN` / `HIRSHFELD` / `VORONOI`) | Real RKS and UKS `.out` charge/spin tables plus LibVori `.voronoi` frame table | Covered (`water_pop_rks.out`, `water_pop_rks.voronoi`, `o2_pop_uks.out`) | RKS/UKS column ordering (including Hirshfeld UKS `Spin moment` before `Net charge`), total checks, Voronoi frame parsing |
| Vibrational IR intensities | `VIBRATIONAL_ANALYSIS` with `VIB\|IR int (KM/Mole)` normal-mode row | Covered (`water_vib_ir.out`) | Normal-mode IR intensity extraction paired with frequency rows and broadening/plotting |
| Electronic structure (`&DOS`, `&PDOS`, `&BAND_STRUCTURE`) | Real `.dos`, `.pdos` (per kind), and `.bs` k-point band outputs | Covered (`si2_eb-1.dos`, `si2_eb.bs`, `h2o_sccs-k1-1.pdos`, `h2o_sccs-k2-1.pdos`) | Built-in DOS/PDOS parsing and broadening, `.bs` VBM/CBM/direct/indirect gap extraction, k-point DOS |
| Surface work function and dipole correction | Real `V_HARTREE_CUBE` and `.out` with `SURFACE_DIPOLE_CORRECTION T`, Fermi energy, and slab dipole | Covered (`slab_wf_dip-v_hartree.cube`, `slab_wf_dip.out`) | Streaming planar average, dual-plateau Bengtsson step detection, vacuum level and work-function calculation |
| Solvation (`&SCCS`) and grand-canonical SCF (`&GCE`) | Real `ANDREUSSI` solvation and `SAA_ANDREUSSI` + `PLANAR_COUNTER_CHARGE` + `&SCF/&GCE` outputs | Covered (`h2o_sccs.out`, `slab_gce.out`) | End-to-end CP2K `2026.2` input validity and strict `parse_output`/`quality_report` `passed` verification |

Real format fixtures establish observed text-format coverage for the recorded
CP2K build and run type only; they do not certify scientific validity or
untested CP2K versions.
