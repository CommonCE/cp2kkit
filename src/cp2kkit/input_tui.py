"""Numbered, line-oriented input editor inspired by Multiwfn outCP2Kinp.

Reference: Multiwfn 2026.10.1 cp2kmate.f90 menu loop; no Fortran UI code
is distributed or used at runtime. See third_party/multiwfn/PROVENANCE.md.
Required references: Lu & Chen, J. Comput. Chem. 33, 580 (2012),
doi:10.1002/jcc.22885; Lu, J. Chem. Phys. 161, 082503 (2024),
doi:10.1063/5.0216272. This UI delegates chemistry/serialization to inputgen.
"""
import math
import shlex
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from .errors import KitError
from .basis_registry import DEFAULT_BASIS, basis_option, numbered_basis, parse_basis
from .inputgen import (CP2K_VERSIONS, FUNCTIONALS, PERIODICITIES, POISSON_SOLVERS, RUN_TYPES,
                       TRAJECTORY_FORMATS, InputSettings, generate_input)
from .structure import read_structure
from .presentation import Presenter
from .method_profiles import parse_basis_overrides, format_basis_overrides
from .functional_registry import FUNCTIONAL_PROFILES, HYBRID_POTENTIAL_FAMILIES, parse_functional
from .constraints import parse_fixed_atoms
from .hybrid import HFX_FIELDS
from .cube_output import EXTRA_CUBE_FIELDS
from .scf_settings import MIXING_FIELDS, MIXING_METHODS, SMEARING_EXTRA_FIELDS, SMEARING_METHODS
from .restart_settings import SCF_GUESS_CHOICES, WFN_RESTART_ONLY_FIELDS
from .population import (
    HIRSHFELD_REFERENCE_CHARGES,
    HIRSHFELD_SHAPE_FUNCTIONS,
    POPULATION_FIELDS,
    VORONOI_RADII_CHOICES,
)
from .electronic_structure import (
    BAND_UNITS,
    DOS_BROADEN_TYPES,
    DOS_CURVE_UNITS,
    DOS_CURVE_ZEROS,
    ELECTRONIC_STRUCTURE_FIELDS,
    format_band_kpoint_sets,
    parse_band_kpoint_sets,
)
from .surface_settings import (
    CENTER_MODES,
    DIPOLE_DIRECTIONS,
    SURFACE_FIELDS,
    WORK_FUNCTION_AXES,
)
from .electrochem_settings import (
    ELECTROCHEM_FIELDS,
    PCC_PARALLEL_PLANES,
    SCCS_DERIVATIVE_METHODS,
    SCCS_METHODS,
)
from .admm import ADMM_FIELDS, ADMM_FUNCTIONALS, ADMM_VARIANTS
from .ri_hfx import RI_FIELDS, RI_FUNCTIONALS, RI_BASIS_SIZES, RI_METRICS
from .auxiliary_basis import auxiliary_option, numbered_auxiliary_basis, parse_auxiliary_basis
from .spin_settings import (parse_dft_plus_u, parse_magnetism,
                            format_dft_plus_u, format_magnetism)


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    kind: str = "text"
    choices: tuple = ()
    optional: bool = False
    minimum: float | None = None
    positive: bool = False


