# Third-party sources and authorization

This document summarizes third-party material used or referenced by cp2kkit.
It is not a license for the whole project, grants no rights beyond upstream
authorization, and does not establish license compatibility.
Register provenance for future implementations, rather than merely adding software names.

## Optional Model Context Protocol Python SDK (`mcp`)

Software `0.5.4` adds the optional extra `cp2kkit[mcp]` declaring
`mcp>=2.3.0,<3` (the official Model Context Protocol Python SDK, MIT-licensed
upstream along with its transitive runtime dependencies, primarily MIT,
BSD-3-Clause, Apache-2.0, PSF-2.0, and MIT-0 as inspected in `mcp 2.3.0` and
`2.4.1`). No SDK or transitive dependency code is copied or bundled into
cp2kkit, and the core package has no runtime dependency on `mcp`. Users
installing or redistributing environments with `cp2kkit[mcp]` must follow the
applicable upstream terms of the installed packages. This notice does not
assign a whole-project license to cp2kkit or alter Multiwfn provenance or terms.

## Local CP2K all-electron reference audit (0.2.7)

`all_electron_catalog.py` records header-only family/element coverage and exact
local file hashes from the supplied CP2K tree, REVISION git:c92cc08. Its identity
is not inferred to be an official release or binary from the directory name.
No coefficients, nuclear potential parameters or upstream Fortran are bundled.
GAPW atomic grids/default tolerances, OT keyword definitions, restart naming,
optimizer radii and MOTION output controls were inspected;
see [the basis guide](docs/basis-selection.md#all-electron-automatic-setup-027)
and [feature provenance](third_party/multiwfn/PROVENANCE.md).
Existing CP2K references and upstream method/basis citations still apply; this
notice does not assign a whole-project license or certify compatibility.

## Shermo

- Tian Lu and Qinxue Chen, *Shermo: A general code for calculating molecular
  thermodynamic properties*, Comput. Theor. Chem. 1200, 113249 (2021),
  DOI: [10.1016/j.comptc.2021.113249](https://doi.org/10.1016/j.comptc.2021.113249).
- Reviewed the user-supplied Shermo source identifying itself as version 2.6.2.
  `loadfile.f90:loadshm`, `sub.f90:loadarguments`/`outshmfile`, `Shermo.f90`
  and `calc.f90:showthermo` were used as interface references only. No source,
  mass tables, equations or binary are copied or bundled. The result cites the
  paper. The supplied custom `LICENSE.txt` requires citation when used, limits
  sale of modified versions without prior permission, and disclaims warranty.
  The supplied `SYVA.F` carries separate LGPL terms; no redistribution or
  relicensing permission is inferred for any future internal implementation.
- Software `0.6.1` adds pure-Python `src/cp2kkit/thermo_builtin.py` using
  published RRHO, Grimme (2012, *Chem. Eur. J.* **18**, 9955–9964), and
  Truhlar (Ribeiro et al., 2011, *J. Phys. Chem. B* **115**, 14556–14562)
  statistical-mechanics formulas, with `-ilowfreq 1`/`-ilowfreq 2` scaling
  conventions cross-checked against Shermo `2.6.2`. No Shermo Fortran code,
  mass tables, or `SYVA.F` symmetry detection is copied or bundled (rotational
  symmetry numbers remain explicit caller inputs).
- Reviewed file SHA-256: `LICENSE.txt` `1e0fc30a5f381f5944bdf4b929add94c8e5983396ee4fabef60942c0149121ac`;
  `loadfile.f90` `af9a7d17f0414b576a4d3c7bcc77ca5a427f2b0013f9d1e8144c29e5f9aaa414`;
  `sub.f90` `79f51da0db4916e41600bc96b5f9238a3f483189c9109823fcfa90190f3228b1`;
  `Shermo.f90` `e28c7f25ed07d7cc4074638be0c783c952afa4c694b4b2340c6e2fab99ae7187`;
  `calc.f90` `6a6af0f72cf80ac7d250a8e76f7cc80b31d95432199a37b1c43fd72e7437d765`.
  These identify the reviewed files, not an installed executable.

## Multiwfn

### Upstream information

- Software: Multiwfn
- Author: Tian Lu
- Website: http://sobereva.com/multiwfn/
- Official custom terms: http://sobereva.com/multiwfn/download.html

### Use and provenance

Some modules were developed with reference to Multiwfn organization, numerical
workflows, parameter tables, defaults, or rewritten code. Record actual use honestly per module.

- [Terms](third_party/multiwfn/TERMS.md): inspected official excerpts, sources, dates.
- [Provenance](third_party/multiwfn/PROVENANCE.md): local modules, upstream version/
  file/subroutine/hash, use, differences, permission, and a future-entry template.

Registered modules include `src/cp2kkit/inputgen.py` (generation),
`src/cp2kkit/vibration.py` (0.4.3 bounded molecular finite-difference task,
Multiwfn task/section/threshold references and independently checked CP2K v2026.2
keyword/force paths; no upstream Fortran or numerical payload),
`src/cp2kkit/spin_settings.py` (explicit Ueff/L and initial-spin KIND organization),
`src/cp2kkit/method_profiles.py` (inspected parametrized-PBE/Libxc RPBE/q/reference branches),
`src/cp2kkit/functional_registry.py` (0.3.0 non-hybrid XC/component/nonlocal
assembly, including Libxc-backed meta-GGAs and BEEFVDW's internal PW92 requirement;
0.3.2 native PBE0/HSE06/B3LYP XC composition; 0.3.3 BHandHLYP/M06-2X
Libxc definitions and explicit-fraction PBEh assembly),
`src/cp2kkit/hybrid.py` (0.3.2 direct-HFX operator/fraction/radius/resource assembly,
including explicit VWN3; no numerical table payload),
`src/cp2kkit/ri_hfx.py` (0.3.5 bounded Gamma RI-HFX AUTO_BASIS/SORT_BASIS/HF-RI
organization, default HFX or explicitly radius-bounded TRUNCATED metric,
size/filter/batching controls and source-qualified thresholds; no generated
auxiliary coefficients; 0.3.6 adds ordinary ADMM + RI in the audited minimum,
then explicitly selectable ADMMS in the same bounded physical scope; unlike
Multiwfn, RI never automatically changes the ADMM variant),
`src/cp2kkit/admm.py` and `src/cp2kkit/auxiliary_basis.py` (0.3.4 bounded
PBE0/HSE06 projection, solver-dependent purification and checked AUX_FIT
family/q organization; reference-based Multiwfn/CP2K assembly, no coefficients),
`src/cp2kkit/xtb.py` (0.3.1 GFN-xTB chooser/model/backend assembly, CP2K model
reference counts and file-byte identities, no numerical parameter payload),
`src/cp2kkit/xtb_versions.py` (tagged 2024.2-2026.2 source hashes/capability checks,
not bundled upstream code or a claim of native runtime validation),
`src/cp2kkit/scf_settings.py`, `src/cp2kkit/restart_settings.py`, and
`src/cp2kkit/population.py` (0.6.1 SCF density-mixing/smearing/outer-SCF,
WFN/MOTION restart, and Mulliken/Lowdin/Hirshfeld/LibVori Voronoi print
controls referencing Multiwfn `2026.12.24` options and independently verified
against CP2K `v2026.2` source; no Fortran or numerical payload bundled),
and `src/cp2kkit/input_tui.py` / `src/cp2kkit/input_editor.py` (numbered interaction
and selected inspected upstream main-menu IDs, not a full Fortran UI port).
Menu 9 fixed atoms references the inspected index/range workflow and
MOTION/CONSTRAINT/FIXED_ATOMS templates; local constraints.py is a bounded Python
parser, not a port of upstream str2arr. Fractional-coordinate semantics and LIST
repetition were checked against the supplied local CP2K source. No Fortran or
new numerical payload is bundled; authorization/citation limits are unchanged.
The historical local 124/125 U/magnetism extensions (now 112/103) are not upstream main-menu IDs;
they require explicit parameters and do not reproduce upstream's automatic
multiplicity-from-local-moments change.
Software 0.2.9 adds local menu_registry.py category/direct routing and
density_workflow.py bundle orchestration, reusing the existing generator and
density-print references. No VASPKIT code, new upstream keyword template or
numerical payload is bundled. See the feature provenance for the common-grid
lock, explicit atom mapping and validation boundaries.
Not distributing original Fortran or requiring the Multiwfn binary does not
establish strict clean-room implementation or exemption from upstream conditions.

### Authorization status

Multiwfn uses custom terms, not MIT/BSD/GPL. See the recorded originals; recheck
for changes before distribution.

No separate author permission has been obtained for this integration. Unless
provenance records an actual grant, do not assume relicensing, paid distribution,
or combination with other licenses is settled. Citations/provenance do not replace
necessary permission; a future project license cannot override upstream terms.

For other authors' code inside upstream files, check/register/preserve separate
copyright and terms instead of assigning everything to Multiwfn's custom terms.

### Papers required by the official terms

1. Tian Lu, Feiwu Chen, **Multiwfn: A multifunctional wavefunction analyzer**,
   *Journal of Computational Chemistry*, **33**, 580–592 (2012).
   DOI: https://doi.org/10.1002/jcc.22885
2. Tian Lu, **A comprehensive electron wavefunction analysis toolbox for chemists, Multiwfn**,
   *Journal of Chemical Physics*, **161**, 082503 (2024).
   DOI: https://doi.org/10.1063/5.0216272

The generator and its input/JSON retain both citations. Related research must
cite them appropriately in the main text under the official terms; code citations
do not replace paper citations. Register additional method/upstream references per feature.

## CP2K input specification and data

Software 0.4.1 cube_output.py references Multiwfn 2026.10.1 outCP2Kinp's
potential/orbital CUBE templates and uses target-2026.2 definitions and post-SCF
writers to check native potential sign, orbital amplitude/spin meaning and virtual
output handling. Tagged-source URLs/hashes and differences are recorded in
[feature provenance](third_party/multiwfn/PROVENANCE.md). No upstream Fortran,
new numerical payload or additional permission is claimed. Privacy-filtered
[native-format excerpts](docs/cube-native-validation-results.md) are regression
evidence, not general runtime/scientific certification.

The generator checks keywords/nesting and basis/potential names using official
input references and database headers; sources are in [input generation](docs/input-generation.md).
src/cp2kkit/data_catalog.py derives header-only name/element/q/file metadata from
CP2K v2026.2 BASIS_MOLOPT, BASIS_MOLOPT_UCL, GTH_POTENTIALS,
BASIS_MOLOPT_UZH_2026.2 and POTENTIAL_UZH_2026.2; versioned URLs/hashes
also identify inspected XC/D3/input definitions. No Fortran/Libxc C implementations, basis
coefficients, potential parameters, dftd3.dat or nonlocal kernel tables are distributed. These metadata do
not establish whole-project license compatibility or native-runtime certification.
The UCL library header credits Sanliang Ling and Ben Slater; MOLOPT references
VandeVondele and Hutter, J. Chem. Phys. 127, 114105 (2007), DOI 10.1063/1.2770708. User-supplied --data-dir files are checked read-only and hashed;
their actual use/distribution must follow the applicable terms.

Registry-v1 numbers are the user's explicit contract, not a claim of complete
Multiwfn choice-number equivalence. New registry/resolver/data-reader/basis-editor
modules use local Python logic and CP2K data-format/header evidence; no additional
Fortran or numerical basis/potential payload is bundled. UZH-PBE pairs were parsed
read-only, not executed. PBE0 headers/NA placeholders and unknown source versions
are not promoted to validated methods. See [basis selection](docs/basis-selection.md)
and [provenance](third_party/multiwfn/PROVENANCE.md). No new authorization or
whole-project licensing compatibility claim is made.
