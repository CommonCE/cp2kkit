# Fixture provenance

Files directly in this directory are hand-written, synthetic format fixtures.
The separately documented [cube-native-041 excerpts](cube-native-041/README.md)
are selected real evidence with original source hashes and line locators, not
complete logs/CUBEs or scientific validation. Do not classify that subdirectory
as synthetic, or confuse its header-only excerpts with complete native datasets.
They are not calculation results and do not certify compatibility with any CP2K release.
The illustrative version string is metadata only, not a verified software version.
No energies here may be used as scientific results.
The CUBE cases in tests/test_cube.py are also hand-written synthetic fields,
created only in temporary test directories. Their expectations are derived from
constant-field determinant quadrature and manual pointwise subtraction, not
CP2K calculations. No real CP2K cube regression was available at that original implementation stage.
The 0.4.1 excerpt regressions add real native formatting/evidence coverage, but
remain distinct from full retained CUBE audits and general version certification.

## Incremental anonymized real-fixture intake matrix

When adding small, distributable, anonymized real CP2K output or restart
fixtures under a dedicated provenance-tracked subdirectory (never overwriting
the hand-written synthetic files at the root of `tests/fixtures/`):

- **Required provenance:** record the CP2K version string, run type, original
  byte SHA-256, anonymization/trimming steps (never relabel edited bytes as the
  original hash), and exact validation scope in that subdirectory's `README.md`.
- **Privacy and hygiene:** remove hostnames, absolute filesystem paths, user
  names, scheduler/job IDs, credentials, and machine-specific installation
  diagnostics before committing. Keep raw large outputs outside Git.
- **Target evidence matrix:**

| Category | Evidence needed | Primary checks exercised |
|---|---|---|
| Single-point (`ENERGY` / `ENERGY_FORCE`) | Clean converged run with `PROGRAM STARTED AT` / `PROGRAM ENDED AT`, settings block, SCF summary, and `Total FORCE_EVAL` | Parser settings normalization, strict quality pass |
| SCF failure and truncation | Unconverged SCF (`SCF run NOT converged`) and mid-run truncated output lacking `PROGRAM ENDED AT` | Conservative `not_passed` / `failed` / `incomplete_or_unknown` verdicts |
| Geometry optimization (`GEO_OPT` / `CELL_OPT`) | Converged optimization with `OPT\|` criteria and max-step failure (`MAXIMUM NUMBER OF OPTIMIZATION STEPS`) | Last-step criteria checks, contradiction handling, trajectory matching |
| Restart chain | Concatenated or step-reset multi-segment output and corresponding `.restart` structure | Segment isolation, non-inferred restart continuity, strict restart reader |

Real format fixtures establish observed text-format coverage for the recorded
CP2K build and run type only; they do not certify scientific validity or
untested CP2K versions.