# Shared field schema for CLI seeds, source-header controls and generation edits.
# input_editor selects the numbered subset and records its upstream/local IDs.
GROUPS = (
    ("Files, project and version", (
        Field("path", "Structure path (XYZ/extXYZ/restart/GJF/CIF/POSCAR; no quotes needed for spaces)"),
        Field("frame", "XYZ frame index (default -1; other formats require -1)", "int"),
        Field("output", "Input file path (existing regular .inp may be replaced)"),
        Field("project", "Project name (auto: structure filename without suffix)", optional=True),
        Field("cp2k_version", "Target CP2K version (not runtime certification)", choices=CP2K_VERSIONS))),
    ("Task and optimization", (
        Field("run_type", "Run type", choices=RUN_TYPES),
        Field("vibration_displacement_bohr", "Vibrational DX [bohr] (auto: 0.01; finite positive)", "float", optional=True, positive=True),
        Field("optimizer", "Optimizer (optimization tasks only)", choices=("BFGS", "LBFGS", "CG")),
        Field("fixed_atoms", "Fixed atoms: 1-based indices/ranges (1,3-5); off/0 clears; fractional XYZ", "fixed_atoms"),
        Field("trust_radius", "TRUST_RADIUS [angstrom] (BFGS/LBFGS only)", "float", positive=True),
        Field("trajectory_format", "Optimization trajectory format (XYZ loses cell; PDB limited precision)", choices=TRAJECTORY_FORMATS),
        Field("motion_restart_write", "Write MOTION restart checkpoints (optimization tasks)", "bool"),
        Field("motion_restart_backup_copies", "MOTION restart BACKUP_COPIES (>=0; default 0)", "int", minimum=0),
        Field("max_iter", "Maximum optimization steps", "int", minimum=1),
        Field("pressure", "CELL_OPT external pressure [bar]", "float"))),
    ("Method, basis and dispersion", (
        Field('method', 'DFT / GFN-xTB (30 GFN1; 31 GFN0; 32 GFN2)', choices=('DFT', 'GFN1-xTB', 'GFN0-xTB', 'GFN2-xTB')),
        Field('tblite_available', 'Assert target CP2K has tblite linked (not detected)', 'bool'),
        Field('xtb_accuracy', 'CP2K 2026.2 tblite ACCURACY (dimensionless; role depends on solver)', 'float', positive=True),
        Field("functional", "Functional (GPW/GTH or GAPW/ALL)", choices=FUNCTIONALS),
        Field('pbeh_fraction', 'PBEh HF fraction (0 < fraction <= 1; not percent; auto clears)', 'float', optional=True, positive=True),
        Field('hf_eps_schwarz', 'Direct HFX EPS_SCHWARZ (0 < threshold < 1)', 'float', positive=True),
        Field('hf_memory', 'HFX MAX_MEMORY [MiB per MPI process, not total job memory]', 'int', minimum=1),
        Field('hf_cutoff_radius', 'Periodic global-hybrid radius [angstrom] (auto: min(6, face spacing/2.01))', 'float', optional=True, positive=True),
        Field('ri_hfx', 'Enable Gamma RI-HFX (checked ORB; with ADMM: isolated PBE0 RKS OT ENERGY / HFX metric only)', 'bool'),
        Field('ri_basis_size', 'AUTO_BASIS RI_HFX size (not AUX_FIT)', choices=RI_BASIS_SIZES),
        Field('ri_eps_filter', 'RI EPS_FILTER (0 < threshold < 1; convergence required)', 'float', positive=True),
        Field('ri_memory_cut', 'RI MEMORY_CUT (batching factor, not a memory cap)', 'int', minimum=1),
        Field('ri_metric', 'RI metric (HFX inherits exchange; TRUNCATED requires an independent radius)', choices=RI_METRICS),
        Field('ri_cutoff_radius', 'Independent RI metric cutoff radius [angstrom] (TRUNCATED only)', 'float', optional=True, positive=True),
        Field('admm', 'Enable ADMM approximation (PBE0/HSE06 only; checked AUX_FIT data required)', 'bool'),
        Field('admm_variant', 'ADMM variant (explicit; ADMMS never selected by RI)', choices=ADMM_VARIANTS),
        Field('admm_purification', 'ADMM purification (auto: ordinary OT MO_DIAG / diagonalization NONE; ADMMS NONE)', choices=('MO_DIAG', 'NONE'), optional=True),
        Field('aux_basis', 'AUX_FIT basis (independent immutable number or stable ID; f edits explicit files)', 'aux_basis'),
        Field('aux_basis_files', 'Explicit AUX_FIT files (JSON list)', 'paths'),
        Field("basis", "Orbital basis (immutable registry number or stable ID/name; 0 returns)", 'basis'),
        Field("dispersion", "Dispersion", choices=("none", "d3", "d3bj")),
        Field("data_dir", "CP2K data directory (verify entries and hashes)", optional=True),
        Field('basis_files', 'Explicit basis files (JSON list)', 'paths'),
        Field('potential_files', 'Explicit potential files (JSON list)', 'paths'),
        Field('custom_basis_file', 'Custom ORB file', optional=True),
        Field('custom_basis_name', 'Custom real ORB alias', optional=True),
        Field('custom_potential_file', 'Custom potential file', optional=True),
        Field('custom_potential_name', 'Custom real potential alias', optional=True),
        Field('write_json', 'Also write provenance JSON (default off; existing JSON is protected)', 'bool'),
        Field('gapw_profile', 'AE profile (auto/native retained for compatibility; both default to explicit IRAC)', choices=('auto', 'native')),
        Field('basis_overrides', 'Element basis overrides: Element=basis; separate entries with semicolons; off clears. No implicit SR/non-SR fallback.', 'basis_map'),
        Field('allow_pbe_potential', 'Explicitly approve GTH-PBE potentials when matched-functional entries are absent; this is an approximation', 'bool'),
        Field('libxc_available', 'Assert target CP2K was built with Libxc (required for Libxc profiles; not detected by this tool)', 'bool'))),
    ("Charge and spin", (
        Field("charge", "Total charge [e] (not inherited from restart)", "int"),
        Field("multiplicity", "Spin multiplicity (auto: even electrons 1, odd 2; >1 enables UKS)", "int", optional=True, minimum=1))),
    ("Periodicity and cell", (
        Field("periodic", "Periodicity (auto: source PBC; explicitly select if XYZ PBC is unknown)",
              choices=PERIODICITIES, optional=True),
        Field("poisson_solver", "Poisson solver (auto: PERIODIC for XYZ, WAVELET for NONE, ANALYTIC for 1D/2D; MT for isolated vibration)",
              choices=POISSON_SOLVERS, optional=True),
        Field("cell", "Orthorhombic cell override A B C [angstrom] (auto: preserve source cell)",
              "float3", optional=True, positive=True),
        Field("vacuum", "Automatic isolated box padding on each side [angstrom]", "float", positive=True),
        Field("center_coordinates", "Coordinate centering policy (off, cp2k, slab-x/y/z)", choices=CENTER_MODES),
        Field("center_point", "CP2K CENTER_POINT X Y Z [angstrom] (auto: cell/2; cp2k mode only)", "float3", optional=True))),
    ("SCF, k-points and occupations", (
        Field("scf", "SCF (OT for gapped systems; check diag/smearing for metals)", choices=("ot", "diag")),
        Field("ot_algorithm", "OT ALGORITHM (auto: all AE IRAC, PP STRICT; always explicit)", choices=("IRAC", "STRICT"), optional=True),
        Field("eps_scf", "EPS_SCF (auto: task default)", "float", optional=True, positive=True),
        Field("eps_default", "QS EPS_DEFAULT (auto: task default 1e-10/1e-12/1e-14)", "float", optional=True, positive=True),
        Field("max_scf", "Maximum inner/diagonalization SCF steps (auto: OT 25 / diag 128)", "int", optional=True, minimum=1),
        Field("kpoints", "MONKHORST-PACK NX NY NZ (non-Gamma requires XYZ + diag)", "int3", minimum=1),
        Field("mixing_method", "Density-mixing method (diag only; auto: BROYDEN_MIXING)", choices=MIXING_METHODS, optional=True),
        Field("mixing_alpha", "Density-mixing ALPHA in (0, 1] (auto: 0.4)", "float", optional=True, positive=True),
        Field("mixing_beta", "Density-mixing BETA [bohr^-1] (auto: CP2K default)", "float", optional=True, positive=True),
        Field("mixing_nbuffer", "Density-mixing NBUFFER/NBROYDEN (auto: 8 for Broyden)", "int", optional=True, minimum=1),
        Field("mixing_qk", "NEW_PULAY_MIXING QK [bohr^-1] (CP2K 2026.2)", "float", optional=True, positive=True),
        Field("mixing_qkappa", "NEW_PULAY_MIXING QKAPPA [bohr^-1] (CP2K 2026.2)", "float", optional=True, positive=True),
        Field("mixing_qm", "NEW_PULAY_MIXING QM [bohr^-1] (CP2K 2026.2)", "float", optional=True, positive=True),
        Field("smearing", "Fermi-Dirac temperature [K] (auto: off; requires diag)",
              "float", optional=True, positive=True),
        Field("smearing_method", "Smearing method (auto: FERMI_DIRAC if temperature set)", choices=SMEARING_METHODS, optional=True),
        Field("smearing_sigma", "Smearing SIGMA [eV] (GAUSSIAN/METHFESSEL_PAXTON/MARZARI_VANDERBILT)", "float", optional=True, positive=True),
        Field("added_mos", "ADDED_MOS (auto: max(30, NINT(atom_count/2)) with smearing, otherwise 0)", "int", optional=True, minimum=0),
        Field("outer_scf", "Enable OUTER_SCF for OT (default on)", "bool"),
        Field("max_outer_scf", "Maximum outer SCF steps (enabled by default for OT)", "int", minimum=1),
        Field("wfn_restart_write", "Write wavefunction restart files (SCF/PRINT/RESTART)", "bool"),
        Field("wfn_restart_backup_copies", "Wavefunction restart BACKUP_COPIES (>=0; default 0)", "int", minimum=0),
        Field("scf_guess", "SCF_GUESS (auto: CP2K default; RESTART reads wavefunction)", choices=SCF_GUESS_CHOICES, optional=True),
        Field("wfn_restart_file", "WFN_RESTART_FILE_NAME (requires scf_guess=RESTART; never opened)", optional=True))),
    ("Integration grid", (
        Field("cutoff", "CUTOFF [Ry]", "float", positive=True),
        Field("rel_cutoff", "REL_CUTOFF [Ry]", "float", positive=True))),
    ("Hubbard U and magnetism", (
        Field('dft_plus_u', 'DFT+U: Element:L:Ueff_eV; separate entries with semicolons; off disables (e.g. Fe:2:4.0)', 'hubbard'),
        Field('magnetism', 'Magnetism: uks or Element=moment; @atom=moment (1-based); e.g. Fe=4; @2=-4; auto restores multiplicity-based spin. Moments are initial alpha-beta electron numbers.', 'magnetic'))),
    ("Density-difference workflow", (
        Field("density_difference", "Generate whole/A/B density inputs", "bool"),
        Field("fragment_a_indices", "Fragment A whole-system atom indices/ranges; B is the complement", "fixed_atoms"),
        Field("fragment_a_charge", "Fragment A charge [e] (explicit confirmation required)", "int", optional=True),
        Field("fragment_a_multiplicity", "Fragment A multiplicity", "int", optional=True, minimum=1),
        Field("fragment_b_charge", "Fragment B charge [e] (explicit confirmation required)", "int", optional=True),
        Field("fragment_b_multiplicity", "Fragment B multiplicity", "int", optional=True, minimum=1))),
    ("Density, potential and orbital cubes", (
        Field("electron_density", "Electron density (GPW pseudopotential valence density)", "bool"),
        Field("spin_density", "Spin density (alpha-minus-beta; requires UKS)", "bool"),
        Field("hartree_potential", "Native Hartree potential CUBE (opposite sign to physical ESP)", "bool"),
        Field("mo_cubes", "Frontier-orbital amplitude CUBEs (2026.2 GPW Gamma; no smearing)", "bool"),
        Field("mo_nhomo", "Occupied orbitals per spin from HOMO (>=0; default 1)", "int", minimum=0),
        Field("mo_nlumo", "Virtual orbitals per spin from LUMO (>=0; default 1)", "int", minimum=0),
        Field("cube_stride", "Shared CUBE STRIDE NX NY NZ (auto: 1 1 1; enable an output first)",
              "int3", optional=True, minimum=1))),
    ("Atomic population analysis", (
        Field("mulliken", "Mulliken population analysis (FORCE_EVAL/DFT/PRINT/MULLIKEN)", "bool"),
        Field("lowdin", "Lowdin population analysis (FORCE_EVAL/DFT/PRINT/LOWDIN)", "bool"),
        Field("hirshfeld", "Hirshfeld charges (FORCE_EVAL/DFT/PRINT/HIRSHFELD)", "bool"),
        Field("hirshfeld_self_consistent", "Hirshfeld SELF_CONSISTENT (CP2K full-shape scaling, not original Hirshfeld-I)", "bool"),
        Field("hirshfeld_shape_function", "Hirshfeld SHAPE_FUNCTION (auto: GAUSSIAN)", choices=HIRSHFELD_SHAPE_FUNCTIONS, optional=True),
        Field("hirshfeld_reference_charge", "Hirshfeld REFERENCE_CHARGE (auto: ATOMIC)", choices=HIRSHFELD_REFERENCE_CHARGES, optional=True),
        Field("voronoi", "LibVori Voronoi integration (writes *.voronoi; requires libvori_available)", "bool"),
        Field("voronoi_radii", "Voronoi RADII convention (auto: VDW)", choices=VORONOI_RADII_CHOICES, optional=True),
        Field("libvori_available", "Confirm target CP2K build has LibVori (never probed)", "bool"))),
    ("Electronic structure (DOS/PDOS and band paths)", (
        Field("dos", "Enable FORCE_EVAL/DFT/PRINT/DOS (CP2K 2026.2)", "bool"),
        Field("dos_delta_e", "DOS DELTA_E grid spacing [hartree] (auto: 0.001)", "float", optional=True, positive=True),
        Field("dos_nlumo", "DOS NLUMO unoccupied orbitals (-1=all, >=0; auto: 0)", "int", optional=True, minimum=-1),
        Field("dos_ndigits", "DOS NDIGITS output precision (1..16; auto: 6)", "int", optional=True, minimum=1),
        Field("dos_curve", "Enable broadened &CURVE output under &DOS", "bool"),
        Field("dos_curve_unit", "DOS &CURVE ENERGY_UNIT (auto: EV)", choices=DOS_CURVE_UNITS, optional=True),
        Field("dos_curve_zero", "DOS &CURVE ENERGY_ZERO (auto: AUTO)", choices=DOS_CURVE_ZEROS, optional=True),
        Field("dos_broaden_type", "DOS &CURVE broadening lineshape (auto: GAUSSIAN)", choices=DOS_BROADEN_TYPES, optional=True),
        Field("dos_broaden_width_ev", "DOS &CURVE broadening FWHM [eV] (auto: 0.1)", "float", optional=True, positive=True),
        Field("dos_voigt_mixing", "DOS &CURVE Lorentzian fraction in [0, 1] (PSEUDO_VOIGT only)", "float", optional=True, minimum=0.0),
        Field("pdos", "Enable kind-resolved &PDOS under &DOS", "bool"),
        Field("pdos_components", "Print individual angular-momentum components (px/py/pz, d-2..d+2)", "bool"),
        Field("ldos_atoms", "Local DOS atom indices/ranges (1,3-5; off clears)", "fixed_atoms"),
        Field("band_structure", "Enable &BAND_STRUCTURE k-point paths (CP2K 2026.2, diag, periodic)", "bool"),
        Field("band_kpoint_sets", "Band k-point path(s): LABEL:kx,ky,kz;... (| separates sets; off clears)", "band_path"),
        Field("band_npoints", "Band NPOINTS per segment (>=1; default 20)", "int", minimum=1),
        Field("band_units", "Band special-point coordinate units", choices=BAND_UNITS),
        Field("band_added_mos", "Band ADDED_MOS unoccupied bands (>=0; default 0)", "int", minimum=0),
        Field("band_file_name", "Band output FILE_NAME (auto: <project>.bs)", optional=True))),
    ("Surface, solvation and electrochemistry", (
        Field("work_function", "Work-function slab prep (enables V_HARTREE_CUBE + periodic slab checks)", "bool"),
        Field("work_function_axis", "Work-function slab normal axis (x/y/z)", choices=WORK_FUNCTION_AXES),
        Field("surface_dipole_correction", "Enable Bengtsson SURFACE_DIPOLE_CORRECTION (asymmetric slab)", "bool"),
        Field("surf_dip_dir", "Surface dipole normal direction (X/Y/Z)", choices=DIPOLE_DIRECTIONS),
        Field("surf_dip_pos", "Surface dipole plane position [angstrom] (auto: -1.0 min-density)", "float", optional=True),
        Field("surf_dip_switch", "Experimental SURF_DIP_SWITCH convergence fallback", "bool"),
        Field("sccs", "Enable SCCS implicit solvation (&DFT/&SCCS)", "bool"),
        Field("sccs_method", "SCCS dielectric smoothing method (ANDREUSSI / SAA_ANDREUSSI)", choices=SCCS_METHODS),
        Field("sccs_dielectric", "SCCS RELATIVE_PERMITTIVITY (>=1.0; default 78.36 water)", "float", minimum=1.0),
        Field("sccs_rho_min", "SCCS RHO_MIN smoothing lower density (auto: 0.0001)", "float", optional=True, positive=True),
        Field("sccs_rho_max", "SCCS RHO_MAX smoothing upper density (auto: 0.0035)", "float", optional=True, positive=True),
        Field("sccs_r_solv", "SAA_ANDREUSSI solvent radius R_SOLV [bohr] (auto: 2.6)", "float", optional=True, positive=True),
        Field("sccs_f0", "SAA_ANDREUSSI filled-fraction threshold F0 in (0, 1) (auto: 0.65)", "float", optional=True, positive=True),
        Field("sccs_gamma", "SCCS surface tension GAMMA [mN/m] (auto: omitted/0)", "float", optional=True),
        Field("sccs_alpha", "SCCS repulsion ALPHA [mN/m] (auto: omitted/0)", "float", optional=True),
        Field("sccs_beta", "SCCS dispersion BETA [GPa] (auto: omitted/0)", "float", optional=True),
        Field("sccs_derivative_method", "SCCS real-space derivative method (auto: FFT)", choices=SCCS_DERIVATIVE_METHODS, optional=True),
        Field("sccs_eps_sccs", "SCCS polarization convergence EPS_SCCS (auto: 1e-6)", "float", optional=True, positive=True),
        Field("sccs_eps_scf", "SCCS activation SCF threshold EPS_SCF (auto: 0.5)", "float", optional=True, positive=True),
        Field("sccs_max_iter", "SCCS MAX_ITER (auto: 100)", "int", optional=True, minimum=1),
        Field("sccs_mixing", "SCCS polarization MIXING in (0, 1]", "float", optional=True, positive=True),
        Field("gce", "Enable GC-SCF (&SCF/&GCE + &PLANAR_COUNTER_CHARGE; requires diag + FERMI_DIRAC + XYZ)", "bool"),
        Field("gce_target_workfunction_ev", "GC-SCF TARGET_WORKFUNCTION [eV] (required positive)", "float", optional=True, positive=True),
        Field("gce_mixing_coef", "GC-SCF MIXING_COEF in (0, 1] (default 0.3)", "float", positive=True),
        Field("pcc_parallel_plane", "PLANAR_COUNTER_CHARGE PARALLEL_PLANE (XY/YZ/XZ)", choices=PCC_PARALLEL_PLANES),
        Field("pcc_dist_edge_angstrom", "PLANAR_COUNTER_CHARGE DIST_EDGE [angstrom] (default 1.0)", "float", positive=True),
        Field("pcc_gau_c_angstrom", "PLANAR_COUNTER_CHARGE GAU_C width [angstrom] (default 0.1)", "float", positive=True))),
)


