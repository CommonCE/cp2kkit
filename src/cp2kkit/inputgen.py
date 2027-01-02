"""Conservative GPW, all-electron GAPW and bounded GFN-xTB input generation.

The original GPW subset was inspired by Multiwfn outCP2Kinp.

This is a deliberately limited Python implementation, not a full port or a
claim of clean-room development. Reference: Multiwfn 2026.10.1,
cp2kmate.f90, outCP2Kinp. See THIRD_PARTY_NOTICES.md and
third_party/multiwfn/PROVENANCE.md for source/terms.
Multiwfn references (required by its published custom terms):
Tian Lu, Feiwu Chen, J. Comput. Chem. 33, 580-592 (2012), doi:10.1002/jcc.22885.
Tian Lu, J. Chem. Phys. 161, 082503 (2024), doi:10.1063/5.0216272.
No CP2K execution or input preprocessor expansion is performed.
"""
import copy
import hashlib
import math
import os
import re
import stat
import tempfile
from contextlib import ExitStack
from dataclasses import asdict, dataclass, replace
from decimal import Decimal
from pathlib import Path

from . import __version__
from .errors import KitError, OutputExists
from .io import json_text, new_file, read_text, unsupported_hard_link_error
from .models import SCHEMA_VERSION
from .structure import Structure, check_cell
from .spin_settings import atomic_kinds, validate_requests
from .method_profiles import BASES, FUNCTIONALS, electron_model, resolve_method, xc_lines
from .all_electron_catalog import AE_SOURCES
from .gapw import GAPW_PROFILES, resolve_gapw, resolve_ngrids
from .data_catalog import CATALOG_SOURCES
from .basis_registry import DEFAULT_BASIS, basis_option, migrate_basis
from .cp2k_data import cp2k_long_path
from .constraints import CONSTRAINT_REFERENCE, resolve_fixed_atoms
from .functional_registry import parse_functional
from .hybrid import validate_hfx_controls, resolve_hfx, hf_lines, hybrid_runtime_file
from .admm import validate_admm, resolve_admm, admm_lines
from .ri_hfx import validate_ri_hfx, resolve_ri_hfx, ri_dft_lines, acceleration_capabilities, qs_eps_default
from .auxiliary_basis import DEFAULT_AUXILIARY_BASIS, auxiliary_option, parse_auxiliary_basis
from .cube_output import PRINT_EACH, validate_cube_requests, resolve_extra_cubes, extra_cube_lines
from .scf_settings import (
    MIXING_METHODS,
    SMEARING_METHODS,
    ScfConfig,
    render_mixing_lines,
    render_outer_scf_lines,
    render_smearing_lines,
    resolve_scf_config,
    scf_manifest_section,
    smearing_requested,
)
from .restart_settings import (
    SCF_GUESS_CHOICES,
    RestartConfig,
    render_motion_print_restart_lines,
    render_scf_guess_lines,
    render_scf_print_restart_lines,
    render_wfn_restart_file_lines,
    resolve_restart_config,
    restart_template_manifest,
    wavefunction_output_manifest,
)
from .population import (
    PopulationConfig,
    population_manifest_section,
    render_population_lines,
    resolve_population_config,
    validate_population_raw,
)
from .electronic_structure import (
    ElectronicStructureConfig,
    electronic_structure_manifest_section,
    parse_band_kpoint_sets,
    render_electronic_structure_lines,
    resolve_electronic_structure_config,
    validate_electronic_structure_raw,
)
from .surface_settings import (
    SurfaceConfig,
    apply_slab_centering,
    render_dft_dipole_lines,
    render_topology_center_lines,
    resolve_surface_config,
    surface_manifest_section,
    validate_surface_raw,
)
from .electrochem_settings import (
    ElectrochemConfig,
    electrochem_manifest_section,
    render_dft_sccs_pcc_lines,
    render_scf_gce_lines,
    resolve_electrochem_config,
    validate_electrochem_raw,
)
from . import vibration

MULTIWFN_CITATIONS = (
    "Tian Lu, Feiwu Chen, J. Comput. Chem. 33, 580-592 (2012). DOI: 10.1002/jcc.22885",
    "Tian Lu, J. Chem. Phys. 161, 082503 (2024). DOI: 10.1063/5.0216272",
)
CP2K_VERSIONS = ("2024.1", "2024.2", "2024.3", "2025.1", "2025.2", "2026.1", "2026.2")
# Exact source bytes inspected for the common density-output keyword contract.
DENSITY_DEFINITION_HASHES = {
    "2024.1": "2d2156115ed139b1f59e2b9e9db4c5c27909603093aa8ebfd153f89020023887",
    "2024.2": "6a1bdf398bd1f56321ec6eca18be7e1661651b8848f7723367e6e636e9551b22",
    "2024.3": "6a1bdf398bd1f56321ec6eca18be7e1661651b8848f7723367e6e636e9551b22",
    "2025.1": "d85973f39a0a326adb25e75779dd09cccdfc23ab1f469e73ee6d2d3d9180995e",
    "2025.2": "0156c7c6d0afbd5dcd14d2b9d513b249cbd274e3300be16369a521e15d439650",
    "2026.1": "e41fc1ae1c574eddf0faed59cede0e29208f460867bcc6bc89457f54d3c9fd7a",
    "2026.2": "2cef0bc8e85f0ec6c291a5c5101da55fea0658440c15647d42220f530c0aa2bc",
}
RUN_TYPES = ("ENERGY", "ENERGY_FORCE", "GEO_OPT", "CELL_OPT", vibration.TASK)
# cp2kmate.f90 Nval, restricted to matching SR basis/GTH-PBE entries
# checked against CP2K data/BASIS_MOLOPT and data/GTH_POTENTIALS.
_SR_ELEMENTS = ("H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn "
                "Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba "
                "Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn").split()
_SR_VALENCES = (1, 2, 3, 4, 3, 4, 5, 6, 7, 8, 9, 10, 3, 4, 5, 6, 7, 8,
                9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 11, 12, 13, 4, 5, 6, 7, 8,
                9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 11, 12, 13, 4, 5, 6, 7, 8, 9, 10,
                12, 13, 14, 15, 16, 17, 18, 11, 12, 13, 4, 5, 6, 7, 8)
VALENCE = dict(zip(_SR_ELEMENTS, _SR_VALENCES))
# Legacy import-compatible coverage constants; resolution now uses data_catalog.
DIFFUSE_ELEMENTS = set("H C N O F Si P S Cl".split())
PBE_ONLY_ELEMENTS = set("Nb Tc Cd Sn Hf Ta Re Os Ir Pt Hg Tl Po At Rn".split())
PERIODICITIES = ("NONE", "X", "Y", "Z", "XY", "XZ", "YZ", "XYZ")
POISSON_SOLVERS = ("PERIODIC", "ANALYTIC", "MT", "WAVELET")
WAVELET_MIN_FACE_MARGIN_ANGSTROM = 1.0
WAVELET_RECOMMENDED_FACE_MARGIN_ANGSTROM = 3.0
TRAJECTORY_FORMATS = ("PDB", "XYZ", "EXTXYZ")


