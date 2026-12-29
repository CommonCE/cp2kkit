# Anonymized CP2K 2026.2 real-format fixtures

These files are anonymized, trimmed real outputs produced by **CP2K version 2026.2**
(`git:c92cc08`) on small isolated water (`H2O`), triplet dioxygen (`O2`), and
periodic diamond silicon (`Si2`) GPW/PBE/DZVP-MOLOPT-SR-GTH test inputs generated
by `cp2kkit`. They establish observed **text-format evidence** for CP2K `2026.2`
only; they do not certify scientific validity, physical convergence, or untested
CP2K versions/builds.

## Provenance and anonymization record

All distributed `.out` and `.restart` files were anonymized and boilerplate-trimmed
before inclusion (the distributed files are edited copies and do **not** retain the
original pre-anonymization SHA-256 hashes; `water_pop_rks.voronoi` contains only
neutral cell/atom/charge/moment numeric columns):

- Replaced hostnames, usernames, PIDs, CPU model strings, build/execution
  timestamps, and local filesystem paths with neutral placeholders
  (`example-host`, `example-user`, `1000`, `Example CPU`, `2026-01-01 00:00:00`,
  `/example/cp2k/data`, `/example/run`).
- Trimmed verbose non-essential boilerplate (`CP2K| compiler options`,
  `CP2K| cp2kflags`, `MEMORY|`, `REFERENCES`, `DBCSR STATISTICS` body, `TIMING`,
  intermediate repeated SCF/optimization/replica steps, and a prepended aborted
  input-parse header in the raw `water_vib_ir.out` capture) while preserving
  verbatim CP2K `2026.2` banners, `GLOBAL|` settings, SCF summaries, `OPT|`
  convergence blocks (including `CELL_OPT` pressure criteria), `ENERGY|` lines,
  `Mulliken` / `Hirshfeld` / `LOWDIN` population tables, `VIB|IR int (KM/Mole)`
  normal-mode rows, `[ABORT]` diagnostics, and restart sections (`&CELL` with
  `MULTIPLE_UNIT_CELL 1 1 1`, quoted `&KIND`, `&TOPOLOGY`).

| File | Run type | Original full-file bytes | Original pre-anonymization SHA-256 | Primary checks exercised |
|---|---|---:|---|---|
| `water_sp_passed.out` | `ENERGY` | 31,693 | `ab0fd2312b4621e68affc1ac5a7a5e515f35e555d503b6d624c8069e54a52051` | Clean single-point convergence, `GLOBAL|` settings, strict quality `passed` |
| `water_opt_passed.out` | `GEO_OPT` | 58,497 | `227f8f3cb1bd1b6a176bf4e46946a98ca3d77a362b516f0aca36698b5e60f9e1` | Converged `OPT|` criteria, `GEOMETRY OPTIMIZATION COMPLETED`, post-opt energy reevaluation, strict quality `passed` |
| `water_opt_maxstep.out` | `GEO_OPT` | 39,374 | `29431f4c31f15e719cf926f4ba7d3d67de3bdf42478f441dd27c835f6812f54a` | `MAXIMUM NUMBER OF OPTIMIZATION STEPS REACHED`, unconverged `OPT|` criteria (`NO`), strict quality `not_passed` / `failed` |
| `water_scf_abort.out` | `ENERGY` | 15,016 | `3b8b87a5880cf127516b78155b100776bbb5d05d6a2318e3ce88364174ce656f` | `outer SCF loop FAILED to converge` and `[ABORT]` block without `PROGRAM ENDED AT`, strict quality `not_passed` / `failed` |
| `water_opt.restart` | `GEO_OPT` restart | 4,216 | `d2e886f5eaa4ad5b2c8104a0e7bb8a0414b52f2556e142e770c4106d61de4497` | Strict restart reader with `MULTIPLE_UNIT_CELL 1 1 1` in `&CELL` and `&TOPOLOGY`, quoted `&KIND`, and `PERIODIC NONE` |
| `si2_cell_opt_passed.out` | `CELL_OPT` | 114,892 | `a175cedf5972673ccc32ee20b2d1256f803645ccfb36b7f18c21c5d2636299fc` | Converged `CELL_OPT` with `OPT|` Cartesian + pressure criteria (`YES`), `GEOMETRY OPTIMIZATION COMPLETED`, post-opt reevaluation, strict quality `passed` |
| `si2_cell_opt_maxstep.out` | `CELL_OPT` | 33,954 | `a14780fa878e692ea25f6fd313c1b9ac490fb07127e309080405ba8fb7ee2c37` | `CELL_OPT` reaching `MAXIMUM NUMBER OF OPTIMIZATION STEPS REACHED` with unconverged `OPT|` pressure/gradient criteria (`NO`), strict quality `not_passed` / `failed` |
| `water_pop_rks.out` | `ENERGY` | 31,679 | `79fa0aa136a44e5163356d17cdcb2e48ca03d92234836cd5b7bf85ecb40f47d9` | Real RKS `Mulliken Population Analysis`, `Hirshfeld Charges`, and `LOWDIN POPULATION ANALYSIS` tables |
| `water_pop_rks.voronoi` | `ENERGY` (LibVori) | 2,042 | `413aa286bd18a648c30b9acd9df749a7d31d0fba7e2948b992c9ecdea7c1ec39` | Real LibVori `.voronoi` frame table (`Atom`, `Z`, `Radius`, `Voronoi_Volume`, `Z(eff)`, `Charge`, `Dipole`, `Quadrupole`) |
| `o2_pop_uks.out` | `ENERGY` (UKS) | 32,163 | `e056057e4cd1ac05b5159842b4472ff316f4bffe861018163c8c5319b3ff8c3b` | Real UKS spin-polarized `Mulliken`, `Hirshfeld` (`Spin moment` before `Net charge`), and `LOWDIN` tables |
| `water_vib_ir.out` | `VIBRATIONAL_ANALYSIS` | 42,665 | `a0b649d29f637e2a679b487b66f43678479f9da0363dac9b2976d50eabd8e550` | Real `VIB|Frequency (cm^-1)` paired with `VIB|IR int (KM/Mole)` normal-mode intensities |

Tests derive truncated-output and two-segment restart-chain cases in temporary
directories directly from these anonymized CP2K `2026.2` files without storing
duplicate copies in Git.