def visible_fields(fields, values):
    periodic = values['periodic']
    if periodic is None and values.get('path') and any(f.name in {'vacuum', 'fixed_atoms'} for f in fields):
        try:
            structure = read_structure(values['path'], values['frame'])
            if structure.pbc is not None:
                periodic = ''.join(a for a, flag in zip('XYZ', structure.pbc) if flag) or 'NONE'
        except (KitError, OSError):
            pass  # Invalid drafts remain editable; review reports the exact error.
    requested = [values.get('basis', DEFAULT_BASIS), *(b for _, b in values.get('basis_overrides', ()))]
    try:
        has_ae = any(basis_option(b).kind_type == 'all-electron' for b in requested)
    except KitError:
        has_ae = True  # Invalid drafts stay editable; authoritative review gives the error.
    xtb = values.get('method', 'DFT') != 'DFT'
    dft_only = {*HFX_FIELDS, *ADMM_FIELDS, *RI_FIELDS, 'basis', 'basis_overrides', 'basis_files', 'potential_files', 'custom_basis_file',
                'custom_basis_name', 'custom_potential_file', 'custom_potential_name', 'gapw_profile',
                'dispersion', 'libxc_available', 'allow_pbe_potential', 'dft_plus_u', 'magnetism',
                'poisson_solver', 'eps_default', 'outer_scf',
                *MIXING_FIELDS, *SMEARING_EXTRA_FIELDS, *WFN_RESTART_ONLY_FIELDS,
                'cutoff', 'rel_cutoff', 'electron_density', 'spin_density', 'cube_stride', 'density_difference',
                *EXTRA_CUBE_FIELDS, *POPULATION_FIELDS,
                *ELECTRONIC_STRUCTURE_FIELDS, *SURFACE_FIELDS, *ELECTROCHEM_FIELDS,
                'kpoints', 'smearing', 'added_mos'}
    non_scf = values.get('method') == 'GFN0-xTB'
    return tuple(f for f in fields
                 if not (xtb and f.name in dft_only)
                 and not (f.name in RI_FIELDS and values.get('functional') not in RI_FUNCTIONALS)
                 and not (f.name in RI_FIELDS[1:] and not values.get('ri_hfx'))
                 and not (f.name == 'ri_cutoff_radius' and values.get('ri_metric') != 'TRUNCATED'
                          and values.get('ri_cutoff_radius') is None)
                 and not (f.name == 'hf_memory' and values.get('ri_hfx'))
                 and not (f.name in ADMM_FIELDS and values.get('functional') not in ADMM_FUNCTIONALS)
                 and not (f.name in {'aux_basis', 'aux_basis_files'} and not values.get('admm'))
                 and not (f.name == 'admm_purification' and not values.get('admm') and values.get('admm_purification') is None)
                 and not (f.name == 'admm_variant' and not values.get('admm') and values.get('admm_variant') == 'BASIS_PROJECTION')
                 and not (f.name == 'pbeh_fraction' and values.get('functional') != 'PBEH')
                 and not (f.name in HFX_FIELDS and not getattr(FUNCTIONAL_PROFILES.get(values.get('functional')), 'hybrid', False))
                 and not (non_scf and f.name in {'scf', 'eps_scf', 'max_scf', 'max_outer_scf', 'ot_algorithm'})
                 and not (f.name == 'xtb_accuracy' and values.get('cp2k_version') != '2026.2')
                 and not (f.name in {'tblite_available', 'xtb_accuracy'} and values.get('method') != 'GFN2-xTB')
                 and not (f.name == 'gapw_profile' and not has_ae)
                 and not (f.name == 'vibration_displacement_bohr' and values['run_type'] != 'VIBRATIONAL_ANALYSIS')
                 and not (f.name == 'pressure' and values['run_type'] != 'CELL_OPT')
                 and not (f.name in {'optimizer', 'max_iter', 'trust_radius', 'trajectory_format',
                                     'motion_restart_write', 'motion_restart_backup_copies'}
                          and values['run_type'] not in {'GEO_OPT', 'CELL_OPT'})
                 and not (f.name == 'motion_restart_backup_copies' and not values.get('motion_restart_write', True))
                 and not (f.name == 'wfn_restart_backup_copies' and not values.get('wfn_restart_write', True))
                 and not (f.name == 'fixed_atoms' and not (values['run_type'] in {'GEO_OPT', 'CELL_OPT'}
                                                           or (values['run_type'] == 'VIBRATIONAL_ANALYSIS' and periodic == 'XYZ')))
                 and not (f.name == 'density_difference' and (values['run_type'] != 'ENERGY' or has_ae))
                 and not (f.name == 'trust_radius' and values['optimizer'] not in {'BFGS', 'LBFGS'})
                 and not (f.name == 'vacuum' and periodic != 'NONE')
                 and not (f.name in {'smearing', *SMEARING_EXTRA_FIELDS, 'added_mos', *MIXING_FIELDS} and values['scf'] == 'ot')
                 and not (f.name in {'outer_scf', 'max_outer_scf', 'ot_algorithm'} and values['scf'] != 'ot')
                 and not (f.name == 'max_outer_scf' and not values.get('outer_scf', True))
                 and not (f.name == 'allow_pbe_potential' and values.get('functional') in {'PBE', 'BLYP', *HYBRID_POTENTIAL_FAMILIES})
                 and not (f.name == 'libxc_available' and not
                          getattr(FUNCTIONAL_PROFILES.get(values.get('functional')), 'libxc', False)))


