"""Input-generator menu layout v1: one registry for categories and direct aliases.

Function IDs are distinct from immutable basis choices and 1-based atom indices.
Only implemented entries are registered; future numbers stay in the design document.
"""
from dataclasses import dataclass

MENU_LAYOUT_VERSION = 1
CATEGORY_NAMES = {
    100: 'Electronic state and method',
    200: 'Structure, boundary and basis',
    300: 'Numerical accuracy and SCF',
    400: 'Optimization and constraints',
    500: 'Output, restart and provenance',
    600: 'Properties and analysis inputs',
    900: 'Environment, fields and embedding',
}


@dataclass(frozen=True)
class MenuEntry:
    number: int
    field: str | None
    label: str
    aliases: tuple[int, ...] = ()
    editor: str = 'field'

    @property
    def category(self):
        return self.number // 100 * 100 if self.number >= 100 else None


ENTRIES = (
    MenuEntry(-1, 'run_type', 'Run type'),
    MenuEntry(101, 'charge', 'Total charge [e]'),
    MenuEntry(102, 'multiplicity', 'Spin multiplicity'),
    MenuEntry(103, 'magnetism', 'Magnetic initialization'),
    MenuEntry(110, 'functional', 'Functional / method', (1,), editor='method'),
    MenuEntry(111, 'dispersion', 'Dispersion', (3,)),
    MenuEntry(112, 'dft_plus_u', 'DFT+U [eV]'),
    MenuEntry(113, 'libxc_available', 'Target CP2K has Libxc (user assertion)'),
    MenuEntry(114, 'allow_pbe_potential', 'Allow GTH-PBE approximation'),
    MenuEntry(120, 'hf_eps_schwarz', 'HFX parameters', editor='hybrid'),
    MenuEntry(121, 'ri_hfx', 'RI-HFX approximation and tensor controls', editor='ri_hfx'),
    MenuEntry(122, 'admm', 'ADMM projection and purification', editor='admm'),
    MenuEntry(140, 'method', 'DFT / GFN-xTB model'),
    MenuEntry(141, 'tblite_available', 'Target CP2K has tblite (user assertion)'),
    MenuEntry(142, 'xtb_accuracy', 'tblite ACCURACY (dimensionless)'),
    MenuEntry(201, 'path', 'Load/change structure', editor='source'),
    MenuEntry(202, 'frame', 'XYZ frame', editor='source'),
    MenuEntry(210, 'cell', 'Orthorhombic cell override [angstrom]'),
    MenuEntry(211, 'periodic', 'Periodicity', (-7,)),
    MenuEntry(212, 'vacuum', 'Isolated box padding [angstrom]'),
    MenuEntry(213, 'center_coordinates', 'Coordinate centering policy', editor='centering'),
    MenuEntry(214, 'poisson_solver', 'Poisson solver'),
    MenuEntry(220, 'basis', 'Basis set', (2,)),
    MenuEntry(221, 'basis_overrides', 'Element basis overrides'),
    MenuEntry(223, 'aux_basis', 'AUX_FIT basis and explicit files'),
    MenuEntry(225, 'gapw_profile', 'All-electron automatic setup'),
    MenuEntry(230, 'data_dir', 'CP2K data directory'),
    MenuEntry(231, 'basis_files', 'Explicit basis files'),
    MenuEntry(232, 'potential_files', 'Explicit potential files'),
    MenuEntry(233, 'custom_basis_file', 'Custom ORB file and alias', editor='custom_basis'),
    MenuEntry(234, 'custom_potential_file', 'Custom potential file and alias', editor='custom_potential'),
    MenuEntry(301, 'cutoff', 'CUTOFF [Ry]'),
    MenuEntry(302, 'rel_cutoff', 'REL_CUTOFF [Ry]'),
    MenuEntry(303, 'eps_scf', 'EPS_SCF'),
    MenuEntry(304, 'eps_default', 'EPS_DEFAULT'),
    MenuEntry(310, 'kpoints', 'k-points NX NY NZ', (8,)),
    MenuEntry(320, 'scf', 'SCF algorithm', (4,)),
    MenuEntry(321, 'max_scf', 'Maximum inner/diag SCF steps'),
    MenuEntry(322, 'max_outer_scf', 'Maximum outer SCF steps'),
    MenuEntry(323, 'outer_scf', 'Outer SCF enable/disable'),
    MenuEntry(324, 'ot_algorithm', 'ALGORITHM'),
    MenuEntry(330, 'mixing_method', 'Density-mixing method'),
    MenuEntry(331, 'mixing_alpha', 'Density-mixing parameters', editor='mixing'),
    MenuEntry(340, 'smearing', 'Smearing [K]', (6,), editor='smearing'),
    MenuEntry(341, 'added_mos', 'ADDED_MOS'),
    MenuEntry(401, 'optimizer', 'Optimizer', (10,)),
    MenuEntry(402, 'max_iter', 'Maximum optimization steps'),
    MenuEntry(403, 'trust_radius', 'TRUST_RADIUS [angstrom]'),
    MenuEntry(420, 'fixed_atoms', 'Fixed atoms', (9,)),
    MenuEntry(430, 'pressure', 'CELL_OPT pressure [bar]', (12,)),
    MenuEntry(501, 'write_json', 'Write provenance JSON'),
    MenuEntry(502, 'output', 'Input output path'),
    MenuEntry(503, 'project', 'PROJECT name'),
    MenuEntry(504, 'cp2k_version', 'Target CP2K version'),
    MenuEntry(510, 'trajectory_format', 'Trajectory format', (-5,)),
    MenuEntry(520, 'wfn_restart_write', 'Wavefunction restart writing'),
    MenuEntry(521, 'wfn_restart_backup_copies', 'Wavefunction restart backup copies'),
    MenuEntry(522, 'motion_restart_write', 'MOTION restart writing'),
    MenuEntry(523, 'motion_restart_backup_copies', 'MOTION restart backup copies'),
    MenuEntry(524, 'scf_guess', 'SCF_GUESS / wavefunction restart reading', editor='wfn_restart'),
    MenuEntry(550, None, 'Source/settings/validation summary', editor='review'),
    MenuEntry(601, 'electron_density', 'Cube output', (-3,), editor='cube'),
    MenuEntry(602, 'density_difference', 'Charge-density difference inputs', editor='difference'),
    MenuEntry(603, 'spin_density', 'Spin density'),
    MenuEntry(605, 'cube_stride', 'Cube stride NX NY NZ'),
    MenuEntry(607, 'mo_cubes', 'Frontier-orbital CUBEs'),
    MenuEntry(608, 'mo_nhomo', 'Occupied orbital CUBE count per spin'),
    MenuEntry(609, 'mo_nlumo', 'Virtual orbital CUBE count per spin'),
    MenuEntry(610, 'hartree_potential', 'Native Hartree potential CUBE'),
    MenuEntry(612, 'work_function', 'Work-function slab preparation (V_HARTREE_CUBE)', editor='work_function'),
    MenuEntry(620, 'dos', 'DOS output and broadened curve (&PRINT/&DOS, &CURVE)', editor='dos'),
    MenuEntry(621, 'pdos', 'Projected DOS / LDOS (&DOS/&PDOS, &LDOS)', editor='pdos'),
    MenuEntry(622, 'band_structure', 'Band-structure k-point paths (&BAND_STRUCTURE)', editor='band_structure'),
    MenuEntry(630, 'mulliken', 'Atomic population analysis (Mulliken/Lowdin/Hirshfeld/Voronoi)', editor='population'),
    MenuEntry(640, 'vibration_displacement_bohr', 'Vibrational finite-difference DX [bohr]'),
    MenuEntry(901, 'sccs', 'SCCS implicit solvation model (ANDREUSSI / SAA_ANDREUSSI)', editor='sccs'),
    MenuEntry(902, 'sccs_dielectric', 'SCCS dielectric and cavity smoothing parameters', editor='sccs_params'),
    MenuEntry(903, 'sccs_gamma', 'SCCS cavity non-electrostatic terms (GAMMA/ALPHA/BETA)', editor='sccs_cavity'),
    MenuEntry(920, 'surface_dipole_correction', 'Surface dipole correction (Bengtsson slab)', editor='surface_dipole'),
    MenuEntry(921, 'gce', 'Grand-canonical SCF (&SCF/&GCE + &PLANAR_COUNTER_CHARGE)', editor='gce'),
)
BY_NUMBER = {entry.number: entry for entry in ENTRIES}
BY_TOKEN = {str(number): entry for entry in ENTRIES for number in (entry.number, *entry.aliases)}
if len(BY_NUMBER) != len(ENTRIES) or len(BY_TOKEN) != sum(1+len(e.aliases) for e in ENTRIES):
    raise RuntimeError('Duplicate menu IDs/aliases')
if any(e.category not in CATEGORY_NAMES for e in ENTRIES if e.category is not None):
    raise RuntimeError('Unknown menu category')