@dataclass(frozen=True)
class InputSettings:
    project: str | None = None
    run_type: str = "ENERGY"
    functional: str = "PBE"
    basis: str = DEFAULT_BASIS
    dispersion: str = "none"
    charge: int = 0
    multiplicity: int | None = None
    periodic: str | None = None
    poisson_solver: str | None = None  # auto: PERIODIC (XYZ), WAVELET (NONE), ANALYTIC (1D/2D); MT for isolated vibration
    cell: tuple[float, float, float] | None = None  # orthorhombic, angstrom
    vacuum: float = 5.0  # each side, angstrom; only for isolated cell construction
    scf: str = "ot"
    cutoff: float = 400.0  # Ry
    rel_cutoff: float = 55.0  # Ry
    eps_scf: float | None = None
    max_scf: int | None = None  # auto: OT inner 25, diagonalization 128
    max_outer_scf: int = 20
    kpoints: tuple[int, int, int] = (1, 1, 1)
    smearing: float | None = None  # kelvin
    added_mos: int | None = None  # auto: smearing max(30, NINT(natoms/2)), otherwise 0
    optimizer: str = "BFGS"
    max_iter: int = 400
    pressure: float = 1.01325  # bar
    data_dir: str | None = None
    cp2k_version: str = "2026.2"
    electron_density: bool = False
    spin_density: bool = False
    cube_stride: tuple[int, int, int] | None = None
    dft_plus_u: tuple[tuple[str, int, float], ...] = ()  # element, L, Ueff [eV]
    magnetism: tuple[tuple[str, float], ...] | None = None  # None: auto; (): UKS; element/@atom seeds
    basis_overrides: tuple[tuple[str, str], ...] = ()
    allow_pbe_potential: bool = False  # Explicit approval, not an automatic fallback.
    libxc_available: bool = False  # User assertion about target build, never probed.
    basis_files: tuple[str, ...] = ()  # Explicit source disambiguation, no search fallback.
    potential_files: tuple[str, ...] = ()
    custom_basis_file: str | None = None
    custom_basis_name: str | None = None
    custom_potential_file: str | None = None
    custom_potential_name: str | None = None
    gapw_profile: str = 'auto'  # Legacy auto/native names; both use native GAPW controls.
    ot_algorithm: str | None = None  # auto: explicit AE IRAC, PP STRICT
    write_json: bool = False  # Optional provenance sidecar; existing JSON is never overwritten.
    trust_radius: float = 0.2  # angstrom; GEO_OPT/CELL_OPT BFGS/LBFGS only
    trajectory_format: str = 'XYZ'  # MOTION position trajectory, optimization only
    fixed_atoms: str = 'off'  # 1-based indices/ranges in loaded geometry; fractional XYZ
    density_difference: bool = False
    fragment_a_indices: str = 'off'
    fragment_a_charge: int | None = None
    fragment_a_multiplicity: int | None = None
    fragment_b_charge: int | None = None
    fragment_b_multiplicity: int | None = None
    method: str = 'DFT'  # xTB is a separate model, not an XC functional.
    tblite_available: bool = False  # User build assertion, never detected.
    xtb_accuracy: float = 1.0  # Dimensionless tblite numerical accuracy factor.
    hf_eps_schwarz: float = 1e-6
    hf_memory: int = 512  # MiB per MPI process, not total job memory.
    hf_cutoff_radius: float | None = None  # angstrom, periodic global hybrids only.
    pbeh_fraction: float | None = None  # Explicit dimensionless HF fraction in (0, 1], PBEH only.
    admm: bool = False
    admm_purification: str | None = None  # auto: OT MO_DIAG, diagonalization NONE.
    aux_basis: str = DEFAULT_AUXILIARY_BASIS  # Independent AUX_FIT registry ID, not ORB/RI.
    aux_basis_files: tuple[str, ...] = ()  # Actual Gaussian libraries; no header-only fallback.
    ri_hfx: bool = False
    ri_basis_size: str = 'MEDIUM'  # AUTO_BASIS RI_HFX size, not an AUX_FIT ID.
    ri_eps_filter: float = 1e-9  # Dimensionless tensor filtering threshold.
    ri_memory_cut: int = 3  # Tensor batching factor, not a memory cap.
    ri_metric: str = 'HFX'  # Independent RI operator; exchange operator is unchanged.
    ri_cutoff_radius: float | None = None  # Required only for TRUNCATED RI metric [angstrom].

    admm_variant: str = 'BASIS_PROJECTION'  # Explicit ADMMS never follows automatically from RI.
    hartree_potential: bool = False  # Native CP2K sign, opposite physical ESP.
    mo_cubes: bool = False
    mo_nhomo: int = 1  # Per-spin frontier counts; zero omits this class.
    mo_nlumo: int = 1
    vibration_displacement_bohr: float | None = None  # auto: explicit native DX 0.01 bohr
    eps_default: float | None = None  # auto: task default (1e-10 ENERGY, 1e-12 OPT, 1e-14 VIB)
    outer_scf: bool = True  # OT outer SCF section toggle (default on)
    mixing_method: str | None = None  # diag only; auto: BROYDEN_MIXING
    mixing_alpha: float | None = None  # diag only; auto: 0.4
    mixing_beta: float | None = None  # diag only [bohr^-1]
    mixing_nbuffer: int | None = None  # diag only; auto: 8 for BROYDEN_MIXING
    mixing_qk: float | None = None  # NEW_PULAY_MIXING only [bohr^-1]
    mixing_qkappa: float | None = None  # NEW_PULAY_MIXING only [bohr^-1]
    mixing_qm: float | None = None  # NEW_PULAY_MIXING only [bohr^-1]
    smearing_method: str | None = None  # auto: FERMI_DIRAC when smearing is set; GAUSSIAN/METHFESSEL_PAXTON/MARZARI_VANDERBILT
    smearing_sigma: float | None = None  # eV; for GAUSSIAN/METHFESSEL_PAXTON/MARZARI_VANDERBILT
    wfn_restart_write: bool = True  # SCF/PRINT/RESTART toggle
    wfn_restart_backup_copies: int = 0  # SCF/PRINT/RESTART BACKUP_COPIES
    motion_restart_write: bool = True  # MOTION/PRINT/RESTART toggle (optimization tasks)
    motion_restart_backup_copies: int = 0  # MOTION/PRINT/RESTART BACKUP_COPIES
    scf_guess: str | None = None  # auto: omit SCF_GUESS; explicit ATOMIC/RESTART/MOPAC/CORE/RANDOM
    wfn_restart_file: str | None = None  # WFN_RESTART_FILE_NAME (requires scf_guess=RESTART; never opened)
    mulliken: bool = False  # FORCE_EVAL/DFT/PRINT/MULLIKEN
    lowdin: bool = False  # FORCE_EVAL/DFT/PRINT/LOWDIN
    hirshfeld: bool = False  # FORCE_EVAL/DFT/PRINT/HIRSHFELD
    hirshfeld_self_consistent: bool = False  # CP2K SELF_CONSISTENT (scales full shape function)
    hirshfeld_shape_function: str | None = None  # auto: GAUSSIAN; or DENSITY
    hirshfeld_reference_charge: str | None = None  # auto: ATOMIC; or MULLIKEN
    voronoi: bool = False  # FORCE_EVAL/DFT/PRINT/VORONOI (requires libvori_available)
    voronoi_radii: str | None = None  # auto: VDW; or UNITY/COVALENT
    libvori_available: bool = False  # User build assertion for LibVori, never probed.
    # Electronic structure (0.6.2; menus 620-622)
    dos: bool = False  # FORCE_EVAL/DFT/PRINT/DOS
    dos_delta_e: float | None = None  # DELTA_E [hartree]
    dos_nlumo: int | None = None  # NLUMO (-1=all, >=0)
    dos_ndigits: int | None = None  # NDIGITS
    dos_curve: bool = False  # FORCE_EVAL/DFT/PRINT/DOS/CURVE
    dos_curve_unit: str | None = None  # EV | HARTREE
    dos_curve_zero: str | None = None  # AUTO | ABSOLUTE | FERMI | HOCO
    dos_broaden_type: str | None = None  # GAUSSIAN | LORENTZIAN | PSEUDO_VOIGT
    dos_broaden_width_ev: float | None = None  # WIDTH [eV]
    dos_voigt_mixing: float | None = None  # VOIGT_MIXING in [0, 1]
    pdos: bool = False  # FORCE_EVAL/DFT/PRINT/DOS/PDOS
    pdos_components: bool = False  # COMPONENTS T
    ldos_atoms: str = 'off'  # 1-based atom indices/ranges for DOS/LDOS
    band_structure: bool = False  # FORCE_EVAL/DFT/PRINT/BAND_STRUCTURE
    band_kpoint_sets: tuple[tuple[tuple[str, float, float, float], ...], ...] = ()
    band_npoints: int = 20  # NPOINTS per k-path segment
    band_units: str = 'B_VECTOR'  # B_VECTOR | CART_ANGSTROM | CART_BOHR
    band_added_mos: int = 0  # BAND_STRUCTURE/ADDED_MOS
    band_file_name: str | None = None  # BAND_STRUCTURE/FILE_NAME
    # Surface centering, dipole correction, and work function prep (0.6.2; menus 213, 612, 920)
    center_coordinates: str = 'off'  # off | cp2k | slab-x | slab-y | slab-z
    center_point: tuple[float, float, float] | None = None  # angstrom (center_coordinates='cp2k')
    surface_dipole_correction: bool = False  # SURFACE_DIPOLE_CORRECTION T
    surf_dip_dir: str = 'Z'  # X | Y | Z
    surf_dip_pos: float | None = None  # angstrom (-1.0 auto min-density)
    surf_dip_switch: bool = False  # SURF_DIP_SWITCH T
    work_function: bool = False  # 612: slab work-function prep (enables V_HARTREE_CUBE + checks)
    work_function_axis: str = 'z'  # x | y | z
    # SCCS implicit solvation and GC-SCF (0.6.2; menus 901-903, 921)
    sccs: bool = False  # FORCE_EVAL/DFT/SCCS
    sccs_method: str = 'ANDREUSSI'  # ANDREUSSI | SAA_ANDREUSSI
    sccs_dielectric: float = 78.36  # RELATIVE_PERMITTIVITY
    sccs_rho_min: float | None = None  # RHO_MIN
    sccs_rho_max: float | None = None  # RHO_MAX
    sccs_r_solv: float | None = None  # SAA_ANDREUSSI/R_SOLV [bohr]
    sccs_f0: float | None = None  # SAA_ANDREUSSI/F0
    sccs_gamma: float | None = None  # GAMMA [mN/m]
    sccs_alpha: float | None = None  # ALPHA [mN/m]
    sccs_beta: float | None = None  # BETA [GPa]
    sccs_derivative_method: str | None = None  # FFT | CD3 | CD5 | CD7
    sccs_eps_sccs: float | None = None  # EPS_SCCS
    sccs_eps_scf: float | None = None  # SCCS/EPS_SCF
    sccs_max_iter: int | None = None  # SCCS/MAX_ITER
    sccs_mixing: float | None = None  # SCCS/MIXING
    gce: bool = False  # FORCE_EVAL/DFT/SCF/GCE + PLANAR_COUNTER_CHARGE
    gce_target_workfunction_ev: float | None = None  # TARGET_WORKFUNCTION [eV]
    gce_mixing_coef: float = 0.3  # MIXING_COEF
    pcc_parallel_plane: str = 'XY'  # XY | YZ | XZ
    pcc_dist_edge_angstrom: float = 1.0  # DIST_EDGE [angstrom]
    pcc_gau_c_angstrom: float = 0.1  # GAU_C [angstrom]

    @classmethod
    def from_config(cls, values, source_version=None):
        """Load settings or a generator sidecar; numeric legacy choices need a version."""
        values = dict(values)
        if 'settings' in values:
            if values.get('basis_selection', {}).get('registry_version') is not None:
                if values['basis_selection']['registry_version'] != 1:
                    raise KitError('Unsupported basis registry version; no numeric interpretation is inferred')
                # Software 0.2.6 includes both the legacy and registry-v1 editor.
                # Registry-v1 configs must contain string IDs, not legacy positions.
                source_version = None
            else:
                source_version = source_version or values.get('generator', {}).get('version')
            values = dict(values['settings'])
        try:
            values['functional'] = parse_functional(values.get('functional', 'PBE'))
            values['aux_basis'] = parse_auxiliary_basis(values.get('aux_basis', DEFAULT_AUXILIARY_BASIS))
        except ValueError as exc:
            raise KitError(str(exc)) from exc
        from .xtb import parse_method
        try:
            values['method'] = parse_method(values.get('method', 'DFT'))
        except ValueError as exc:
            raise KitError(str(exc)) from exc
        values['basis'] = migrate_basis(values.get('basis', DEFAULT_BASIS), source_version)
        if values.get('basis_overrides'):
            values['basis_overrides'] = tuple((el, migrate_basis(basis, source_version))
                                              for el, basis in values['basis_overrides'])
        if 'aux_basis_files' in values and not isinstance(values['aux_basis_files'], (tuple, list)):
            raise KitError('aux_basis_files config must be a list of literal file paths')
        if values.get('poisson_solver') is not None:
            raw_solver = values['poisson_solver']
            if not isinstance(raw_solver, str):
                raise KitError(f'Unsupported poisson_solver: {raw_solver}')
            cleaned_solver = raw_solver.strip()
            values['poisson_solver'] = None if cleaned_solver.lower() == 'auto' else cleaned_solver.upper()
        for upper_field in ('mixing_method', 'smearing_method', 'scf_guess',
                            'hirshfeld_shape_function', 'hirshfeld_reference_charge', 'voronoi_radii',
                            'dos_curve_unit', 'dos_broaden_type', 'sccs_derivative_method'):
            if values.get(upper_field) is not None:
                raw_val = values[upper_field]
                if not isinstance(raw_val, str):
                    raise KitError(f'Unsupported {upper_field}: {raw_val}')
                cleaned = raw_val.strip()
                values[upper_field] = None if cleaned.lower() == 'auto' else cleaned.upper()
        for keep_upper in ('dos_curve_zero', 'band_units', 'surf_dip_dir', 'sccs_method', 'pcc_parallel_plane'):
            if values.get(keep_upper) is not None:
                raw_val = values[keep_upper]
                if not isinstance(raw_val, str):
                    raise KitError(f'Unsupported {keep_upper}: {raw_val}')
                values[keep_upper] = raw_val.strip().upper()
        for keep_lower in ('center_coordinates', 'work_function_axis'):
            if values.get(keep_lower) is not None:
                raw_val = values[keep_lower]
                if not isinstance(raw_val, str):
                    raise KitError(f'Unsupported {keep_lower}: {raw_val}')
                values[keep_lower] = raw_val.strip().lower()
        if 'band_kpoint_sets' in values:
            try:
                values['band_kpoint_sets'] = parse_band_kpoint_sets(values['band_kpoint_sets'])
            except ValueError as exc:
                raise KitError(str(exc)) from exc
        for name in ('cell', 'kpoints', 'cube_stride', 'center_point', 'basis_files', 'potential_files', 'aux_basis_files'):
            if values.get(name) is not None:
                values[name] = tuple(values[name])
        return cls(**values)