def field_display(field, values):
    value = values[field.name]
    if field.name == 'functional' and values.get('method', 'DFT') != 'DFT':
        return values['method'] + ' (DFT functional retained but inactive)'
    if field.name == 'multiplicity' and value is None:
        try:
            from .inputgen import automatic_multiplicity
            structure = read_structure(values['path'], values['frame'])
            settings = InputSettings(**{name: values[name] for name in InputSettings.__dataclass_fields__})
            return f'{automatic_multiplicity(structure, settings)} (auto: electron parity)'
        except (KitError, OSError, TypeError, KeyError):
            return 'auto (even electrons: 1; odd: 2)'
    if field.name == 'dispersion':
        profile = FUNCTIONAL_PROFILES.get(values.get('functional'))
        if profile and profile.nonlocal_type:
            return f'{value} (additional pair correction; required {profile.nonlocal_type} retained)'
    if field.name == 'electron_density':
        enabled = value or values.get('spin_density') or values.get('density_difference')
        channels = ['1 Electron density'] if enabled else []
        if values.get('hartree_potential'):
            channels.append('native Hartree potential')
        if values.get('mo_cubes'):
            channels.append('frontier orbitals')
        label = '; '.join(channels) or '0 None'
        return label + (' (density required by CDD 602)' if values.get('density_difference') else '')
    if field.kind == 'basis':
        try:
            option = basis_option(value, require_selectable=False)
        except KitError:
            return f'{value} [invalid; explicit correction/migration required]'
        status = '' if option.selectable else ' [UNAVAILABLE]'
        return f'{option.number}: {option.name} [{option.id}]'+status
    if field.kind == 'basis_map':
        return format_basis_overrides(value)
    if field.kind == 'hubbard':
        return format_dft_plus_u(value)
    if field.kind == 'magnetic':
        return format_magnetism(value)
    if value is None and field.name == 'project' and values.get('path'):
        return Path(values['path']).stem + ' (auto)'
    if value is None and field.name == 'periodic' and values.get('path'):
        try:
            structure = read_structure(values['path'], values['frame'])
            pbc = structure.pbc
            return ('Unknown' if pbc is None else ''.join(a for a, flag in zip('XYZ', pbc) if flag) or 'NONE') + ' (source/auto)'
        except (KitError, OSError):
            return 'Unknown (source unavailable)'
    if value is None and field.name == 'max_scf':
        return ('25' if values['scf'] == 'ot' else '128') + ' (auto)'
    if value is None and field.name == 'added_mos':
        if values['smearing'] is None and values.get('smearing_sigma') is None and values.get('smearing_method') is None:
            return '0 (auto)'
        try:
            n = len(read_structure(values['path'], values['frame']).symbols)
            return f'{max(30, (n+1)//2)} (auto)'
        except (KitError, OSError):
            pass
    if field.name == 'smearing':
        method = values.get('smearing_method')
        sigma = values.get('smearing_sigma')
        if sigma is not None or (method is not None and method != 'FERMI_DIRAC'):
            return f"{method or 'unspecified'} (SIGMA={sigma} eV)"
        if value is not None:
            return str(value)
        return 'auto / not set'
    if field.name == 'mixing_alpha':
        parts = [f"ALPHA={values.get('mixing_alpha') if values.get('mixing_alpha') is not None else '0.4 (auto)'}"]
        if values.get('mixing_beta') is not None:
            parts.append(f"BETA={values['mixing_beta']}")
        if values.get('mixing_nbuffer') is not None:
            parts.append(f"NBUFFER={values['mixing_nbuffer']}")
        for label, key in (('QK', 'mixing_qk'), ('QKAPPA', 'mixing_qkappa'), ('QM', 'mixing_qm')):
            if values.get(key) is not None:
                parts.append(f"{label}={values[key]}")
        return '; '.join(parts)
    if field.name == 'scf_guess':
        guess = value or 'auto'
        wfn = values.get('wfn_restart_file')
        return f'{guess}; file={wfn}' if wfn else guess
    if field.name == 'mulliken':
        enabled = []
        if values.get('mulliken'):
            enabled.append('Mulliken')
        if values.get('lowdin'):
            enabled.append('Lowdin')
        if values.get('hirshfeld'):
            detail = 'Hirshfeld'
            if values.get('hirshfeld_self_consistent'):
                detail += ' (SELF_CONSISTENT)'
            if values.get('hirshfeld_shape_function'):
                detail += f" [{values['hirshfeld_shape_function']}]"
            enabled.append(detail)
        if values.get('voronoi'):
            v_detail = 'Voronoi'
            if values.get('voronoi_radii'):
                v_detail += f" [{values['voronoi_radii']}]"
            enabled.append(v_detail)
        return ', '.join(enabled) if enabled else 'off'
    if field.name == 'center_coordinates':
        if value == 'cp2k' and values.get('center_point') is not None:
            return f"cp2k (point={display(values['center_point'])} angstrom)"
        return str(value)
    if field.name == 'work_function':
        return f"on (axis={values.get('work_function_axis', 'z')})" if value else 'off'
    if field.name == 'dos':
        if not (value or values.get('dos_curve')):
            return 'off'
        parts = ['DOS']
        if values.get('dos_curve'):
            parts.append(f"CURVE({values.get('dos_broaden_type') or 'GAUSSIAN'}, {values.get('dos_broaden_width_ev') or 0.1:g} eV)")
        if values.get('dos_nlumo') is not None:
            parts.append(f"NLUMO={values['dos_nlumo']}")
        return '; '.join(parts)
    if field.name == 'pdos':
        parts = []
        if value:
            parts.append('PDOS' + (' (COMPONENTS)' if values.get('pdos_components') else ''))
        if values.get('ldos_atoms', 'off') != 'off':
            parts.append(f"LDOS({values['ldos_atoms']})")
        return '; '.join(parts) if parts else 'off'
    if field.name == 'band_structure':
        if not value:
            return 'off'
        return f"on (sets={len(values.get('band_kpoint_sets', ()))}, npoints={values.get('band_npoints', 20)}, added_mos={values.get('band_added_mos', 0)})"
    if field.name == 'sccs':
        return f"on ({values.get('sccs_method', 'ANDREUSSI')}, eps={values.get('sccs_dielectric', 78.36):g})" if value else 'off'
    if field.name == 'sccs_dielectric':
        if not values.get('sccs'):
            return 'inactive (enable 901 SCCS)'
        parts = [f"eps={value:g}"]
        if values.get('sccs_rho_min') is not None or values.get('sccs_rho_max') is not None:
            parts.append(f"rho=[{values.get('sccs_rho_min') or 0.0001:g}, {values.get('sccs_rho_max') or 0.0035:g}]")
        if values.get('sccs_method') == 'SAA_ANDREUSSI':
            parts.append(f"R_SOLV={values.get('sccs_r_solv') or 2.6:g} bohr, F0={values.get('sccs_f0') or 0.65:g}")
        return '; '.join(parts)
    if field.name == 'sccs_gamma':
        if not values.get('sccs'):
            return 'inactive (enable 901 SCCS)'
        parts = []
        for lbl, key in (('GAMMA', 'sccs_gamma'), ('ALPHA', 'sccs_alpha'), ('BETA', 'sccs_beta')):
            if values.get(key) is not None:
                parts.append(f"{lbl}={values[key]:g}")
        return '; '.join(parts) if parts else 'auto (0)'
    if field.name == 'surface_dipole_correction':
        if not value:
            return 'off'
        pos = values.get('surf_dip_pos')
        return f"on (dir={values.get('surf_dip_dir', 'Z')}, pos={'auto(-1)' if pos is None else f'{pos:g} A'})"
    if field.name == 'gce':
        if not value:
            return 'off'
        twf = values.get('gce_target_workfunction_ev')
        return f"on (TWF={twf} eV, plane={values.get('pcc_parallel_plane', 'XY')})"
    if field.kind == 'band_path':
        return format_band_kpoint_sets(value)
    return display(value)


