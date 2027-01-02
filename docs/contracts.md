# Public consumer contracts

These contracts serve independent callers through the existing Python API, CLI
and exchange files. External consumers (including chemops) own adapters, storage,
internal identifiers and execution policies. No consumer repository, database,
scheduler or credentials are required to use or test cp2kkit.

## Contract entry points

| Surface | Authoritative description | Executable baseline |
|---|---|---|
| Exchange conventions and field meanings | [Schema](schema.md) | Feature tests; not a complete JSON Schema validator |
| Output selection, GEO_OPT/CELL_OPT observations and trajectory matching (quality fixes in 0.5.3) | [Observation contract](geo-opt-contract.md) | [Synthetic observation example](../examples/geo-opt-contract/README.md) and [core regressions](../tests/test_core.py) |
| Molecular and periodic partial-Hessian vibrational input generation, software 0.4.3–0.4.7 | [Generation contract](vibration-contract.md) | [Synthetic generation example](../examples/vibration-contract/README.md) |
| Vibrational result observations (frequencies and observed IR intensities), software 0.4.4–0.6.1 | [Result contract](vibration-results-contract.md) | [Synthetic frequency example](../examples/vibration-results/README.md) and [IR spectrum tests](../tests/test_ir_spectrum.py) |
| Built-in RRHO/quasi-harmonic thermochemistry (default since 0.6.1) and external Shermo (`imode=0`/`imode=1`) | [Result and invocation contract](shermo-thermochemistry.md) | [Built-in thermo tests](../tests/test_thermo_builtin.py) and [Shermo tests](../tests/test_thermochemistry.py) |
| Atomic population input controls and `.out`/`.voronoi` charge-table parsing (software 0.6.1) | [Input generation](input-generation.md#atomic-population-print-controls-061) and [Schema](schema.md#atomic-population-observations-software-061) | [Population tests](../tests/test_populations.py) |
| Electronic-structure (`&DOS`/`&PDOS`/`&BAND_STRUCTURE`) inputs and `.pdos`/`.dos`/`.bs` analysis (software 0.6.2) | [Input generation](input-generation.md#electronic-structure-surface-and-electrochemistry-controls-062) and [Schema](schema.md#electronic-structure-and-work-function-observations-software-062) | [Electronic-structure tests](../tests/test_electronic_structure.py) |
| Surface centering (`213`), dipole correction (`920`), built-in work function (`612`), SCCS (`901`–`903`), and GC-SCF (`921`) (software 0.6.2) | [Input generation](input-generation.md#electronic-structure-surface-and-electrochemistry-controls-062) and [Schema](schema.md#electronic-structure-and-work-function-observations-software-062) | [Surface and electrochemistry tests](../tests/test_surface_electrochem.py) |
| Optional companion viewer CLI bridge and CUBE unit forwarding | [CUBE analysis](cube.md#supported-formats-and-unit-policy) and [Vibrational results](vibration-results-contract.md#export-and-errors) | [Viewer bridge tests](../tests/test_viewer_integration.py) |
| MO and ESP CUBE post-processing and headless viewer bridge (software 0.5.1) | [MO and ESP contract](cube-mo-esp-contract.md) | [MO tests](../tests/test_cube_mo.py) and [ESP tests](../tests/test_cube_esp.py) |
| Optional local stdio MCP adapter (AGENT-1/AGENT-2+, software 0.6.2, tool contract 1.3.0) | [Agent MCP contract](agent-mcp-contract.md) | [Workspace](../tests/test_agent_workspace.py), [AGENT-1](../tests/test_agent.py), [AGENT-2](../tests/test_agent2.py), [MCP 1.2.0](../tests/test_thermo_builtin.py), [MCP 1.3.0 electronic/surface](../tests/test_surface_electrochem.py), and [MCP protocol](../tests/test_mcp_server.py) tests |
| Other generated-input behavior | [Input generation](input-generation.md) and its feature sections | Existing feature tests; no blanket claim of complete consumer-contract coverage |

Use a documented contract plus its referenced feature rules, not an example alone.
A selected-field expectation is neither a full export nor an accepted request.
An input-generation manifest describes a proposed calculation, not observations
from an executed calculation. Do not interchange it with parser output merely
because both use schema_version 0.1.0.

## Shared caller rules

- Toolkit identity, exchange version, target software/version and observed runtime
  software/version are different. A toolkit version alone does not identify an
  immutable worktree; pin an explicit revision or artifact when reproducibility
  requires it. Contract documentation does not create a new runtime version key.
- Output readers tolerate additional fields and absent newer optional fields.
  Missing and null are not zero or false. Booleans are not numeric flags; retain
  units, field meanings and independent validation/status axes.
- Tolerance of unknown output keys is not permission to pass arbitrary options
  to Python constructors, configuration loaders or CLI parsers. Use supported
  request fields; feature contracts describe actual validation limitations.
- Preserve original source identities and distinguish source geometry from
  generated geometry. Producer paths are provenance, not portable access grants
  or downstream artifact IDs. Relocating/rebasing files can require regeneration
  and new fingerprints; never relabel an old hash as identifying edited bytes.
- Exact warning text, JSON key order and CLI progress prose are not machine
  interfaces. Use documented exceptions/exit codes and read the documented JSON
  artifact when one is requested. No structured diagnostic-code API is implied.
- Generation success, keyword checks, native execution, electronic/geometry
  convergence and scientific validity remain separate. Neither an end marker
  nor a generated manifest establishes a process exit or a valid scientific result.
- Filesystem effects and overwrite exceptions are feature-specific: analysis
  exports are exclusive, while ordinary input generation may replace a regular
  .inp under its protection rules. On failures, the exclusive single-file writer
  only attempts to remove a partial target if its inode still matches the file
  it created. This check and unlink are not atomic. There is no universal atomic
  multi-file or automatic-execution guarantee. See each operation's contract.

## Contract maintenance policy

For a user-visible feature/fix, assess request, response and side-effect changes
before declaring completion. Update the smallest relevant existing contract,
schema section and tests; create a focused new contract/example only when it
provides a useful consumer boundary. Internal-only refactors may require no
contract edit, but should retain behavioral regression coverage.

A useful feature contract states public entry points, supported scope, parameters
and units/defaults, output types/absence/provenance, errors, file effects, replay
and compatibility, and what success does not prove. Prefer links to one maintained
scientific policy over duplicate validation tables. Do not invent a capabilities
endpoint, request schema, output field or workflow feature merely to fill a template.

Evaluate software and exchange versions independently. Optional additive output
fields need not bump the exchange schema; removed/renamed/reinterpreted fields
need an explicit compatibility/migration decision. Defaults and rejection-scope
changes also need behavioral migration notes even if no JSON shape changes.
Do not change the manually controlled software major version without permission.

Use public, tiny synthetic examples with selected-field/type expectations and
actual API/CLI/config/error/file-protection tests where applicable. Tests must be
independent of downstream/private data and never launch scientific calculations.
Consumer adapters need their own compatibility tests; producer tests do not
certify that any particular external consumer has integrated the feature.

The reusable [contract prompt](../.agents/prompts/maintain-contract.md) and
[development rules](../.agents/DEVELOPMENT.md) define the implementation workflow.
Machine-specific diagnostics remain in ignored local notes or outside Git;
scientific runtime checks require separate authorization.