def automatic_multiplicity(structure, settings):
    """Minimal parity-compatible default, not a ground-state spin prediction."""
    if type(settings.charge) is not int:
        raise KitError(f'Invalid integer charge: {settings.charge}')
    from .xtb import xtb_counts
    if settings.method != 'DFT':
        counts = xtb_counts(structure.symbols)
    else:
        _, counts = electron_model(settings, sorted(set(structure.symbols)), VALENCE)
    electrons = sum(counts[symbol] for symbol in structure.symbols) - settings.charge
    if electrons <= 0:
        raise KitError('Automatic multiplicity requires a positive electron count')
    return 1 + electrons % 2


def positive(value, name):
    if not math.isfinite(value) or value <= 0:
        raise KitError(f"{name} must be finite and positive")


def scientific_number(value):
    """Readable uppercase scientific notation without losing user precision."""
    mantissa, exponent = format(Decimal(str(value)), 'E').split('E')
    if '.' in mantissa:
        mantissa = mantissa.rstrip('0').rstrip('.')
    if '.' not in mantissa:
        mantissa += '.0'
    return f'{mantissa}E{int(exponent):+03d}'


def geometry_number(value):
    """Numeric value actually serialized at eight decimal places, without -0."""
    rounded = float(format(value, '.8f'))
    return 0.0 if rounded == 0.0 else rounded


def _is_orthorhombic_cell(cell):
    return (all(cell[i][j] == 0.0 for i in range(3) for j in range(3) if i != j)
            and all(cell[i][i] > 0.0 for i in range(3)))


def resolve_periodicity(structure, s):
    """Resolve effective periodicity string from settings or structure PBC."""
    periodic = s.periodic
    if periodic is None and structure.pbc is not None:
        if len(structure.pbc) != 3 or any(type(v) is not bool for v in structure.pbc):
            raise KitError("PBC must contain three boolean flags")
        periodic = "".join(axis for axis, flag in zip("XYZ", structure.pbc) if flag) or "NONE"
    if periodic not in PERIODICITIES:
        raise KitError("Periodicity is unknown: specify --periodic explicitly (NONE for isolated molecules)")
    return periodic


def resolve_poisson_solver(s, periodic):
    """Resolve effective CP2K POISSON_SOLVER and validate compatibility with periodicity."""
    if s.poisson_solver not in (None, *POISSON_SOLVERS):
        raise KitError(f"Unsupported Poisson solver: {s.poisson_solver}")
    if s.run_type == vibration.TASK:
        if periodic == "NONE":
            if s.poisson_solver not in (None, "MT"):
                raise KitError("Molecular VIBRATIONAL_ANALYSIS currently requires POISSON_SOLVER MT (or auto); no solver is changed")
            return "MT", ("user_explicit" if s.poisson_solver == "MT" else "task_preset")
        if periodic == "XYZ":
            if s.poisson_solver not in (None, "PERIODIC"):
                raise KitError("Periodic VIBRATIONAL_ANALYSIS currently requires POISSON_SOLVER PERIODIC (or auto); no solver is changed")
            return "PERIODIC", ("user_explicit" if s.poisson_solver == "PERIODIC" else "task_preset")
        return (s.poisson_solver or "ANALYTIC"), ("user_explicit" if s.poisson_solver else "auto")
    if s.poisson_solver is not None:
        solver, origin = s.poisson_solver, "user_explicit"
    else:
        solver = "PERIODIC" if periodic == "XYZ" else "WAVELET" if periodic == "NONE" else "ANALYTIC"
        origin = "auto"
    if solver == "PERIODIC" and periodic != "XYZ":
        raise KitError("POISSON_SOLVER PERIODIC requires XYZ periodicity in CP2K")
    if solver == "MT" and periodic == "XYZ":
        raise KitError("POISSON_SOLVER MT does not support full XYZ periodicity in CP2K")
    if solver == "WAVELET" and periodic in {"X", "Y", "Z"}:
        raise KitError("POISSON_SOLVER WAVELET does not support 1D periodicity (X/Y/Z) in CP2K")
    return solver, origin


def validate_poisson_cell(solver, periodic, cell, positions):
    """Validate CP2K cell shape and isolated placement constraints for the effective Poisson solver."""
    warnings = []
    if solver == "WAVELET":
        if periodic == "NONE":
            if not (_is_orthorhombic_cell(cell)
                    and math.isclose(cell[0][0], cell[1][1], rel_tol=0.0, abs_tol=1e-6)
                    and math.isclose(cell[1][1], cell[2][2], rel_tol=0.0, abs_tol=1e-6)):
                raise KitError(
                    "POISSON_SOLVER WAVELET with PERIODIC NONE requires a cubic orthorhombic cell (A = B = C); "
                    "use a cubic --cell L L L, omit --cell to build a centered cubic box automatically, "
                    "or select --poisson-solver MT"
                )
            side = cell[0][0]
            if any(pos[j] <= 0.0 or pos[j] >= side for pos in positions for j in range(3)):
                raise KitError(
                    "POISSON_SOLVER WAVELET with PERIODIC NONE requires all atoms strictly inside [0, L] "
                    "(atoms on or outside cell faces cause wrong WAVELET energies); center coordinates in the cubic box, "
                    "omit --cell to build a centered cubic box automatically, or select --poisson-solver MT"
                )
            min_margin = min(min(pos[j], side - pos[j]) for pos in positions for j in range(3))
            if min_margin < WAVELET_MIN_FACE_MARGIN_ANGSTROM:
                raise KitError(
                    f"POISSON_SOLVER WAVELET with PERIODIC NONE requires at least {WAVELET_MIN_FACE_MARGIN_ANGSTROM:g} "
                    "angstrom clearance from every cell face (minimum observed clearance: "
                    f"{min_margin:.3f} angstrom); center coordinates in a larger cubic box, "
                    "omit --cell with sufficient --vacuum, or select --poisson-solver MT"
                )
            if min_margin < WAVELET_RECOMMENDED_FACE_MARGIN_ANGSTROM:
                warnings.append(
                    f"WAVELET minimum atomic clearance to a cell face is {min_margin:.2f} angstrom (< 3.0 angstrom); "
                    "electronic density tails may touch cell boundaries and degrade WAVELET accuracy."
                )
        elif periodic in {"XY", "XZ", "YZ"} and not _is_orthorhombic_cell(cell):
            raise KitError("POISSON_SOLVER WAVELET with 2D periodicity requires an axis-aligned orthorhombic cell")
    elif solver == "MT":
        if not _is_orthorhombic_cell(cell):
            raise KitError("POISSON_SOLVER MT requires an axis-aligned orthorhombic cell")
    return warnings


def resolve_geometry(structure, s, *, poisson_solver=None):
    """Shared angstrom geometry/PBC resolution, without changing the physical model."""
    periodic = resolve_periodicity(structure, s)
    if s.run_type == "CELL_OPT" and periodic != "XYZ":
        raise KitError("CELL_OPT currently requires full XYZ periodicity")
    positions = [row.copy() for row in structure.positions]
    cell = structure.cell
    translated = False
    if s.cell is not None:
        if len(s.cell) != 3:
            raise KitError("cell requires three lengths in angstrom")
        for value in s.cell:
            positive(value, "cell length")
        cell = [[s.cell[0], 0.0, 0.0], [0.0, s.cell[1], 0.0], [0.0, 0.0, s.cell[2]]]
    if cell is None:
        if periodic != "NONE":
            raise KitError("Periodic calculations require a source cell or explicit --cell A B C")
        lower = [min(row[j] for row in positions) for j in range(3)]
        upper = [max(row[j] for row in positions) for j in range(3)]
        if poisson_solver == "WAVELET":
            side = max(upper[j] - lower[j] + 2 * s.vacuum for j in range(3))
            cell = [[side, 0.0, 0.0], [0.0, side, 0.0], [0.0, 0.0, side]]
            center = [(lower[j] + upper[j]) / 2.0 for j in range(3)]
            positions = [[row[j] - center[j] + side / 2.0 for j in range(3)] for row in positions]
        else:
            lengths = [upper[j] - lower[j] + 2 * s.vacuum for j in range(3)]
            cell = [[lengths[0], 0.0, 0.0], [0.0, lengths[1], 0.0], [0.0, 0.0, lengths[2]]]
            positions = [[row[j] - lower[j] + s.vacuum for j in range(3)] for row in positions]
        translated = True
    if len(cell) != 3 or any(len(row) != 3 or not all(math.isfinite(v) for v in row) for row in cell):
        raise KitError("Cell must contain three finite angstrom vectors")
    check_cell(cell)
    if s.run_type == "CELL_OPT" and any(cell[i][j] != 0.0 for i, j in ((0, 1), (0, 2), (1, 2))):
        raise KitError("CELL_OPT requires a lower-triangular cell: A along X, B in the XY plane")
    # Manifest must describe the geometry in the generated text, not the
    # unrounded values. Original coordinates/cell remain in source_structure.
    cell = [[geometry_number(v) for v in row] for row in cell]
    positions = [[geometry_number(v) for v in row] for row in positions]
    check_cell(cell)  # Rounding must not turn a valid tiny cell into a singular one.
    return periodic, positions, cell, translated