def display(value):
    if value is None:
        return "auto / not set"
    if type(value) is bool:
        return "on" if value else "off"
    if isinstance(value, tuple):
        return " ".join(map(str, value))
    return str(value)


def parse_value(field, raw):
    """Local lexical/range validation only; cross-field chemistry stays in inputgen."""
    if field.kind == 'basis':
        return numbered_basis(int(raw)) if raw.isdigit() else parse_basis(raw)
    if field.kind == 'aux_basis':
        return numbered_auxiliary_basis(int(raw)) if raw.isdigit() else parse_auxiliary_basis(raw)
    if field.kind == 'fixed_atoms':
        return parse_fixed_atoms(raw)
    if field.kind == 'band_path':
        return parse_band_kpoint_sets(raw)
    if field.kind == 'paths':
        import json
        value = json.loads(raw)
        if not isinstance(value, list) or any(not isinstance(p, str) or not p for p in value):
            raise ValueError('Expected a JSON list of nonempty file paths')
        return tuple(value)
    if field.kind == 'basis_map':
        return parse_basis_overrides(raw)
    if field.kind == 'hubbard':
        return parse_dft_plus_u(raw)
    if field.kind == 'magnetic':
        return parse_magnetism(raw)
    if field.optional and raw.lower() == "auto":
        return None
    if field.name == 'method':
        from .xtb import XTB_NUMBERS, parse_method
        return XTB_NUMBERS[int(raw)] if raw in {str(n) for n in XTB_NUMBERS} else parse_method(raw)
    if field.name == "functional" and not raw.isdigit():
        return parse_functional(raw)
    if field.choices:
        if raw in tuple(str(i) for i in range(1, len(field.choices)+1)):
            return field.choices[int(raw)-1]
        for choice in field.choices:
            if raw.casefold() == choice.casefold():
                return choice
        raise ValueError("Select a listed number or name")
    if field.kind == "bool":
        if raw.lower() in ("y", "yes", "1", "true", "on", "\u5f00\u542f"):
            return True
        if raw.lower() in ("n", "no", "0", "false", "off", "\u5173\u95ed"):
            return False
        raise ValueError("Enter y/n (on/off)")
    if field.kind == "text":
        if any(ord(c) < 32 or ord(c) == 127 for c in raw):
            raise ValueError("Text or paths must not contain control characters")
        return str(Path(raw).expanduser()) if field.name in {'path', 'output', 'data_dir'} else raw
    converter = int if field.kind.startswith("int") else float
    if field.kind.endswith("3"):
        parts = raw.split()
        if len(parts) != 3:
            raise ValueError("Enter three space-separated numbers")
        value = tuple(converter(p) for p in parts)
        numbers = value
    else:
        value = converter(raw)
        numbers = (value,)
    for number in numbers:
        if isinstance(number, float) and not math.isfinite(number):
            raise ValueError("Values must be finite, not NaN/Inf")
        if field.positive and number <= 0:
            raise ValueError("Values must be positive")
        if field.minimum is not None and number < field.minimum:
            raise ValueError(f"Values must be >= {field.minimum:g}")
    return value


