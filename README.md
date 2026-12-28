# cp2kkit

An independent CP2K toolkit for reading calculation outputs, post-processing
scientific data, and preparing inputs without running CP2K.
**v0.6.0 preliminary implementation**

cp2kkit is not an internal workflow-platform component. It produces observations,
exchange files, and proposed inputs through its Python API and CLI. Downstream
consumers own adapters, internal models, persistence, and execution policies.
See the [producer/consumer boundary](docs/architecture.md#producer-and-consumer-responsibilities)
and [public contracts](docs/contracts.md).

- Pure Python 3.10 or newer; the core uses only the standard library. The exchange
  schema is `0.1.0`, versioned independently of the software.
- Analysis leaves inputs, restarts, raw outputs, and CUBEs unchanged. Requested
  exports are protected by default. Ordinary single-input generation may replace
  a regular `.inp` target, but not a source, data file, or symlink.
- Reports preserve explicit units and provenance, including source SHA-256 and
  original text/line evidence where applicable. Unknown or missing is not zero.
- The optional, separately maintained `cp2kkit-viewer` companion provides Linux
  X11 inspection and supported headless PNG rendering. The core remains pure Python.

## Quick start

Run from the repository root without installing:

```bash
export PYTHONPATH="$PWD/src"
python -m cp2kkit --help
python -m cp2kkit discover tests/fixtures
python -m cp2kkit parse tests/fixtures/normal.out
```

Or install the checkout in editable mode in your Python environment. Use either
`python -m pip install -e .` or `uv pip install -e .`. To add an optional extra,
replace `.` with the corresponding quoted target:

| Editable target | Adds |
|---|---|
| `'.[ui]'` | Rich styling for the interactive menus |
| `'.[plot]'` | Matplotlib for convergence and other analysis plots |
| `'.[viewer]'` | The companion viewer dependency, if available from your package source |
| `'.[mcp]'` | Official MCP Python SDK (`mcp>=2.3.0,<3`) for the optional local stdio server (`cp2kkit-mcp`, read-only by default with opt-in `--allow-publish`) |

Files directly in `tests/fixtures` are **synthetic format examples, not calculation
results**. The separately documented native excerpts are partial format evidence,
not complete logs or CUBEs. See [fixture provenance](tests/fixtures/README.md).

## Current capabilities

### Output parsing, quality, plots, and trajectory matching

- `discover` scans one directory level in deterministic order and ignores
  wrapper logs that lack a CP2K record. `parse` reads an explicit output or
  selects an unambiguous project/output. Use `--project` to choose among readable
  projects (unreadable candidates are reported on stderr), or an explicit file
  to choose among multiple outputs for one project.
- `parse` exports segmented energy, SCF, optimization, and other supported
  observations to JSON, while `parse --format csv` emits only `energy` and
  `scf_iterations` record types (see the [CSV schema](docs/schema.md#csv); for
  optimization criteria in CSV, use the sidecar from `plot --kind convergence`).
  Last observed energy is not necessarily final optimized energy. `report`
  assesses completion, electronic convergence, and geometry convergence
  separately from the available text.
- `plot` draws energy, SCF iteration counts (not residuals), or printed
  optimization criteria. It needs Matplotlib and writes a PNG with CSV and JSON
  sidecars. Restarted segments are not joined into an inferred continuous run.
- `match-trajectory` verifies printed step and energy metadata against an
  XYZ/extXYZ trajectory. A verified step can be exported or viewed; matching
  does not prove atom identity, coordinate identity, or physical validity.

See the [optimization observation contract](docs/geo-opt-contract.md) and
[exchange schema](docs/schema.md).

### Structure reading and export

`export-structure` reads XYZ/extXYZ, a strict CP2K restart subset, Cartesian
Gaussian GJF/COM, CIF, and VASP5 POSCAR/CONTCAR. It writes extXYZ (default) or
plain XYZ with a `<full-output-filename>.json` sidecar containing source geometry,
cell, provenance, and warnings. XYZ frame selection defaults to the last frame;
`--frame 0` selects the first. Coordinates and cell lengths are in angstrom.

Plain XYZ does not establish PBC. A known cell with unknown PBC cannot be written
as extXYZ; exporting a known cell to plain XYZ requires `--allow-cell-loss`.
Restart structures supply geometry, not inherited calculation settings. See the
[structure pipeline](docs/architecture.md#structure-pipeline).

### CP2K input generation

`generate-input` shares validation across the CLI and numbered TUI. It prepares
bounded GPW/GAPW and xTB inputs, with optional provenance JSON (`--write-json`).
Supported tasks and combinations depend on the CP2K target, method, basis, data,
spin, periodicity, and solver. It is not a full Multiwfn port.

| Area | Supported subset |
|---|---|
| Non-hybrid DFT | 15 XC profiles across LDA, GGA, meta-GGA, and required nonlocal correlation |
| Hybrid DFT | Six direct-HFX profiles: PBE0, HSE06, B3LYP, BHandHLYP, M06-2X, and PBEh. ADMM and RI-HFX are opt-in for PBE0/HSE06; combined ADMM + RI-HFX and explicit ADMMS have narrower isolated PBE0 scope. RI-HFX remains experimental. |
| GFN-xTB | GFN0, GFN1, and GFN2, with model-specific target-version limits; GFN2 requires a tblite build assertion |
| Basis selection | Classic MOLOPT and UCL pseudopotential bases, paired UZH-PBE, and GAPW all-electron choices; actual library checks are distinct from catalog-only templates |
| State and constraints | Charge and multiplicity, explicit DFT+U, collinear magnetic initial states (not fixed moments), and explicit 1-based fixed-atom selections in supported tasks |
| Density-difference preparation (CDD) | Whole/A/B single-point inputs and an atom-mapping CSV, with optional bundle JSON; explicit fragment states and all-new output paths are required |
| Vibrations | Bounded isolated molecular and periodic surface partial-Hessian inputs for target CP2K 2026.2; the surface path requires explicit fixed atoms and at least one active atom, not full periodic phonons |
| CUBE requests | Electron/spin density and opt-in native potential/frontier orbitals; potential and orbital requests are limited to target-2026.2 GPW at Gamma |

Use explicit `--periodic` for plain XYZ. Use `--data-dir` or explicit data files
where supported to verify selected library entries and record hashes. Build
assertions such as `--libxc-available` are not binary detection, and changing
`--cp2k-version` does not change the installed executable. CDD inputs share
geometry and grid settings; actual CUBE alignment and reference states still
need independent checks before subtraction.

See the [generation guide](docs/input-generation.md), [basis selection](docs/basis-selection.md),
[menu numbering](docs/menu-numbering-draft.md), and
[vibrational input contract](docs/vibration-contract.md).

### CUBE post-processing

| Command | Purpose |
|---|---|
| `cube-check` | Stream a supported single-scalar CUBE and report grid, hashes, units, and integrals; unknown scalars have raw numerical integrals only |
| `cube-diff` | Subtract one or more fragment densities from a reference on matching grids, without resampling or registration |
| `cube-planar` | Export native grid-index plane averages and cumulative density integrals to CSV with JSON provenance, including skew grids |
| `cube-mo` | Analyze signed orbital amplitudes, including normalization, lobe weights, localization, and isovalue recommendations; optionally write orbital density or planar CSV |
| `cube-esp` | Convert a declared or recognized potential convention to physical ESP; optionally export a converted CUBE or planar CSV, or analyze ESP on a matching electron-density isosurface |

CP2K's native `V_HARTREE_CUBE` has the opposite sign to physical ESP; generation
only requests the native field. `cube-diff` and `cube-planar` remain density-only.
Matching grids do not establish matching reference states, and difference integrals
are not fragment net charge transfer or charge partitioning. See the
[CUBE guide](docs/cube.md) and [MO/ESP contract](docs/cube-mo-esp-contract.md).

### Vibrational observations and Shermo thermochemistry

`vibration` reads supported CP2K 2026.2 molecular and periodic partial-Hessian
normal-mode tables. It preserves signed frequencies in cm^-1 and reports
incomplete evidence without inventing values. Use explicit 1-based `--segment`
and `--block` selections when output is ambiguous.

`thermochemistry` explicitly invokes a trusted, external Shermo 2.6.2 executable
for ideal-gas (`imode=0`) or surface vibrational-only (`imode=1`) thermochemistry.
Supply the matching reference XYZ frame, masses, and multiplicity. The surface
model also requires explicit active atoms and independent full-system single-point
energy; it does not add gas-phase translation or rotation. `shermo-read` imports
existing supported Shermo stdout for either mode without running it. No Shermo
binary or internal thermochemistry algorithm is bundled. See the
[vibrational results](docs/vibration-results-contract.md) and
[Shermo thermochemistry](docs/shermo-thermochemistry.md) contracts.

### Optional companion viewer

`view` opens supported structures, CUBEs, or scenes. Explicit `--view` is available
for `cube-check`, `cube-diff`, single-input `cube-mo`, `cube-esp`, `vibration`
(with reference geometry), `export-structure`, `generate-input`, and
`match-trajectory`. Interactive viewing needs X11 (`DISPLAY`).

Use `--render-png` with `view`, single-input `cube-mo`, or `cube-esp` for supported
headless rendering, or `cube-mo --render-dir` for a batch. Install the companion
in the same environment or on `PATH`, or set `CP2KKIT_VIEWER` / `--viewer`.
The `.[viewer]` dependency floor does not guarantee headless support. Mapped
CUBEs require spatial and atom alignment in the viewer; a PNG does not reproduce
quantitative ESP surface statistics. See the
[viewer bridge contract](docs/cube-mo-esp-contract.md#5-companion-viewer-bridge-and-headless-png-contract).

### Optional local MCP server (AGENT-1/AGENT-2)

With `cp2kkit[mcp]` installed on Linux, `cp2kkit-mcp --workspace /canonical/path/to/runs`
starts a strictly read-only local stdio server (`tool-contract 1.1.0`) exposing
seven tools over shared domain logic: `cp2kkit_discover`, `cp2kkit_parse_output`,
`cp2kkit_assess_quality`, `cp2kkit_inspect_structure`, `cp2kkit_parse_vibration`,
`cp2kkit_check_cube`, and zero-write `cp2kkit_preview_input`. Pass
`--allow-publish` to also advertise exclusive new-file publication via
`cp2kkit_publish_input` (never overwriting existing targets), and optionally pin
read-only CP2K libraries with `--cp2k-data-dir`. The server pins roots via
`dir_fd`/`O_NOFOLLOW`, rejects symlinks/non-regular/multi-hard-link files and
parent traversal, enforces fixed byte/line/segment/voxel/frame/timeout budgets
in an isolated worker, and redacts raw log lines and absolute host paths. It
never overwrites or deletes files and never executes CP2K/Shermo/viewer
commands. Missing `mcp` exits `6`. See the [Agent MCP contract](docs/agent-mcp-contract.md).

## Interactive TUI and CLI reference

Run `cp2kkit` to choose a structure or open the main menu, or pass a source
path, for example `cp2kkit crystal.cif`. Menus require **TTYs for both stdin and
stdout**; use explicit subcommands for pipes and automation. Rich is optional;
`--plain` or `NO_COLOR` disables styling, not the TTY requirement.

| Main menu | Workflow |
|---:|---|
| 1 | Load/change structure |
| 2 | Structure details |
| 3 | Export structure |
| 4 | Generate CP2K input |
| 5 | Output analysis: quality, parse/export, plots, trajectory matching |
| 6 | CUBE analysis: check, subtract, planar, MO, ESP |
| 7 | Vibrational analysis; `s` opens the Shermo workflow |

Entries 5-7 do not require a loaded structure. Application-main `0` or `q` exits;
ordinary submenus use `0`/`back` to return. Ctrl+C cancels back to main or exits
at main; EOF exits. Analysis summaries offer `d` for details. Where offered,
`v` launches the viewer; the MO and ESP menus also offer `p` for PNG export.

- In the generator, browse categories 100-600 or enter a full ID directly. Both
  routes apply the same applicability rules; hidden values are retained.
- Generator-main **`0` validates and writes directly**. **`w` reviews and writes
  only after explicit `y`/`yes` confirmation**. Category and CDD editor `0`/`back`
  return without writing; generator-main `-10`/`back`/`cancel` returns.
- Use `r` to review or `p` to preview the input and replay command without writing.
  At parameter prompts, Enter keeps the value and `back` abandons the edit;
  `0` is a value except in the basis chooser, where it returns.
- Use `cp2kkit generate-input --tui` to open the generator directly. Supplied
  arguments seed editable settings. Complete batch calls are noninteractive.
  See the [menu guide](docs/menu-numbering-draft.md) for IDs and migration rules.

### CLI examples

These examples use illustrative paths. See `cp2kkit COMMAND --help` for options
and [exit codes](#exit-codes) for automation. Output parents should already exist.

```bash
cp2kkit discover /path/to/run
cp2kkit parse /path/to/run --project water -o parsed.json
cp2kkit report water.out --strict -o quality.json
cp2kkit plot opt.out --kind convergence -o convergence.png
cp2kkit match-trajectory opt.out positions.xyz --strict

cp2kkit export-structure water.restart -o water.extxyz
cp2kkit generate-input water.xyz -o water-opt.inp --periodic NONE \
  --run-type GEO_OPT --dispersion d3bj --write-json

cp2kkit cube-check AB.cube
cp2kkit cube-diff AB.cube A.cube B.cube -o delta.cube
cp2kkit cube-planar delta.cube --axis z -o delta-planar.csv
cp2kkit cube-mo homo.cube -o homo.json --render-png homo.png
cp2kkit cube-esp water-v_hartree-1_0.cube --density-cube water-density.cube -o esp.json

cp2kkit vibration water-freq.out --segment 1 --block 1 --format csv -o modes.csv
# Invoke Shermo explicitly; supply the matching single-point energy output
# (same reference geometry and electronic state), masses, and reference. Without
# --energy-output, the molecular path requires a unique usable native vibration
# footer, which cp2kkit-generated vibration inputs disable with THERMOCHEMISTRY F.
cp2kkit thermochemistry water-freq.out --shermo /path/to/Shermo \
  --energy-output water-sp.out --geometry water.xyz --frame 0 \
  --masses-amu 15.994915 1.007825 1.007825 \
  --multiplicity 1 --confirm-reference -o water-thermo.json
cp2kkit shermo-read shermo.log -o thermo.json
cp2kkit view water.extxyz
```

Without `-o`, `discover`, `parse`, `report`, and `cube-check` write machine-readable
results to stdout. Diagnostics go to stderr.

### Exit codes

| Code | Meaning |
|---:|---|
| 0 | Command completed; not a guarantee of calculation quality |
| 2 | Argument, path, filesystem, or other usage error |
| 3 | Ambiguous project, output, or data-source selection |
| 4 | Unsupported, damaged, or unparseable data |
| 5 | Target exists; overwrite refused |
| 6 | Missing optional dependency, including the viewer executable |
| 7 | A requested `--strict` text or trajectory verification check did not pass |

## Compatibility and validation boundaries

- Synthetic regression tests and limited native-format observations are not
  general CP2K runtime certification. Input generation, keyword/data checks,
  native execution, clean exit, convergence, and scientific fitness are separate.
  cp2kkit does not run or submit CP2K. Shermo runs only on explicit request.
- Total-energy records labeled `[a.u.]` or `[hartree]` are stored in hartree without
  numerical conversion, with original evidence retained. Failed jobs can still
  contain parseable energies. `PROGRAM ENDED AT` is a text marker, not proof of
  convergence or a clean process exit.
- `passed` means the supported text-evidence rules passed, not that the scientific
  model or result is suitable. Positive quality rules cover ENERGY, ENERGY_FORCE,
  GEO_OPT, and CELL_OPT, not MD/BAND/NEB. Missing completion or convergence
  evidence cannot pass. Unknown settings are not filled from CP2K defaults.
- Sources and data files are protected. Ordinary single-input generation may
  replace a regular `.inp`, but not a symlink. Generator JSON sidecars and all
  CDD targets must be new. Analysis exports refuse existing targets; standalone
  `view` separately exposes explicit `--overwrite` for regular PNG targets.
- Unknown PBC stays unknown, not `NONE`. Neither structure reading nor output
  parsing fills in missing physical settings. CUBE checks do not certify SCF or
  virtual-orbital convergence, work functions, or all-electron nuclear ESP.
- Local installation and packaging checks do not imply PyPI publication or a
  project-wide license. See [third-party notices](THIRD_PARTY_NOTICES.md) and
  [Multiwfn's recorded terms](third_party/multiwfn/TERMS.md) for source references,
  citations, and authorization limits.

## Documentation and history

| Topic | Reference |
|---|---|
| Design and exchange | [Architecture](docs/architecture.md), [public contracts](docs/contracts.md), [schema](docs/schema.md), [Agent MCP contract](docs/agent-mcp-contract.md) |
| Input preparation | [Input generation](docs/input-generation.md), [basis selection](docs/basis-selection.md), [menu numbering](docs/menu-numbering-draft.md), [vibration input contract](docs/vibration-contract.md) |
| Output and structures | [Optimization observations and trajectory matching](docs/geo-opt-contract.md) |
| CUBE fields and viewer | [CUBE guide](docs/cube.md), [MO/ESP and viewer contract](docs/cube-mo-esp-contract.md) |
| Frequencies and thermochemistry | [Vibrational observations](docs/vibration-results-contract.md), [Shermo thermochemistry](docs/shermo-thermochemistry.md) |
| Development status and prior work | [Roadmap](docs/roadmap.md), [history and closeouts](docs/history/README.md), [changelog](CHANGELOG.md) |
| Provenance | [Third-party notices](THIRD_PARTY_NOTICES.md), [fixture provenance](tests/fixtures/README.md) |

## Tests and packaging checks

From the repository root:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
PYTHONPATH=src python -m compileall -q src tests
python scripts/check_packaging.py --metadata-only
python scripts/check_packaging.py --run-sdist-tests
```

Tests do not run quantum chemistry or require pytest; plotting checks need
Matplotlib. `--metadata-only` audits project metadata and the manifest without
building. With `setuptools>=77` already installed, `--run-sdist-tests` builds and
inspects the sdist and its wheel offline, tests the extracted sdist, and smoke-tests
the installed core wheel in a clean virtual environment without extras.