def motion_lines(s, fixed_atoms):
    """Shared optimization/constraint output; no execution or source inheritance."""
    def num(value):
        return format(value, '.17g')
    lines = []
    if s.run_type in {"GEO_OPT", "CELL_OPT"}:
        lines += ["&MOTION", f"  &{s.run_type}", f"    OPTIMIZER {s.optimizer}", f"    MAX_ITER {s.max_iter}",
                  "    MAX_DR 3E-3", "    RMS_DR 1.5E-3", "    MAX_FORCE 4.5E-4", "    RMS_FORCE 3E-4"]
        if s.run_type == "GEO_OPT":
            lines.append("    TYPE MINIMIZATION")
        else:
            lines += [f"    EXTERNAL_PRESSURE [bar] {num(s.pressure)}", "    PRESSURE_TOLERANCE [bar] 100"]
        if s.optimizer in {'BFGS', 'LBFGS'}:
            lines += [f"    &{s.optimizer}", f"      TRUST_RADIUS [angstrom] {s.trust_radius}", f"    &END {s.optimizer}"]
        lines.append(f"  &END {s.run_type}")
        if fixed_atoms:
            lines += ["  &CONSTRAINT", "    &FIXED_ATOMS",
                      "      COMPONENTS_TO_FIX XYZ"]
            lines += ["      LIST "+" ".join(map(str, fixed_atoms[i:i+20])) for i in range(0, len(fixed_atoms), 20)]
            lines += ["    &END FIXED_ATOMS", "  &END CONSTRAINT"]
        lines += ["  &PRINT", "    &TRAJECTORY",
                  f"      FORMAT {s.trajectory_format}", "    &END TRAJECTORY",
                  *render_motion_print_restart_lines(s.motion_restart_write, s.motion_restart_backup_copies),
                  "  &END PRINT", "&END MOTION"]
    elif s.run_type == vibration.TASK and fixed_atoms:
        lines += ["&MOTION", "  &CONSTRAINT", "    &FIXED_ATOMS",
                  "      COMPONENTS_TO_FIX XYZ"]
        lines += ["      LIST "+" ".join(map(str, fixed_atoms[i:i+20])) for i in range(0, len(fixed_atoms), 20)]
        lines += ["    &END FIXED_ATOMS", "  &END CONSTRAINT", "&END MOTION"]
    return lines


@dataclass(frozen=True)
class PlannedOutputFile:
    """One deterministic output artifact computed from a validated plan."""

    path: Path
    kind: str
    content: str
    sha256: str
    size_bytes: int


@dataclass(frozen=True)
class DFTInputPlan:
    """Read-only validated DFT generation plan; no text or manifest built yet."""

    structure: Structure
    settings: InputSettings
    effective_structure: Structure
    periodic: str
    positions: tuple[tuple[float, float, float], ...]
    cell: tuple[tuple[float, float, float], ...]
    translated: bool
    atom_labels: tuple[str, ...]
    kinds: dict[str, dict]
    hubbard: tuple[tuple[str, int, float], ...]
    magnetism: tuple[tuple[str, float], ...] | None
    uks: bool
    all_electron: bool
    qs_method: str
    method_profile: object
    element_records: dict[str, dict]
    gapw: dict | None
    ot_algorithm: str | None
    ngrids: int | None
    common_ngrids_locked: bool
    electrons: int
    eps_scf: float
    effective_qs_eps: float
    scf_config: ScfConfig
    restart_config: RestartConfig
    population_config: PopulationConfig
    electronic_structure_config: ElectronicStructureConfig
    surface_config: SurfaceConfig
    electrochem_config: ElectrochemConfig
    solver: str
    solver_origin: str
    optimizing: bool
    fixed_atoms: tuple[int, ...]
    vib: dict | None
    density_enabled: bool
    stride: tuple[int, int, int]
    density_each: dict[str, int]
    extra_cubes: dict
    admm: dict | None
    hfx: dict | None
    nonlocal_xc: dict
    basis_files: tuple[str, ...]
    files: dict[str, str]
    emitted_basis_files: tuple[str, ...]
    emitted_potential: str
    data_sources: dict[str, dict]
    data_checked: bool
    restart_filename: str
    explicit_forces: bool
    warnings: tuple[str, ...]

    @property
    def kind(self) -> str:
        return 'dft'