def command_arguments(path, frame, output, settings):
    """Replayable argv; no shell execution. Equals protects dash-prefixed text."""
    args = [sys.executable, "-m", "cp2kkit", "generate-input", str(Path(path).resolve()),
            f"--frame={frame}", f"--output={output}"]
    for name, value in asdict(settings).items():
        flag = "--" + name.replace("_", "-")
        if name == 'basis':
            args.append(flag+'='+basis_option(value).id)
        elif name == 'aux_basis':
            args.append(flag+'='+auxiliary_option(value).id)
        elif name in {'basis_files', 'potential_files', 'aux_basis_files'}:
            file_flag = {'basis_files': 'basis-file', 'potential_files': 'potential-file', 'aux_basis_files': 'aux-basis-file'}[name]
            for file in value:
                args.append('--'+file_flag+'='+file)
        elif name == 'basis_overrides':
            if value:
                args.append(flag+'='+format_basis_overrides(value))
        elif name == 'dft_plus_u':
            if value:
                args.append(flag+'='+format_dft_plus_u(value))
        elif name == 'magnetism':
            if value is not None:
                args.append(flag+'='+format_magnetism(value))
        elif name == 'band_kpoint_sets':
            if value:
                args.append('--band-path='+format_band_kpoint_sets(value))
        elif type(value) is bool:
            default_value = getattr(InputSettings(), name)
            if default_value:
                if not value:
                    args.append("--no-" + name.replace("_", "-"))
            elif value:
                args.append(flag)
        elif value is not None:
            if isinstance(value, tuple):
                args.extend([flag, *map(str, value)])
            else:
                args.append(f"{flag}={value}")
    return args


class Cancelled(Exception):
    """Cancel an operation; rollback unfinished writes, retain completed files."""


class SessionExit(Exception):
    """Quit/EOF exits the entire interactive session, including nested operations."""