def prepare_dft_input(structure: Structure, settings: InputSettings, *, _common_ngrids=None,
                      _portable_data_names: bool = False) -> DFTInputPlan:
    """Validate and resolve a bounded DFT input plan without rendering text or manifest."""
    if _common_ngrids not in (None, 5):
        raise KitError("Invalid internal common-grid lock")
    if type(settings.write_json) is not bool:
        raise KitError('write_json must be Boolean')
    try:
        functional = parse_functional(settings.functional)
    except ValueError as exc:
        raise KitError(str(exc)) from exc
    project = settings.project
    if project is None:
        if not structure.source.get('path'):
            raise KitError("Automatic project name requires a source path; specify project explicitly")
        project = Path(structure.source['path']).stem
    s = replace(settings, functional=functional,
                basis=basis_option(settings.basis).id,
                aux_basis=auxiliary_option(settings.aux_basis).id,
                project=project,
                max_scf=settings.max_scf if settings.max_scf is not None else (25 if settings.scf == 'ot' else 128),
                added_mos=settings.added_mos if settings.added_mos is not None else
                (max(30, (len(structure.symbols)+1)//2) if settings.scf == 'diag' and smearing_requested(settings) else 0))
    validate_admm(s)
    validate_ri_hfx(s)
    if s.multiplicity is None:
        s = replace(s, multiplicity=automatic_multiplicity(structure, s))
    if s.cp2k_version not in CP2K_VERSIONS:
        raise KitError("CP2K target version must be one of the checked 2024.1–2026.2 profiles")
    if not isinstance(s.project, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", s.project):
        raise KitError("Project must be a safe name (letters, digits, _, ., -); no paths or directives")
    for value, choices, name in ((s.run_type, RUN_TYPES, "run type"), (s.functional, FUNCTIONALS, "functional"),
                                 (s.dispersion, ("none", "d3", "d3bj"), "dispersion"),
                                 (s.gapw_profile, GAPW_PROFILES, "GAPW profile"),
                                 (s.trajectory_format, TRAJECTORY_FORMATS, "trajectory format"),
                                 (s.ot_algorithm, (None, "IRAC", "STRICT"), "OT algorithm"),
                                 (s.scf, ("ot", "diag"), "SCF"), (s.optimizer, ("BFGS", "LBFGS", "CG"), "optimizer")):
        if value not in choices:
            raise KitError(f"Unsupported {name}: {value}")
    for value, name, minimum in ((s.charge, "charge", None), (s.multiplicity, "multiplicity", 1),
                                 (s.max_scf, "max_scf", 1), (s.max_outer_scf, "max_outer_scf", 1),
                                 (s.max_iter, "max_iter", 1),
                                 (s.added_mos, "added_mos", 0)):
        if type(value) is not int or (minimum is not None and value < minimum):
            raise KitError(f"Invalid integer {name}: {value}")
    for value, name in ((s.cutoff, "cutoff"), (s.rel_cutoff, "rel_cutoff"), (s.vacuum, "vacuum")):
        positive(value, name)
    if type(s.trust_radius) not in (int, float):
        raise KitError('trust_radius must be a finite positive number in angstrom')
    try:
        trust_radius = float(s.trust_radius)
    except OverflowError as exc:
        raise KitError('trust_radius must be a finite positive number in angstrom') from exc
    positive(trust_radius, 'trust_radius [angstrom]')
    s = replace(s, trust_radius=trust_radius)
    optimizing = s.run_type in {'GEO_OPT', 'CELL_OPT'}
    if optimizing and s.trajectory_format == 'EXTXYZ' and s.cp2k_version != '2026.2':
        raise KitError('EXTXYZ trajectory output is keyword-checked only for target CP2K 2026.2')
    if not math.isfinite(s.pressure):
        raise KitError("Pressure must be finite (bar)")
    eps = s.eps_scf if s.eps_scf is not None else (vibration.DEFAULT_EPS_SCF if s.run_type == vibration.TASK else 1e-6)
    positive(eps, "eps_scf")
    uks = s.multiplicity > 1 or s.magnetism is not None
    density_enabled = s.electron_density or s.spin_density
    if s.spin_density and not uks:
        raise KitError("Spin density requires UKS; select multiplicity > 1 or explicit magnetism/UKS")
    if s.cube_stride is not None:
        if len(s.cube_stride) != 3 or any(type(v) is not int or v < 1 for v in s.cube_stride):
            raise KitError("cube_stride requires three positive integers")
        if not (density_enabled or s.hartree_potential or s.work_function or s.mo_cubes):
            raise KitError("cube_stride requires --electron-density, --spin-density, --hartree-potential, --work-function or --mo-cubes")
    stride = s.cube_stride if s.cube_stride is not None else (1, 1, 1)
    density_each = dict(PRINT_EACH)
    if len(s.kpoints) != 3 or any(type(v) is not int or v < 1 for v in s.kpoints):
        raise KitError("kpoints requires three positive integers")
    if not structure.symbols or len(structure.symbols) != len(structure.positions):
        raise KitError("Structure must have matching, nonempty atoms and positions")
    if any(len(row) != 3 or not all(math.isfinite(v) for v in row) for row in structure.positions):
        raise KitError("Coordinates must have three finite angstrom values per atom")
    selection, fixed_atoms = resolve_fixed_atoms(s.fixed_atoms, len(structure.symbols), optimizing, s.cp2k_version)
    s = replace(s, fixed_atoms=selection)
    elements = sorted(set(structure.symbols))
    all_electron, electron_counts = electron_model(s, elements, VALENCE)
    qs_method = 'GAPW' if all_electron else 'GPW'
    hubbard, magnetism = validate_requests(s.dft_plus_u, s.magnetism, structure.symbols, electron_counts)
    s = replace(s, dft_plus_u=hubbard, magnetism=magnetism)
    if (hubbard or magnetism is not None) and s.cp2k_version != '2026.2':
        raise KitError('DFT+U and explicit magnetic settings are currently keyword-checked only for CP2K 2026.2')
    atom_labels, kind_specs = atomic_kinds(structure.symbols, magnetism)
    method_profile, basis_overrides, element_records, method_warnings = resolve_method(s, elements, electron_counts, kind_specs)
    s = replace(s, basis_overrides=basis_overrides)
    validate_hfx_controls(s, method_profile)
    gapw = resolve_gapw(s, element_records) if all_electron else None
    ot_algorithm = (gapw['ot_algorithm'] if gapw else (s.ot_algorithm or 'STRICT')) if s.scf == 'ot' else None
    ngrids = _common_ngrids if _common_ngrids is not None else resolve_ngrids(element_records)
    electrons = sum(electron_counts[symbol] for symbol in structure.symbols) - s.charge
    unpaired = s.multiplicity - 1
    if electrons <= 0 or unpaired > electrons or (electrons - unpaired) % 2:
        model = 'all-electron electrons' if all_electron else 'explicit valence electrons'
        raise KitError(f"Charge/multiplicity inconsistent with {electrons} {model}")
    extra_cubes, cube_warnings = resolve_extra_cubes(s, all_electron=all_electron,
                                                    electrons=electrons, uks=uks, stride=stride)
    periodic_preview = resolve_periodicity(structure, s)
    solver, solver_origin = resolve_poisson_solver(s, periodic_preview)
    periodic, positions, cell, translated = resolve_geometry(structure, s, poisson_solver=solver)
    raw_surface = validate_surface_raw(s)
    slab_shift = None
    if raw_surface.center_mode.startswith("slab-"):
        positions, slab_shift = apply_slab_centering(positions, cell, center_mode=raw_surface.center_mode, periodic=periodic)
        positions = [[geometry_number(v) for v in row] for row in positions]
        translated = True
    constraints_active = optimizing or (s.run_type == vibration.TASK and periodic == 'XYZ')
    if constraints_active and not optimizing:
        selection, fixed_atoms = resolve_fixed_atoms(s.fixed_atoms, len(structure.symbols), True, s.cp2k_version)
        s = replace(s, fixed_atoms=selection)
    vib = vibration.resolve(s, periodic=periodic, all_electron=all_electron,
                            elements=elements, cell=cell, positions=positions, fixed_atoms=fixed_atoms)
    poisson_warnings = [] if vib else validate_poisson_cell(solver, periodic, cell, positions)
    if s.kpoints != (1, 1, 1) and (periodic != "XYZ" or s.scf != "diag"):
        raise KitError("Non-Gamma kpoints require XYZ periodicity and diagonalization (--scf diag)")
    if s.scf == "ot" and s.added_mos != 0:
        raise KitError("OT does not support added_mos; use diagonalization or --added-mos 0")
    scf_config = resolve_scf_config(s, vib_eps_default=vibration.EPS_DEFAULT if vib else None)
    effective_qs_eps = scf_config.eps_default
    restart_filename = s.project+'-RESTART'+('.wfn' if s.kpoints == (1, 1, 1) else '.kp')
    restart_config = resolve_restart_config(s, default_restart_filename=restart_filename, optimizing=optimizing)
    population_config, population_warnings = resolve_population_config(s)
    electronic_structure_config, electronic_warnings = resolve_electronic_structure_config(
        s, natoms=len(structure.symbols), periodic=periodic, all_electron=all_electron
    )
    if electronic_structure_config.dos.ldos_selection != s.ldos_atoms:
        s = replace(s, ldos_atoms=electronic_structure_config.dos.ldos_selection)
    surface_config, surface_warnings = resolve_surface_config(
        s, periodic=periodic, solver=solver, cell=cell, all_electron=all_electron, slab_shift=slab_shift
    )
    electrochem_config, electrochem_warnings = resolve_electrochem_config(
        s, periodic=periodic, solver=solver, cell=cell, all_electron=all_electron,
        scf_config=scf_config, surface_dipole_correction=surface_config.surface_dipole_correction,
    )
    if vib:
        solver = vib['poisson_solver']
        solver_origin = vib['poisson_solver_origin']
    warnings = ["Generated template is not CP2K-runtime validated; converge basis, cutoff and kpoints for the target property.",
                "Only geometry/cell/PBC are read from the source; charge, spin, method and per-kind settings are NOT inherited."]
    warnings.extend(method_warnings)
    warnings.extend(cube_warnings)
    warnings.extend(poisson_warnings)
    warnings.extend(scf_config.warnings)
    if vib:
        warnings.extend(vibration.PERIODIC_WARNINGS if vib['scope'] == 'periodic_partial_hessian' else vibration.WARNINGS)
        if uks:
            warnings.append(vibration.UKS_WARNING)
        if s.scf == 'diag' and scf_config.smearing is not None:
            warnings.append(vibration.SMEARING_WARNING)
    warnings.extend(restart_config.warnings)
    warnings.extend(population_warnings)
    warnings.extend(electronic_warnings)
    warnings.extend(surface_warnings)
    warnings.extend(electrochem_warnings)
    if s.fixed_atoms != 'off' and not constraints_active:
        warnings.append('Fixed-atom selection is retained but inactive outside GEO_OPT/CELL_OPT and periodic partial-Hessian VIBRATIONAL_ANALYSIS.')
    if fixed_atoms and s.run_type == 'CELL_OPT':
        warnings.append('FIXED_ATOMS constrains fractional XYZ coordinates, not absolute Cartesian positions; fixed atoms can move with a changing cell.')
    if fixed_atoms and len(fixed_atoms) == len(structure.symbols):
        warnings.append('All atoms are fixed; no internal atomic degrees of freedom remain. This is not evidence of optimized geometry.')
    if optimizing:
        if s.trajectory_format == 'XYZ' and periodic != 'NONE':
            warnings.append('XYZ trajectories do not retain changing cell vectors; choose EXTXYZ or PDB when cell information is needed. PDB has limited coordinate precision.')
    if gapw:
        summary = '; '.join(f"{item['setting']}={item['value']}" for item in gapw['automatic_settings'])
        warnings.append(f"All-electron setup {gapw['profile']} v{gapw['profile_version']}: {summary}. "
                        'Charge/spin, functional, dispersion, cutoff/rel_cutoff and periodicity are preserved; numerical convergence is unverified.')
    if not all_electron and any('-SR-' not in record['basis'] for record in element_records.values()):
        warnings.append('Non-SR MOLOPT functions may increase cost/overlap ill-conditioning; converge basis and grid independently. Increasing CUTOFF does not complete the Gaussian basis.')
    if periodic == "NONE" and solver == 'WAVELET':
        warnings.append("WAVELET requires electronic density to vanish at cell faces; verify box size and molecular placement.")
    elif solver == 'MT' and not vib:
        warnings.append("POISSON_SOLVER MT requires non-periodic box lengths exceeding twice the electronic-density extent; verify vacuum and box size convergence.")
    elif solver == 'ANALYTIC':
        warnings.append("Low-dimensional ANALYTIC Poisson solver converges slowly; check vacuum and electrostatic convergence.")
    if s.scf == "ot":
        warnings.append("OT without smearing is intended for gapped systems, not metals.")
    if s.scf == 'diag' and scf_config.smearing is not None and settings.added_mos is None:
        warnings.append("Automatic ADDED_MOS = max(30, NINT(atom_count/2)) follows Multiwfn's smearing heuristic (usually for 300 K); verify enough unoccupied states for this system/temperature.")
    if structure.source.get('selective_dynamics') and any('F' in flags for flags in structure.source['selective_dynamics']):
        warnings.append("POSCAR selective-dynamics constraints are recorded in source metadata but NOT inherited in this new CP2K input.")
    if density_enabled:
        warnings.append("GPW/GTH cube contains pseudopotential valence electron density, not all-electron/core density; stride and grid need convergence checks.")
        if uks:
            warnings.append("CP2K E_DENSITY_CUBE prints both electron and alpha-minus-beta spin densities for UKS; these cannot be independently suppressed here.")
        if s.run_type in {"GEO_OPT", "CELL_OPT"}:
            warnings.append("ADD_LAST prints the last identified optimization step, not proof of convergence; verify output and use a final fixed-geometry ENERGY calculation for comparable fragment grids.")
    if hubbard:
        warnings.append('DFT+U uses explicit Ueff=U-J [eV] with MULLIKEN projectors; justify U, orbital L and basis for the target property. No U values are inferred.')
    if magnetism is not None:
        warnings.append('Explicit magnetism enables collinear UKS without changing total charge/multiplicity. MAGNETIZATION is only an atomic initial guess, not a fixed local moment or guaranteed magnetic state.')
        initial_sum = sum(kind_specs[label][1] or 0. for label in atom_labels)
        if magnetism and not math.isclose(initial_sum, s.multiplicity-1, abs_tol=1e-10):
            warnings.append(f'Requested initial atomic moments sum to {initial_sum:g}, while MULTIPLICITY-1 is {s.multiplicity-1}; check the intended magnetic state. Neither value is adjusted automatically.')
    admm, auxiliary, admm_warnings = resolve_admm(s, element_records, periodic=periodic)
    warnings.extend(admm_warnings)
    kinds = {}
    u_by_element = {el: (angular, energy) for el, angular, energy in hubbard}
    for label, (el, moment) in sorted(kind_specs.items()):
        kind = dict(element_records[el])
        if admm is not None:
            kind['aux_fit'] = auxiliary[el]
        if hubbard or magnetism is not None:
            kind['element'] = el
            kind['initial_magnetization'] = moment
            if el in u_by_element:
                angular, energy = u_by_element[el]
                kind['dft_plus_u'] = {'L': angular, 'U_minus_J': energy, 'unit': 'eV', 'method': 'MULLIKEN'}
        kinds[label] = kind
    data_sources = {}
    basis_files = sorted({record['basis_file'] for record in element_records.values()} |
                         {record['basis_file'] for record in auxiliary.values()})
    potentials = sorted({record['potential_file'] for record in element_records.values()})
    if len(potentials) != 1:
        raise KitError('Mixed potential source files cannot be represented by the single POTENTIAL_FILE_NAME: '
                       + ', '.join(potentials) + '. Choose one explicit, physically appropriate source; no automatic protocol replacement/merge is performed.')
    files = {'potential': potentials[0], 'dispersion': 'dftd3.dat'}
    for i, file in enumerate(basis_files):
        record = next(r for r in (*element_records.values(), *auxiliary.values()) if r['basis_file'] == file)
        if record['basis_source']:
            key = 'basis' if i == 0 else 'basis:'+Path(file).name
            if key in data_sources:
                key = 'basis:'+file  # Same basename in different explicitly selected directories.
            data_sources[key] = record['basis_source']
    potential_source = next(iter(element_records.values()))['potential_source']
    if potential_source:
        data_sources['potential'] = potential_source
    data_root = s.data_dir if s.data_dir is not None else os.environ.get('CP2K_DATA_DIR')
    if data_root is not None and s.dispersion != 'none':
        files['dispersion'] = str((Path(data_root)/'dftd3.dat').resolve())
        cp2k_long_path(files['dispersion'])
        _, data_sources['dispersion'] = read_text(files['dispersion'])
    elif s.dispersion != 'none':
        warnings.append('Dispersion data dftd3.dat have not been checked; the file is resolved by CP2K at runtime.')
    hfx, hfx_warnings = resolve_hfx(s, method_profile, periodic, cell, data_root)
    warnings.extend(hfx_warnings)
    warnings.extend(resolve_ri_hfx(s, element_records, hfx, periodic, cell, auxiliary=auxiliary))
    if hfx and hfx['truncated_gamma_source']:
        data_sources['hfx_truncated_gamma'] = hfx['truncated_gamma_source']
    nonlocal_xc = {'enabled': method_profile.nonlocal_type is not None,
                   'type': method_profile.nonlocal_type, 'kernel_file': method_profile.kernel_file,
                   'parameters': list(method_profile.nonlocal_parameters) or None,
                   'parameter_names': ['b', 'C'] if method_profile.nonlocal_parameters else None,
                   'parameter_unit': 'dimensionless' if method_profile.nonlocal_parameters else None,
                   'cutoff_Ry': None, 'cutoff_policy': 'CP2K native default; not convergence-validated',
                   'kernel_source': None, 'kernel_validation': 'not_checked', 'runtime_validated': False}
    if method_profile.nonlocal_type:
        if data_root is not None:
            kernel_path = str((Path(data_root)/method_profile.kernel_file).resolve())
            cp2k_long_path(kernel_path)
            _, source = read_text(kernel_path)
            nonlocal_xc.update(kernel_file=kernel_path, kernel_source=source,
                               kernel_validation='source_bytes_only')
            data_sources['xc_kernel'] = source
        else:
            warnings.append(f'Nonlocal kernel {method_profile.kernel_file} has not been checked; '
                            'CP2K resolves it at runtime. Supply --data-dir to record source bytes/hash.')
    data_checked = all(r['data_validation'] == 'data_checked' for r in element_records.values())
    if not data_checked:
        reason = 'actual all-electron basis/nuclear potential files' if all_electron else 'actual basis/potential files or basis q matching'
        warnings.append(f'UNVERIFIED TEMPLATE: {reason} have not all been checked. Supply --data-dir or explicit files; catalog evidence is not an installed-data or runtime validation.')
    # Only files with orbital records qualify for portable UZH aliases; an
    # auxiliary-only file must not pass all() on an empty orbital selection.
    # Resolved source paths/hashes stay in provenance.
    emitted_basis_files = sorted({
        'BASIS_MOLOPT_UZH' if not s.basis_files and
        any(r['basis_file'] == file for r in element_records.values()) and
        all(r['basis_protocol'] == 'uzh-pbe' or r['basis_id'].startswith('ae-uzh-')
            for r in element_records.values() if r['basis_file'] == file)
        else file for file in basis_files})
    emitted_potential = ('POTENTIAL_UZH' if not s.potential_files and
                         all(r['basis_protocol'] == 'uzh-pbe' for r in element_records.values())
                         else files['potential'])
    if hfx is not None or (_portable_data_names and data_root is not None):
        explicit_basis_sources = {str(Path(file).resolve()) for file in (*s.basis_files, *s.aux_basis_files)}
        emitted_basis_files = sorted({hybrid_runtime_file(file, data_root, explicit=file in explicit_basis_sources)
                                      for file in emitted_basis_files})
        emitted_potential = hybrid_runtime_file(emitted_potential, data_root, explicit=bool(s.potential_files))
        if _portable_data_names and data_root is not None:
            if s.dispersion != 'none':
                files['dispersion'] = hybrid_runtime_file(files['dispersion'], data_root, explicit=False)
            if method_profile.nonlocal_type:
                nonlocal_xc['kernel_file'] = hybrid_runtime_file(nonlocal_xc['kernel_file'], data_root, explicit=False)
        if hfx is not None and data_root is not None:
            warnings.append('Automatic hybrid data files in the selected data directory use short runtime filenames; '
                            'set CP2K_DATA_DIR to the corresponding data directory on the execution machine or stage '
                            'the same files in the run directory. Explicit file overrides retain their paths. '
                            'Absolute checked source paths/hashes remain provenance, not deployment validation.')
    for file in emitted_basis_files:
        cp2k_long_path(file)
    cp2k_long_path(emitted_potential)
    if s.dispersion != 'none':
        cp2k_long_path(files['dispersion'])
    if method_profile.nonlocal_type:
        cp2k_long_path(nonlocal_xc['kernel_file'])
    explicit_forces = hfx is not None and s.run_type == 'ENERGY_FORCE'
    effective = Structure(structure.symbols.copy(), [row.copy() for row in positions],
                          [row.copy() for row in cell], [axis in periodic for axis in "XYZ"],
                          structure.source, structure.frame)
    return DFTInputPlan(
        structure=structure,
        settings=s,
        effective_structure=effective,
        periodic=periodic,
        positions=tuple(tuple(row) for row in positions),
        cell=tuple(tuple(row) for row in cell),
        translated=translated,
        atom_labels=tuple(atom_labels),
        kinds=kinds,
        hubbard=tuple(hubbard),
        magnetism=tuple(magnetism) if magnetism is not None else None,
        uks=uks,
        all_electron=all_electron,
        qs_method=qs_method,
        method_profile=method_profile,
        element_records=element_records,
        gapw=gapw,
        ot_algorithm=ot_algorithm,
        ngrids=ngrids,
        common_ngrids_locked=_common_ngrids is not None,
        electrons=electrons,
        eps_scf=eps,
        effective_qs_eps=effective_qs_eps,
        scf_config=scf_config,
        restart_config=restart_config,
        population_config=population_config,
        electronic_structure_config=electronic_structure_config,
        surface_config=surface_config,
        electrochem_config=electrochem_config,
        solver=solver,
        solver_origin=solver_origin,
        optimizing=optimizing,
        fixed_atoms=tuple(fixed_atoms),
        vib=vib,
        density_enabled=density_enabled,
        stride=tuple(stride),
        density_each=density_each,
        extra_cubes=extra_cubes,
        admm=admm,
        hfx=hfx,
        nonlocal_xc=nonlocal_xc,
        basis_files=tuple(basis_files),
        files=files,
        emitted_basis_files=tuple(emitted_basis_files),
        emitted_potential=emitted_potential,
        data_sources=data_sources,
        data_checked=data_checked,
        restart_filename=restart_filename,
        explicit_forces=explicit_forces,
        warnings=tuple(warnings),
    )


def render_dft_input(plan: DFTInputPlan) -> str:
    """Deterministically render a validated DFT plan to CP2K input text."""
    s = plan.settings
    u_by_element = {el: (angular, energy) for el, angular, energy in plan.hubbard}
    def num(v):
        return format(v, ".17g")
    lines = ["# Generated by cp2kkit; subset developed with reference to Multiwfn cp2kmate.f90",
             "# Multiwfn references:", *("# " + citation for citation in MULTIWFN_CITATIONS),
             "&GLOBAL", f"  PROJECT {s.project}", f"  RUN_TYPE {s.run_type}", "  PRINT_LEVEL LOW", "&END GLOBAL",
             "&FORCE_EVAL", "  METHOD Quickstep"]
    if s.run_type == "CELL_OPT":
        lines.append("  STRESS_TENSOR ANALYTICAL")
    lines += ['  &DFT', *(f'    BASIS_SET_FILE_NAME {cp2k_long_path(file)}' for file in plan.emitted_basis_files),
              f'    POTENTIAL_FILE_NAME {cp2k_long_path(plan.emitted_potential)}',
              *render_wfn_restart_file_lines(plan.restart_config), f"    CHARGE {s.charge}",
              f"    MULTIPLICITY {s.multiplicity}", f"    UKS {'T' if plan.uks else 'F'}",
              *render_dft_dipole_lines(plan.surface_config), *ri_dft_lines(plan.hfx),
              "    &QS", f"      METHOD {plan.qs_method}", f"      EPS_DEFAULT {scientific_number(plan.effective_qs_eps)}",
              *(f"      {key} {scientific_number(value)}" for key, value in (plan.gapw['qs'] if plan.gapw else {}).items()), "    &END QS",
              "    &MGRID", f"      CUTOFF [Ry] {num(s.cutoff)}", f"      REL_CUTOFF [Ry] {num(s.rel_cutoff)}",
              *([f"      NGRIDS {plan.ngrids}"] if plan.ngrids is not None else []), "    &END MGRID",
              "    &POISSON", f"      PERIODIC {plan.periodic}", f"      POISSON_SOLVER {plan.solver}", "    &END POISSON",
              "    &SCF", *render_scf_guess_lines(plan.restart_config),
              f"      EPS_SCF {scientific_number(plan.eps_scf)}", f"      MAX_SCF {s.max_scf}"]
    if plan.hubbard:
        # PLUS_U_METHOD belongs in DFT, not SCF; insert before &QS.
        lines.insert(lines.index('    &QS'), '    PLUS_U_METHOD MULLIKEN')
    if s.scf == "ot":
        lines += ["      &OT", "        PRECONDITIONER FULL_ALL", "        MINIMIZER DIIS",
                  f"        ALGORITHM {plan.ot_algorithm}", "      &END OT",
                  *render_outer_scf_lines(plan.scf_config, scientific_number(plan.eps_scf))]
    else:
        added_mos = ' '.join([str(s.added_mos)] * (2 if plan.uks else 1))
        lines += [f"      ADDED_MOS {added_mos}", "      &DIAGONALIZATION", "        ALGORITHM STANDARD", "      &END DIAGONALIZATION",
                  *render_mixing_lines(plan.scf_config), *render_smearing_lines(plan.scf_config),
                  *render_scf_gce_lines(plan.electrochem_config)]
    lines += [*render_scf_print_restart_lines(plan.restart_config), '    &END SCF',
              *render_dft_sccs_pcc_lines(plan.electrochem_config), *admm_lines(plan.admm),
              '    &XC', *xc_lines(s.functional, plan.method_profile), *hf_lines(plan.hfx)]
    if s.dispersion != "none":
        lines += ["      &VDW_POTENTIAL", "        POTENTIAL_TYPE PAIR_POTENTIAL", "        &PAIR_POTENTIAL",
                  f"          TYPE {'DFTD3' if s.dispersion == 'd3' else 'DFTD3(BJ)'}",
                  f'          PARAMETER_FILE_NAME {cp2k_long_path(plan.files["dispersion"])}', f"          REFERENCE_FUNCTIONAL {plan.method_profile.dispersion_reference or s.functional}",
                  "        &END PAIR_POTENTIAL", "      &END VDW_POTENTIAL"]
    if plan.method_profile.nonlocal_type:
        lines += ["      &VDW_POTENTIAL", "        POTENTIAL_TYPE NON_LOCAL", "        &NON_LOCAL",
                  f"          TYPE {plan.method_profile.nonlocal_type}",
                  f"          KERNEL_FILE_NAME {cp2k_long_path(plan.nonlocal_xc['kernel_file'])}"]
        if plan.method_profile.nonlocal_parameters:
            lines.append("          PARAMETERS "+ " ".join(format(v, ".12g") for v in plan.method_profile.nonlocal_parameters))
        lines += ["        &END NON_LOCAL", "      &END VDW_POTENTIAL"]
    lines += ["    &END XC"]
    if s.kpoints != (1, 1, 1):
        lines += ["    &KPOINTS", "      SCHEME MONKHORST-PACK " + " ".join(map(str, s.kpoints)), "    &END KPOINTS"]
    if (plan.density_enabled or s.hartree_potential or s.work_function or s.mo_cubes
            or plan.population_config.any_enabled or plan.electronic_structure_config.any_enabled):
        lines += ["    &PRINT"]
        if plan.density_enabled:
            lines += ["      &E_DENSITY_CUBE ON",
                      "        STRIDE " + " ".join(map(str, plan.stride)),
                      "        APPEND F", "        ADD_LAST NUMERIC", "        &EACH"]
            lines += [f"          {key} {value}" for key, value in plan.density_each.items()]
            lines += ["        &END EACH", "      &END E_DENSITY_CUBE"]
        lines += extra_cube_lines(plan.extra_cubes)
        lines += render_population_lines(plan.population_config)
        lines += render_electronic_structure_lines(plan.electronic_structure_config)
        lines += ["    &END PRINT"]
    lines += ["  &END DFT", "  &SUBSYS", "    &CELL"]
    lines += [f"      {axis}" + "".join(f" {v:14.8f}" for v in row) for axis, row in zip("ABC", plan.cell)]
    lines += [f"      PERIODIC {plan.periodic}",
              "    &END CELL", *render_topology_center_lines(plan.surface_config), "    &COORD"]
    lines += [f"      {el:<8}" + "".join(f" {v:13.8f}" for v in row)
              for el, row in zip(plan.atom_labels, plan.positions)]
    lines += ["    &END COORD"]
    for label, kind in plan.kinds.items():
        el = kind.get('element', label)
        lines += [f"    &KIND {label}", f"      ELEMENT {el}", f"      BASIS_SET {kind['basis']}",
                  *([f"      BASIS_SET AUX_FIT {kind['aux_fit']['basis']}"] if plan.admm is not None else []),
                  f"      POTENTIAL {kind['potential']}",
                  *(f"      {key} {value}" for key, value in (plan.gapw['kind'] if plan.gapw else {}).items())]
        if kind.get('initial_magnetization') is not None:
            lines.append(f"      MAGNETIZATION {num(kind['initial_magnetization'])}")
        if el in u_by_element:
            angular, energy = u_by_element[el]
            lines += ['      &DFT_PLUS_U ON', f'        L {angular}',
                      f'        U_MINUS_J [eV] {num(energy)}', '      &END DFT_PLUS_U']
        lines.append('    &END KIND')
    lines += ["  &END SUBSYS"]
    if plan.explicit_forces:
        # FORCES defaults to HIGH, so GLOBAL PRINT_LEVEL LOW otherwise hides it.
        lines += ['  &PRINT', '    &FORCES ON', '      FILENAME __STD_OUT__',
                  '      FORCE_UNIT hartree/bohr', '    &END FORCES', '  &END PRINT']
    lines += ['&END FORCE_EVAL']
    lines += motion_lines(s, plan.fixed_atoms)
    lines += vibration.input_lines(plan.vib)
    return "\n".join(lines) + "\n"


def build_dft_manifest(plan: DFTInputPlan, text: str | None = None) -> dict:
    """Assemble the schema 0.1.0 manifest from a validated DFT plan."""
    if text is None:
        text = render_dft_input(plan)
    s = plan.settings
    from .menu_registry import MENU_LAYOUT_VERSION
    manifest = {"schema_version": SCHEMA_VERSION, "generator": {"name": "cp2kkit", "version": __version__,
                                                              "menu_layout_version": MENU_LAYOUT_VERSION},
                "target_software": "CP2K", "target_version": s.cp2k_version,
                "runtime_version": None, "runtime_validated": False,
                "references": {"Multiwfn": list(MULTIWFN_CITATIONS),
                               "terms_url": "http://sobereva.com/multiwfn/download.html",
                               "notice": "THIRD_PARTY_NOTICES.md"},
                "settings": asdict(s),
                'nonlocal_correlation': copy.deepcopy(plan.nonlocal_xc),
                'basis_selection': {'id': s.basis, 'number': basis_option(s.basis).number, 'registry_version': 1},
                'basis_validation': {'status': 'data_checked' if plan.data_checked else 'unverified_template',
                                     'scope': 'selected-entry structure, aliases, nuclear charges and source bytes only' if plan.all_electron
                                              else 'selected-entry structure, aliases, q and source bytes only',
                                     'runtime_validated': False, 'runnable_verified': False},
                "effective_eps_scf": plan.eps_scf, "scf_controls": scf_manifest_section(plan.scf_config),
                "poisson_solver": plan.solver,
                "poisson_solver_origin": plan.solver_origin,
                "vibrational_analysis": copy.deepcopy(plan.vib),
                "restart_template": restart_template_manifest(plan.restart_config),
                "wavefunction_output": wavefunction_output_manifest(plan.restart_config),
                "force_output": {"explicit_print": plan.explicit_forces,
                                 "section": "FORCE_EVAL/PRINT/FORCES" if plan.explicit_forces else None,
                                 "destination": "__STD_OUT__" if plan.explicit_forces else None,
                                 "unit": "hartree/bohr" if plan.explicit_forces else None,
                                 "runtime_validated": False},
                "motion_output": {"enabled": plan.optimizing,
                                  "trajectory_format": s.trajectory_format if plan.optimizing else None,
                                  "restart_enabled": plan.restart_config.motion_restart_write if plan.optimizing else None,
                                  "restart_backup_copies": (
                                      plan.restart_config.motion_restart_backup_copies
                                      if plan.optimizing and plan.restart_config.motion_restart_write
                                      else None
                                  ),
                                  "trust_radius_angstrom": s.trust_radius if plan.optimizing and s.optimizer in {'BFGS', 'LBFGS'} else None},
                "constraints": {"enabled": bool(plan.fixed_atoms), "fixed_atoms": list(plan.fixed_atoms),
                                "index_base": 1, "index_reference": "generated_structure atom order after source expansion/frame selection",
                                "components_to_fix": "XYZ" if plan.fixed_atoms else None,
                                "coordinate_space": "fractional" if plan.fixed_atoms else None,
                                "keyword_reference": dict(CONSTRAINT_REFERENCE) if plan.fixed_atoms else None,
                                "runtime_validated": False},
                "extra_cube_output": copy.deepcopy(plan.extra_cubes),
                "population_output": population_manifest_section(plan.population_config),
                "electronic_structure_output": electronic_structure_manifest_section(plan.electronic_structure_config),
                "surface_controls": surface_manifest_section(plan.surface_config),
                "electrochemistry_controls": electrochem_manifest_section(plan.electrochem_config),
                "density_output": {"enabled": bool(plan.density_enabled),
                                   "electron_density": bool(plan.density_enabled),
                                   "spin_density": bool(plan.density_enabled and plan.uks),
                                   "stride": list(plan.stride) if plan.density_enabled else None,
                                   "each": dict(plan.density_each) if plan.density_enabled else None,
                                   "add_last": "NUMERIC" if plan.density_enabled else None,
                                   "append": False, "filename_override": None,
                                   "density_meaning": None if plan.all_electron else "GPW pseudopotential valence electron density",
                                   "spin_convention": "alpha minus beta", "spatial_unit": "bohr",
                                   "scalar_unit": "e/bohr^3", "stride_unit": "grid index increment",
                                   "reference_version": "CP2K " + s.cp2k_version, "syntax_reference_checked": True,
                                   "runtime_validated": False,
                                   "source": f"https://raw.githubusercontent.com/cp2k/cp2k/v{s.cp2k_version}/src/" +
                                             ("input_cp2k_dft.F" if s.cp2k_version == "2024.1" else "input_cp2k_print_dft.F"),
                                   "definition_sha256": DENSITY_DEFINITION_HASHES[s.cp2k_version],
                                   "manual_source": None if s.cp2k_version == "2024.3" else
                                       f"https://manual.cp2k.org/cp2k-{s.cp2k_version.replace('.', '_')}-branch/CP2K_INPUT/FORCE_EVAL/DFT/PRINT/E_DENSITY_CUBE.html"},
                "units": {"coordinates": "angstrom", "cell": "angstrom", "vacuum": "angstrom",
                          "cutoff": "Ry", "rel_cutoff": "Ry", "trust_radius": "angstrom", "smearing": "K", "pressure": "bar",
                          "max_dr": "bohr", "rms_dr": "bohr", "max_force": "hartree/bohr", "rms_force": "hartree/bohr"},
                "valence_electron_count": None if plan.all_electron else plan.electrons,
                'explicit_electron_count': plan.electrons,
                'electron_count_model': 'all_electron' if plan.all_electron else 'pseudopotential_valence',
                "kinds": copy.deepcopy(plan.kinds), "data_sources": copy.deepcopy(plan.data_sources),
                "emitted_data_files": {"basis": list(plan.emitted_basis_files), "potential": plan.emitted_potential,
                                       "dispersion": plan.files['dispersion'] if s.dispersion != 'none' else None,
                                       "xc_kernel": plan.nonlocal_xc['kernel_file']},
                "source_structure": plan.structure.to_dict(), "generated_structure": plan.effective_structure.to_dict(),
                "coordinates_translated": plan.translated, "warnings": list(plan.warnings),
                "input_text": text, "input_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}
    mp = plan.method_profile
    manifest['method_profile'] = {
        'functional': s.functional, 'qs_method': plan.qs_method, 'gapw': copy.deepcopy(plan.gapw),
        'family': mp.family, 'xc_components': list(mp.components),
        'native_shortcut': None if mp.components or mp.parametrization or mp.xc_parameters else (mp.native or s.functional),
        'pbe_parametrization': mp.parametrization,
        'exact_exchange_fraction': mp.exact_exchange_fraction, 'kinetic_energy_density': mp.kinetic_energy_density,
        'generator_scope': 'GPW Gamma ENERGY/ENERGY_FORCE/GEO_OPT without +U' if mp.restricted else 'existing GPW/GAPW and task restrictions',
        'ot_algorithm': (plan.ot_algorithm or 'STRICT') if s.scf == 'ot' else None, 'ngrids': plan.ngrids,
        'ngrids_selection': 'whole-system workflow lock' if plan.common_ngrids_locked else 'effective orbital basis policy',
        'xc_backend': ('Libxc' if mp.components else 'CP2K-native + Libxc') if mp.libxc else 'CP2K-native',
        'libxc_required': mp.libxc, 'libxc_user_asserted': s.libxc_available,
        'build_verified': False, 'dispersion_reference': (mp.dispersion_reference or s.functional) if s.dispersion != 'none' else None,
        'basis_files': list(plan.basis_files), 'potential_file': plan.files['potential'],
        'catalog_reference_version': None if plan.all_electron else '2026.2',
        'catalog_sources': [dict(source) for source in (AE_SOURCES if plan.all_electron else CATALOG_SOURCES)], 'runtime_validated': False,
        'potential_approximations': [el for el, r in plan.element_records.items() if r['potential_approximation']]}
    if plan.hfx:
        manifest['method_profile']['hfx'] = copy.deepcopy(plan.hfx)
        manifest['method_profile']['hybrid_acceleration_capabilities'] = acceleration_capabilities()
        manifest['method_profile']['xc_parameters'] = [
            {'component': component, 'parameters': dict(parameters)}
            for component, parameters in mp.xc_parameters]
        manifest['method_profile']['generator_scope'] = (
            manifest['method_profile']['hybrid_acceleration_capabilities']['ri_hfx_admm_scope']
            if s.admm and s.ri_hfx else
            manifest['method_profile']['hybrid_acceleration_capabilities']['admms_scope']
            if s.admm_variant == 'ADMMS' else
            'GPW classic MOLOPT/UCL Gamma NONE/XYZ ENERGY/ENERGY_FORCE/GEO_OPT without +U or smearing')
        manifest['emitted_data_files']['hfx_truncated_gamma'] = plan.hfx['truncated_gamma_file']
    if plan.admm is not None:
        manifest['method_profile']['admm'] = copy.deepcopy(plan.admm)
    if plan.hubbard or plan.magnetism is not None:
        manifest['electronic_extensions'] = {
            'uks': plan.uks, 'atom_kinds': list(plan.atom_labels), 'atom_index_base': 1,
            'initial_magnetization_convention': 'alpha minus beta electron number; initial guess only',
            'dft_plus_u_unit': 'eV', 'plus_u_method': 'MULLIKEN' if plan.hubbard else None,
            'keyword_reference_version': '2026.2', 'runtime_validated': False,
            'references': [
                'https://manual.cp2k.org/cp2k-2026_2-branch/CP2K_INPUT/FORCE_EVAL/SUBSYS/KIND/DFT_PLUS_U.html',
                'https://manual.cp2k.org/cp2k-2026_2-branch/CP2K_INPUT/FORCE_EVAL/SUBSYS/KIND.html',
                'https://manual.cp2k.org/cp2k-2026_2-branch/CP2K_INPUT/FORCE_EVAL/DFT.html']}
    return manifest


def prepare_input(structure: Structure, settings: InputSettings, *, _common_ngrids=None,
                  _portable_data_names: bool = False):
    """Validate and resolve a read-only input plan without rendering text or writing files."""
    from .xtb import METHODS, prepare_xtb
    vibration.validate_request(settings)
    validate_cube_requests(settings)
    validate_population_raw(settings)
    validate_electronic_structure_raw(settings)
    validate_surface_raw(settings)
    validate_electrochem_raw(settings)
    if settings.method not in METHODS:
        raise KitError(f'Unsupported method: {settings.method}')
    if settings.method != 'DFT':
        return prepare_xtb(structure, settings, _portable_data_names=_portable_data_names)
    if type(settings.density_difference) is not bool:
        raise KitError("density_difference must be Boolean")
    if settings.density_difference:
        from .density_workflow import prepare_difference
        return prepare_difference(structure, settings, _portable_data_names=_portable_data_names)
    return prepare_dft_input(structure, settings, _common_ngrids=_common_ngrids,
                             _portable_data_names=_portable_data_names)


def render_input(plan) -> str:
    """Deterministically render a validated plan to primary CP2K input text."""
    if isinstance(plan, DFTInputPlan):
        return render_dft_input(plan)
    from .xtb import XTBInputPlan, render_xtb
    if isinstance(plan, XTBInputPlan):
        return render_xtb(plan)
    from .density_workflow import DensityDifferencePlan, render_difference
    if isinstance(plan, DensityDifferencePlan):
        return render_difference(plan)
    raise KitError(f'Unsupported input plan: {type(plan).__name__}')


def build_manifest(plan, text: str | None = None) -> dict:
    """Assemble the schema 0.1.0 manifest from a validated plan."""
    if isinstance(plan, DFTInputPlan):
        return build_dft_manifest(plan, text)
    from .xtb import XTBInputPlan, build_xtb_manifest
    if isinstance(plan, XTBInputPlan):
        return build_xtb_manifest(plan, text)
    from .density_workflow import DensityDifferencePlan, build_difference_manifest
    if isinstance(plan, DensityDifferencePlan):
        return build_difference_manifest(plan, text)
    raise KitError(f'Unsupported input plan: {type(plan).__name__}')


def protected_source_paths(plan) -> tuple[str, ...]:
    """Return deduplicated protected source and data paths referenced by a plan."""
    from .density_workflow import DensityDifferencePlan
    if isinstance(plan, DensityDifferencePlan):
        subplans = (plan.whole, plan.fragment_a, plan.fragment_b)
    else:
        subplans = (plan,)
    paths = []
    seen = set()
    for subplan in subplans:
        sources = (subplan.structure.source, *subplan.data_sources.values())
        for source in sources:
            if isinstance(source, dict) and source.get('path'):
                raw = source['path']
                if raw not in seen:
                    seen.add(raw)
                    paths.append(raw)
    return tuple(paths)


def plan_output_files(plan, output, *, text: str | None = None, manifest: dict | None = None,
                      recorded_output_paths=None):
    """Build deterministic planned output files for a validated plan without touching disk."""
    from .density_workflow import DensityDifferencePlan, plan_difference_outputs
    if isinstance(plan, DensityDifferencePlan):
        return plan_difference_outputs(plan, output, manifest=manifest,
                                       recorded_output_paths=recorded_output_paths)
    output = Path(output)
    if text is None:
        text = render_input(plan)
    if manifest is None:
        manifest = build_manifest(plan, text)
    entries = [(output, 'cp2k_input', text)]
    if plan.settings.write_json:
        entries.append((Path(str(output) + '.json'), 'manifest_json', json_text(manifest)))
    planned = tuple(
        PlannedOutputFile(
            path=path,
            kind=kind,
            content=content,
            sha256=hashlib.sha256(content.encode('utf-8')).hexdigest(),
            size_bytes=len(content.encode('utf-8')),
        )
        for path, kind, content in entries
    )
    return planned, manifest


def generate_input(structure: Structure, settings: InputSettings, *, _common_ngrids=None):
    """Return complete input/manifest; optional workflow includes fragment manifests."""
    from .xtb import METHODS
    vibration.validate_request(settings)
    validate_cube_requests(settings)
    validate_population_raw(settings)
    validate_electronic_structure_raw(settings)
    validate_surface_raw(settings)
    validate_electrochem_raw(settings)
    if settings.method not in METHODS:
        raise KitError(f'Unsupported method: {settings.method}')
    if settings.method == 'DFT':
        if type(settings.density_difference) is not bool:
            raise KitError("density_difference must be Boolean")
        if settings.density_difference:
            from .density_workflow import generate_difference
            return generate_difference(structure, settings)
    plan = prepare_input(structure, settings, _common_ngrids=_common_ngrids)
    text = render_input(plan)
    return text, build_manifest(plan, text)


_DEFAULT_GENERATE_INPUT = generate_input


def publish_input(plan, output, *, text: str | None = None, manifest: dict | None = None):
    """Stage and publish a validated plan using cp2kkit's protected writer policy."""
    from .density_workflow import DensityDifferencePlan, publish_difference
    if isinstance(plan, DensityDifferencePlan):
        return publish_difference(plan, output, manifest=manifest)
    if text is None:
        text = render_input(plan)
    output = Path(output)
    sidecar = Path(str(output)+".json") if plan.settings.write_json else None
    if sidecar is not None and manifest is None:
        manifest = build_manifest(plan, text)
    if output.is_symlink():
        raise OutputExists(f'Refusing to overwrite a symbolic link: {output}')
    for raw_path in protected_source_paths(plan):
        path = Path(raw_path)
        if (output.resolve() == path.resolve()
                or output.exists() and path.exists() and output.samefile(path)):
            raise KitError(f'Refusing to replace a source/data file: {output}')

    def replaceable():
        if not os.path.lexists(output):
            return False
        mode = output.lstat().st_mode
        if output.suffix.lower() != '.inp' or not stat.S_ISREG(mode):
            raise OutputExists(f'Refusing to overwrite non-.inp or non-regular target: {output}')
        return True

    replaceable()
    warnings = list(manifest['warnings'] if manifest is not None else plan.warnings)
    if sidecar is None and os.path.lexists(Path(str(output)+'.json')):
        warnings.append('Existing JSON sidecar was not updated or deleted; it may describe an earlier input.')
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', newline='',
                                         dir=output.parent, prefix=f'.{output.name}.',
                                         suffix='.tmp', delete=False) as inp:
            temporary = Path(inp.name)
            inp.write(text)
            inp.flush()
            os.fsync(inp.fileno())
        with ExitStack() as stack:
            if sidecar is not None:
                log = stack.enter_context(new_file(sidecar))
                log.write(json_text(manifest))
                log.flush()
                os.fsync(log.fileno())
                log.close()  # Finish all JSON writes before replacing input.
            if replaceable():
                os.replace(temporary, output)
            else:
                try:
                    os.link(temporary, output)  # Exclusive for new names, including non-.inp.
                except FileExistsError as exc:
                    raise OutputExists(f'Output appeared during publication; retry: {output}') from exc
                except OSError as exc:
                    translated = unsupported_hard_link_error(output, exc)
                    if translated is not None:
                        raise translated from exc
                    raise
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return output, sidecar, warnings


def write_input(structure, settings, output):
    """Stage before publication; only regular .inp targets may be replaced.

    No source/data file, symlink or non-.inp existing output is replaceable.
    Optional JSON keeps exclusive creation. A pre-publication failure leaves
    the old input intact; normal staging failures clean only our own files.
    """
    if settings.density_difference:
        from .density_workflow import write_difference
        return write_difference(structure, settings, output)
    plan = prepare_input(structure, settings)
    text = render_input(plan)
    manifest = build_manifest(plan, text) if plan.settings.write_json else None
    return publish_input(plan, output, text=text, manifest=manifest)