class Menu:
    def __init__(self, stdin, stdout, plain=False, width=None):
        self.stdin, self.stdout = stdin, stdout
        self.presenter = Presenter(stdout, plain, width)

    def show(self, text=""):
        self.presenter.show(text)

    def heading(self, text):
        self.presenter.heading(text)

    def ask(self, prompt):
        self.stdout.write(prompt)
        self.stdout.flush()
        line = self.stdin.readline()
        if not line:
            raise SessionExit
        raw = line.strip()
        if raw.lower() in ("q", "quit"):
            raise SessionExit
        if raw.lower() == 'cancel':
            raise Cancelled
        return raw

    def edit(self, field, current, values=None):
        if field.kind == 'basis':
            from .basis_ui import edit_basis
            return edit_basis(self, current, values)
        if field.kind == 'aux_basis':
            from .basis_ui import edit_auxiliary_basis
            return edit_auxiliary_basis(self, current, values)
        self.show(field.label)
        if field.name == 'method':
            from .xtb import XTB_NUMBERS
            self.show('  DFT. Return to the retained DFT functional')
            for number, choice in XTB_NUMBERS.items():
                self.show(f'  {number}. {choice}')
        else:
            for i, choice in enumerate(field.choices, 1):
                self.show(f"  {i}. {choice}")
        extra = "; auto restores automatic/disabled optional values" if field.optional else ""
        current_text = (format_basis_overrides(current) if field.kind == 'basis_map' else
                        format_dft_plus_u(current) if field.kind == 'hubbard' else
                        format_magnetism(current) if field.kind == 'magnetic' else
                        format_band_kpoint_sets(current) if field.kind == 'band_path' else display(current))
        while True:
            raw = self.ask(f"Current [{current_text}]; Enter keeps{extra}; back returns; cancel cancels; q exits: ")
            if not raw or raw.lower() == 'back':
                return current
            try:
                return parse_value(field, raw)
            except ValueError as exc:
                self.show(f"Invalid input: {exc}")

    def group(self, title, fields, values, on_change=None):
        all_fields = fields
        while True:
            fields = visible_fields(all_fields, values)
            self.heading(f"\n--- {title} ---")
            for i, field in enumerate(fields, 1):
                self.show(f"  {i}. {field.label}: {field_display(field, values)}")
            raw = self.ask(f"Select [0-{len(fields)}]; 0/back returns; cancel cancels; q exits: ")
            if raw.lower() in {"0", "back"}:
                return
            if raw not in tuple(str(i) for i in range(1, len(fields)+1)):
                self.show("Invalid menu number")
                continue
            field = fields[int(raw)-1]
            old = values[field.name]
            values[field.name] = self.edit(field, old, values)
            if values[field.name] != old:
                values.get('_edited', set()).add(field.name)
                if on_change is not None:
                    on_change()

    def review(self, values, full=False):
        """Read and validate without writing; caller can fix an invalid draft."""
        settings = InputSettings(**{name: values[name] for name in InputSettings.__dataclass_fields__})
        structure = read_structure(values["path"], values["frame"])
        text, manifest = generate_input(structure, settings)
        self.heading("\n--- Review & write (not runtime/convergence certification) ---")
        self.show(f"Source: {Path(values['path']).resolve()}; frame={values['frame']}")
        if settings.method != 'DFT':
            model = manifest['method_profile']
            self.show(f"Method: {model['model']}; backend: {model['backend']}; target CP2K {settings.cp2k_version}")
            self.show(f"Project: {manifest['settings']['project']}; run type: {settings.run_type}; periodicity: NONE; Gamma")
            self.show(f"Charge [e]: {settings.charge}; multiplicity: {manifest['settings']['multiplicity']}; reference electrons: {manifest['explicit_electron_count']}")
            self.show(f"Solver: {model['solver']}; self-consistent: {model['self_consistent']}; MAX_SCF: {model['effective_max_scf']}")
            self.show(f"EPS_SCF: {manifest['effective_eps_scf']}; tblite ACCURACY: {model['accuracy']}; convergence control: {model['convergence_control']}")
            self.show(f"Intrinsic dispersion: {model['intrinsic_dispersion']}; model data: {model['data_validation']}")
            self.show('DFT XC/basis/potential/grid/Poisson controls: not applicable. Build/runtime/convergence unverified.')
            self.show(f"Fixed atoms: {manifest['constraints']['fixed_atoms']}; generated cell [angstrom]: {manifest['generated_structure']['cell']}")
            if settings.run_type == 'GEO_OPT':
                self.show(f"Optimizer: {settings.optimizer}; max_iter: {settings.max_iter}; trajectory: {settings.trajectory_format}")
                self.show(f"TRUST_RADIUS [angstrom]: {manifest['motion_output']['trust_radius_angstrom']}")
        else:
            self.show(f"Charge [e]: {settings.charge}; Spin multiplicity: {manifest['settings']['multiplicity']}"
                      + (' (auto: electron parity)' if settings.multiplicity is None else ''))
            if settings.dft_plus_u or settings.magnetism is not None:
                self.show(f"DFT+U [eV]: {format_dft_plus_u(settings.dft_plus_u)}"
                          + ('; projectors: MULLIKEN' if settings.dft_plus_u else ''))
                self.show(f"UKS: {manifest['electronic_extensions']['uks']}; initial magnetism: {format_magnetism(settings.magnetism)}")
            self.show(f"Periodicity: {''.join(a for a, flag in zip('XYZ', manifest['generated_structure']['pbc']) if flag) or 'NONE'}; Dispersion: {settings.dispersion}")
            self.show(f"Project: {field_display(Field('project', ''), values)}")
            self.show(f"Grid: CUTOFF={settings.cutoff} Ry; REL_CUTOFF={settings.rel_cutoff} Ry")
            self.show(f"k-points: {display(settings.kpoints)}")
            self.show(f"SCF limits: inner/diag={field_display(Field('max_scf', ''), values)}"
                      + (f"; outer={settings.max_outer_scf}" if settings.scf == 'ot' and settings.outer_scf
                         else "; outer=off" if settings.scf == 'ot' else ''))
            if settings.scf == 'diag':
                sm = manifest['scf_controls']['smearing']
                if sm is None:
                    sm_text = 'off'
                elif sm['electronic_temperature_k'] is not None:
                    sm_text = f"{settings.smearing} K"
                else:
                    sm_text = f"{sm['method']} SIGMA={sm['sigma_ev']} eV"
                self.show(f"Smearing: {sm_text}; "
                          f"ADDED_MOS={field_display(Field('added_mos', ''), values)}")
                mix = manifest['scf_controls']['mixing']
                if mix is not None:
                    self.show(f"Mixing: {mix['method']} (ALPHA={mix['alpha']}"
                              + (f", BETA={mix['beta_bohr_inv']}" if mix['beta_bohr_inv'] is not None else "")
                              + (f", NBUFFER={mix['nbuffer']}" if mix['nbuffer'] is not None else "") + ")")
            if settings.run_type in {'GEO_OPT', 'CELL_OPT'}:
                self.show(f"Optimization: {settings.optimizer}; max_iter={settings.max_iter}")
                motion_out = manifest['motion_output']
                motion_rst = (f"backup copies: {motion_out['restart_backup_copies']}"
                              if motion_out['restart_enabled'] else "OFF")
                self.show(f"Trajectory: {settings.trajectory_format}; MOTION restart {motion_rst}")
                self.show(f"Fixed atoms (1-based, fractional XYZ): {manifest['settings']['fixed_atoms']}; count={len(manifest['constraints']['fixed_atoms'])}")
                if manifest['motion_output']['trust_radius_angstrom'] is not None:
                    self.show(f"TRUST_RADIUS: {settings.trust_radius} angstrom")
            if settings.run_type == 'CELL_OPT':
                self.show(f"External pressure: {settings.pressure} bar")
            electron_label = "All electrons (including core)" if manifest['electron_count_model'] == 'all_electron' else "Explicit valence electrons"
            self.show(f"Atoms: {len(structure.symbols)}; {electron_label}: {manifest['explicit_electron_count']}")
            self.show(f"Target version: {settings.cp2k_version}; Run type: {settings.run_type}; Method: {manifest['method_profile']['qs_method']}/{settings.functional}")
            self.show(f"XC backend: {manifest['method_profile']['xc_backend']}; target build verified: False")
            hfx = manifest['method_profile'].get('hfx')
            if hfx:
                label = 'RI-HFX' if hfx['ri_hfx'] else 'Direct HFX'
                self.show(f"{label}: fraction={hfx['fraction']}; operator={hfx['interaction_potential']}; "
                          f"omega={hfx['omega']} bohr^-1; radius={hfx['cutoff_radius_angstrom']} angstrom")
                self.show(f"EPS_SCHWARZ={hfx['eps_schwarz']}; ADMM={hfx['admm']}; RI-HFX={hfx['ri_hfx']}; runtime validated: False")
                if hfx['ri_hfx']:
                    ri = hfx['ri']
                    self.show(f"RI_HFX: AUTO_BASIS {ri['basis_size']}; metric {ri['metric']} ({ri['effective_metric_operator']}); "
                              f"RI radius={ri['effective_metric_cutoff_radius_angstrom']} angstrom; "
                              f"EPS_FILTER={ri['eps_filter']}; MEMORY_CUT={ri['memory_cut']} (batching, not a memory cap)")
                    self.show(f"RI parent: {ri['basis_parent_role']}; checked source identity only, generated RI basis not validated")
                    self.show("Threshold expectations from target 2026.2 sources, not runtime observations:")
                    for path, threshold in ri['thresholds'].items():
                        self.show(f"  {path}={threshold['value']:.12g} ({threshold['selection']})")
                else:
                    self.show(f"MAX_MEMORY={hfx['max_memory_mib_per_mpi_process']} MiB per MPI process (not total job memory)")
            nonlocal_xc = manifest['nonlocal_correlation']
            if nonlocal_xc['enabled']:
                self.show(f"Required nonlocal correlation: {nonlocal_xc['type']}; kernel: {nonlocal_xc['kernel_file']}; "
                          f"parameters b/C: {nonlocal_xc['parameters']}; source bytes checked: {nonlocal_xc['kernel_source'] is not None}; "
                          "runtime/physical validation: False")
            self.show(f"Basis selection: {manifest['basis_selection']['number']} [{manifest['basis_selection']['id']}]; data: {manifest['basis_validation']['status']}; runtime validated: False")
            gapw = manifest['method_profile']['gapw']
            if gapw:
                self.show(f"All-electron automatic setup: {gapw['profile']} v{gapw['profile_version']}; not convergence certification")
                for item in gapw['automatic_settings']:
                    self.show(f"  {item['setting']} = {item['value']}: {item['reason']}")
                self.show('Preserved user settings: '+', '.join(gapw['preserved']))
            self.show(f"Basis files: {', '.join(manifest['method_profile']['basis_files'])}")
            admm = manifest['method_profile'].get('admm')
            if admm:
                self.show(f"ADMM: {admm['method']}; purification {admm['purification']}; operator-consistent DEFAULT correction; exchange scaling {admm['exchange_scaling_model']}; variant {admm['variant']}")
                self.show('AUX_FIT: '+', '.join(f"{label}={kind['aux_fit']['basis']}" for label, kind in manifest['kinds'].items()))
            if settings.basis_overrides:
                self.show(f"Element basis overrides: {format_basis_overrides(settings.basis_overrides)}")
            if settings.scf == 'ot':
                self.show(f"OT ALGORITHM: {manifest['method_profile']['ot_algorithm']}; selection: {settings.ot_algorithm or 'auto'}")
            wfn_out = manifest['wavefunction_output']
            if wfn_out['restart_enabled']:
                self.show(f"SCF wavefunction restart backups: {wfn_out['restart_backup_copies']}; restart writing is not disabled")
            else:
                self.show("SCF wavefunction restart writing: OFF")
            rst = manifest['restart_template']
            if rst['emitted']:
                self.show(f"SCF_GUESS: {rst['scf_guess']}; WFN_RESTART_FILE_NAME: {rst['filename'] if rst['filename_emitted'] else 'default (' + rst['filename'] + ')'}")
            else:
                self.show(f"Restart suggestion (metadata only, inactive): {rst['filename']}")
            self.show(f"SCF: {settings.scf}; Effective EPS_SCF: {manifest['effective_eps_scf']}; "
                      f"EPS_DEFAULT: {manifest['scf_controls']['eps_default']}; Poisson: {manifest['poisson_solver']}")
            if manifest.get("vibrational_analysis"):
                vib = manifest["vibrational_analysis"]
                self.show(f"Vibration DX: {vib['displacement_bohr']} bohr [{vib['displacement_origin']}]; "
                          f"EPS_SCF: {vib['eps_scf']} [{vib['eps_scf_origin']}]; "
                          f"QS EPS_DEFAULT: {vib['qs_eps_default']} [task_preset]")
                if vib.get('scope') == 'periodic_partial_hessian':
                    self.show(f"Poisson: {vib['poisson_solver']} [{vib['poisson_solver_origin']}]; "
                              f"FULLY_PERIODIC: T [{vib['fully_periodic_origin']}]; "
                              f"active atoms: {vib['active_atom_count']} (fixed: {vib['fixed_atom_count']}); "
                              "partial Hessian only (not periodic phonons).")
                    self.show(f"Fixed atoms (1-based, fractional XYZ): {manifest['settings']['fixed_atoms']}; count={len(manifest['constraints']['fixed_atoms'])}")
                else:
                    self.show(f"Poisson: {vib['poisson_solver']} [{vib['poisson_solver_origin']}]; "
                              "MT atomic-envelope check only; electronic-density extent NOT verified; cell unchanged.")
                self.show("Central finite differences of forces; NPROC_REP=1 (processors per replica); "
                          "no intensities/thermochemistry; stationary point NOT verified.")
                self.show("Vibrational PROGRAM_RUN_INFO: ON [task_preset]; forces/Hessian to stdout; "
                          "native 'Minimum Structure' label is NOT optimization evidence.")
            self.show(f"Generated cell [angstrom]: {manifest['generated_structure']['cell']}")
            self.show(f"Coordinates translated: {manifest['coordinates_translated']}")
            for element, kind in manifest['kinds'].items():
                potential_label = "nuclear potential" if kind['basis_kind_type'] == 'all-electron' else "pseudopotential"
                self.show(f"{element}: basis={kind['basis']}; {potential_label}={kind['potential']}")
                self.show(f"  Selection: {kind['basis_number']} [{kind['basis_id']}]; ORB; {kind['data_validation']}")
                if kind['basis_kind_type'] == 'all-electron':
                    self.show(f"  Nuclear charge Z={kind['nuclear_charge']} [{kind['nuclear_charge_source']}]; explicit electrons={kind['explicit_electrons']}; basis/potential q=not applicable")
                else:
                    self.show(f"  q: basis={kind['basis_q']}; potential={kind['potential_q']} [{kind['potential_q_source']}]; pairing={kind['protocol_pairing']}")
                self.show(f"  Basis file: {kind['basis_file']}; potential approximation: {kind['potential_approximation']}")
                self.show(f"  Potential file: {kind['potential_file']}")
                for role in ('basis', 'potential'):
                    source = kind[role+'_source']
                    if source:
                        self.show(f"  {role} source: {source['path']}:{source['entry_line']}; sha256={source['sha256']}; data version={source['data_version'] or 'unknown'}")
                if kind.get('initial_magnetization') is not None:
                    self.show(f"  Initial MAGNETIZATION: {kind['initial_magnetization']}; element: {kind['element']}")
            self.show(f"Effective density output: electron={manifest['density_output']['electron_density']}, "
                      f"spin={manifest['density_output']['spin_density']}, stride={manifest['density_output']['stride']}")
            extra = manifest['extra_cube_output']
            self.show(f"Native potential CUBE: {extra['potential']['enabled']} (opposite physical ESP sign)")
            self.show(f"Orbital CUBEs: {extra['orbitals']['enabled']}; NHOMO={extra['orbitals']['nhomo']}, "
                      f"NLUMO={extra['orbitals']['nlumo']}; spin channels={extra['orbitals']['spin_channels']}")
        for warning in manifest["warnings"]:
            self.show(f"Warning: {warning}")
        self.show(f"Input path: {Path(values['output']).resolve()}")
        self.show("Density-difference bundle: all targets must be new." if settings.density_difference else
                  "Existing regular .inp may be replaced; source/data files and other results stay protected.")
        if settings.write_json:
            self.show(f"Sidecar path: {Path(str(values['output'])+'.json').resolve()} (existing JSON is protected)")
        else:
            self.show("JSON output: disabled (three inputs and atom map)" if settings.density_difference else "JSON output: disabled (input only)")
        if settings.density_difference:
            from .density_workflow import bundle_paths
            workflow = manifest["density_difference"]
            self.show("Density difference: n_whole - n_fragment_A - n_fragment_B (electron-number density)")
            for label in ("whole", "fragment_a", "fragment_b"):
                component = workflow["components"][label]
                self.show(f"{label}: atoms={len(component['generated_structure']['symbols'])}; charge={component['settings']['charge']}; multiplicity={component['settings']['multiplicity']}; electrons={component['explicit_electron_count']}")
            self.show("Whole-to-fragment atom mapping: "+str(workflow["atom_mapping"]))
            self.show("Bundle paths (all exclusive): "+", ".join(map(str, bundle_paths(settings, values["output"]))))
        if full:
            self.show("Reproducible command (current working directory; not executed automatically):")
            self.show(shlex.join(command_arguments(values["path"], values["frame"], values["output"], settings)))
            self.show("\n--- Input preview (not written) ---\n" + text)
            if settings.density_difference:
                for label in ("fragment_a", "fragment_b"):
                    self.show("\n--- "+label+" preview ---\n"+manifest["density_difference"]["components"][label]["input_text"])
        return structure, settings


def run_interactive(path, frame, output, settings, stdin=None, stdout=None, plain=False,
                    parent_session=False):
    """CLI-seeded single menu using the same staged input writer as batch."""
    from .input_editor import run_editor
    return run_editor(path, frame, output, settings, stdin, stdout, plain, parent_session)
