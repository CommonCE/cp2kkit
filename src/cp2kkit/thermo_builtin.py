"""Built-in pure-Python RRHO and quasi-harmonic (Grimme / Truhlar) thermochemistry.

Uses Python >=3.10 standard library only (zero external runtime dependencies)
and enforces the same CP2K reference, periodicity, smearing, and active-atom
consistency gates as the external Shermo adapter.
"""
import math
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path

from . import __version__
from .constraints import resolve_atom_indices
from .errors import AmbiguousProject, KitError
from .models import SCHEMA_VERSION
from .parser import _parse_output_lines
from .quality import quality_report
from .structure import read_xyz, read_xyz_frames_text
from .thermochemistry import (
    ATOM_COUNT_LINE,
    CP2K_KJMOL_PER_HARTREE,
    ENTROPIC_ENERGY_LINE,
    EXTRAPOLATED_ENERGY_LINE,
    SMEARING_CORRECTION_LINE,
    THERMO_MODELS,
    _check_reference_state,
    _inspect_single_point_segment,
    _select_single_point,
    resolve_masses,
)
from .vibration_results import PERIODICITY_LINE, parse_vibration, parse_vibration_text

# Exact SI 2019 / CODATA 2018 physical constants.
H_PLANCK = 6.62607015e-34          # J s
K_BOLTZMANN = 1.380649e-23         # J K^-1
C_LIGHT = 299792458.0              # m s^-1
N_AVOGADRO = 6.02214076e23         # mol^-1
R_GAS = K_BOLTZMANN * N_AVOGADRO   # 8.31446261815324 J mol^-1 K^-1
AMU_KG = 1.66053906660e-27         # kg
ANGSTROM_M = 1.0e-10               # m
ATM_PA = 101325.0                  # Pa
HARTREE_J = 4.3597447222071e-18    # J
KJMOL_PER_HARTREE = HARTREE_J * N_AVOGADRO / 1000.0  # 2625.4996394798254 kJ mol^-1
KCAL_PER_KJ = 1.0 / 4.184
CM1_TO_KELVIN = (H_PLANCK * C_LIGHT * 100.0) / K_BOLTZMANN  # 1.4387768775039337 K cm

LOW_FREQUENCY_TREATMENTS = ('harmonic', 'grimme', 'truhlar')
DEFAULT_LOW_FREQ_CUTOFF_CM_1 = 100.0
DEFAULT_GRIMME_B_AV_KG_M2 = 1.0e-44

BUILTIN_VIBRATIONAL_ONLY_WARNING = (
    'Built-in vibrational-only mode omits translational and rotational contributions (PV=0, so H=U) '
    'and includes only the supplied vibrational modes and electronic spin degeneracy. This is a '
    'selected-mode correction, not a complete adsorption free energy or periodic phonon integral.'
)
BUILTIN_VIBRATIONAL_ONLY_QH_WARNING = (
    'Quasi-harmonic low-frequency damping under vibrational-only uses a molecular cutoff/free-rotor '
    'convention that is not calibrated to a periodic surface/adsorbate coordinate set; compare '
    'against --low-frequency harmonic independently.'
)
DEFAULT_SYMMETRY_WARNING = (
    'Rotational symmetry number defaults to sigma=1 (C1). For symmetric molecules (e.g. H2O sigma=2, '
    'NH3 sigma=3, CH4 sigma=12, D_inf_h homonuclear diatomics sigma=2), pass --symmetry-number explicitly '
    'to include the -R*ln(sigma) rotational entropy term.'
)


def _positive_finite(value, name: str) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0.0:
        raise KitError(f'{name} must be finite and positive')
    return float(value)


def _symmetric_3x3_eigenvalues(matrix: list[list[float]]) -> tuple[float, float, float]:
    """Deterministic Jacobi diagonalization of a real symmetric 3x3 matrix."""
    a = [row[:] for row in matrix]
    trace = abs(a[0][0]) + abs(a[1][1]) + abs(a[2][2])
    tol = max(1e-15 * trace, 1e-30)
    for _ in range(64):
        pairs = ((0, 1), (0, 2), (1, 2))
        p, q = max(pairs, key=lambda idx: abs(a[idx[0]][idx[1]]))
        apq = a[p][q]
        if abs(apq) <= tol:
            break
        app, aqq = a[p][p], a[q][q]
        tau = (aqq - app) / (2.0 * apq)
        t = (1.0 / (tau + math.hypot(1.0, tau))) if tau >= 0.0 else (-1.0 / (-tau + math.hypot(1.0, tau)))
        c = 1.0 / math.hypot(1.0, t)
        s = t * c
        a[p][p] = app - t * apq
        a[q][q] = aqq + t * apq
        a[p][q] = a[q][p] = 0.0
        r = 3 - p - q
        arp, arq = a[r][p], a[r][q]
        a[r][p] = a[p][r] = c * arp - s * arq
        a[r][q] = a[q][r] = s * arp + c * arq
    vals = sorted(a[i][i] for i in range(3))
    clamped = [0.0 if (v < 0.0 and abs(v) <= max(1e-12 * trace, 1e-24)) else v for v in vals]
    return clamped[0], clamped[1], clamped[2]


def principal_moments_of_inertia(
    positions_angstrom: list[list[float]] | tuple[tuple[float, float, float], ...],
    masses_amu: tuple[float, ...] | list[float],
) -> dict:
    """Compute center of mass, principal moments [amu*A^2, kg*m^2], and linearity."""
    total_mass = math.fsum(masses_amu)
    if total_mass <= 0.0:
        raise KitError('Total molecular mass must be positive')
    com = [
        math.fsum(m * pos[axis] for m, pos in zip(masses_amu, positions_angstrom)) / total_mass
        for axis in range(3)
    ]
    ixx = iyy = izz = ixy = ixz = iyz = 0.0
    for m, pos in zip(masses_amu, positions_angstrom):
        x, y, z = pos[0] - com[0], pos[1] - com[1], pos[2] - com[2]
        ixx += m * (y * y + z * z)
        iyy += m * (x * x + z * z)
        izz += m * (x * x + y * y)
        ixy -= m * x * y
        ixz -= m * x * z
        iyz -= m * y * z
    i1, i2, i3 = _symmetric_3x3_eigenvalues([[ixx, ixy, ixz], [ixy, iyy, iyz], [ixz, iyz, izz]])
    if i3 <= 1e-12:
        raise KitError('Degenerate molecular geometry (all atoms coincide); cannot compute moments of inertia')
    linear = len(masses_amu) == 2 or (i1 <= 1e-4 * i3)
    factor = AMU_KG * (ANGSTROM_M ** 2)
    moments_amu = (i1, i2, i3)
    moments_si = tuple(v * factor for v in moments_amu)
    rot_temps = tuple(
        None if v <= 0.0 else (H_PLANCK ** 2) / (8.0 * math.pi ** 2 * v * K_BOLTZMANN)
        for v in moments_si
    )
    return {
        'total_mass_amu': total_mass,
        'center_of_mass_angstrom': com,
        'principal_moments_amu_angstrom2': list(moments_amu),
        'principal_moments_kg_m2': list(moments_si),
        'rotational_temperatures_k': list(rot_temps),
        'linear': linear,
    }


def _harmonic_mode_thermo(nu_cm1: float, temperature: float) -> tuple[float, float, float, float]:
    """Return (zpe_J, u_therm_J, s_J_K, cv_J_K) per mole for one positive harmonic mode."""
    theta = nu_cm1 * CM1_TO_KELVIN
    zpe = 0.5 * R_GAS * theta
    x = theta / temperature
    if x > 700.0:
        return zpe, 0.0, 0.0, 0.0
    ex = math.exp(x)
    exm1 = math.expm1(x)
    u_therm = R_GAS * theta / exm1
    s_val = R_GAS * (x / exm1 - math.log(-math.expm1(-x)))
    cv_val = R_GAS * (x * x) * ex / (exm1 * exm1)
    return zpe, u_therm, s_val, cv_val


def _grimme_free_rotor_entropy(nu_cm1: float, temperature: float, b_av_kg_m2: float) -> float:
    """Grimme (Chem. Eur. J. 2012, 18, 9955) free-rotor entropy S_R [J/(mol*K)]."""
    freq_hz = nu_cm1 * C_LIGHT * 100.0
    mu = H_PLANCK / (8.0 * (math.pi ** 2) * freq_hz)
    mu_eff = (mu * b_av_kg_m2) / (mu + b_av_kg_m2)
    arg = (8.0 * (math.pi ** 3) * mu_eff * K_BOLTZMANN * temperature) / (H_PLANCK ** 2)
    return R_GAS * (0.5 + 0.5 * math.log(arg))


def _energy_bundle(joules_per_mol: float) -> dict:
    kj = joules_per_mol / 1000.0
    return {
        'hartree': kj / KJMOL_PER_HARTREE,
        'kj_mol': kj,
        'kcal_mol': kj * KCAL_PER_KJ,
    }


def _entropy_bundle(j_per_mol_k: float) -> dict:
    return {
        'j_mol_k': j_per_mol_k,
        'cal_mol_k': j_per_mol_k * KCAL_PER_KJ,
        'hartree_k': (j_per_mol_k / 1000.0) / KJMOL_PER_HARTREE,
    }


def compute_rrho_from_modes(
    frequencies_cm_1: list[float] | tuple[float, ...],
    *,
    electronic_energy_hartree: float,
    multiplicity: int,
    thermo_model: str = 'ideal-gas',
    positions_angstrom: list[list[float]] | tuple[tuple[float, float, float], ...] | None = None,
    masses_amu: tuple[float, ...] | list[float] | None = None,
    temperature_k: float = 298.15,
    pressure_atm: float = 1.0,
    symmetry_number: int | None = None,
    low_frequency: str | None = None,
    low_frequency_cutoff_cm_1: float = DEFAULT_LOW_FREQ_CUTOFF_CM_1,
    grimme_b_av_kg_m2: float = DEFAULT_GRIMME_B_AV_KG_M2,
    scale_zpe: float = 1.0,
    scale_heat: float = 1.0,
    scale_s: float = 1.0,
    scale_cv: float = 1.0,
) -> dict:
    """Pure-stdlib statistical mechanics calculation from validated modes and reference state."""
    if thermo_model not in THERMO_MODELS:
        raise KitError('Thermal model must be ideal-gas or vibrational-only')
    if low_frequency is None:
        low_frequency = 'grimme' if thermo_model == 'ideal-gas' else 'harmonic'
    if low_frequency not in LOW_FREQUENCY_TREATMENTS:
        raise KitError(f'Low-frequency treatment must be one of {", ".join(LOW_FREQUENCY_TREATMENTS)}')
    if type(multiplicity) is not int or not 1 <= multiplicity <= 999:
        raise KitError('Multiplicity must be an explicit integer in [1, 999]')
    if not isinstance(electronic_energy_hartree, (int, float)) or not math.isfinite(electronic_energy_hartree):
        raise KitError('Electronic energy must be finite [hartree]')
    _positive_finite(temperature_k, 'Temperature [K]')
    _positive_finite(pressure_atm, 'Pressure [atm]')
    _positive_finite(low_frequency_cutoff_cm_1, 'Low-frequency cutoff [cm^-1]')
    _positive_finite(grimme_b_av_kg_m2, 'Grimme average moment of inertia B_av [kg*m^2]')
    for sc, label in ((scale_zpe, 'ZPE scale'), (scale_heat, 'Heat scale'),
                      (scale_s, 'Entropy scale'), (scale_cv, 'CV scale')):
        _positive_finite(sc, label)
    if not frequencies_cm_1:
        raise KitError('At least one positive vibrational frequency is required')
    freqs = [float(f) for f in frequencies_cm_1]
    if any(not math.isfinite(f) or f <= 0.0 for f in freqs):
        raise KitError('Built-in thermochemistry requires strictly positive finite frequencies; no modes are dropped or changed')

    warnings: list[str] = []
    inertia_info = None
    sigma = None
    sigma_origin = None
    linear = None

    if thermo_model == 'ideal-gas':
        if positions_angstrom is None or masses_amu is None:
            raise KitError('ideal-gas thermochemistry requires explicit positions_angstrom and masses_amu')
        if len(positions_angstrom) != len(masses_amu) or len(masses_amu) < 2:
            raise KitError('ideal-gas thermochemistry requires matching positions and masses for >= 2 atoms')
        if symmetry_number is None:
            sigma = 1
            sigma_origin = 'default_c1'
            warnings.append(DEFAULT_SYMMETRY_WARNING)
        else:
            if type(symmetry_number) is not int or symmetry_number < 1:
                raise KitError('Rotational symmetry number must be a positive integer')
            sigma = symmetry_number
            sigma_origin = 'explicit'
        inertia_info = principal_moments_of_inertia(positions_angstrom, masses_amu)
        linear = inertia_info['linear']
        expected_modes = 3 * len(masses_amu) - (5 if linear else 6)
        if len(freqs) != expected_modes:
            raise KitError(
                f'Mode count ({len(freqs)}) does not match expected {expected_modes} modes '
                f'for a {"linear" if linear else "nonlinear"} {len(masses_amu)}-atom molecule'
            )
        # Translational (Sackur-Tetrode)
        m_kg = inertia_info['total_mass_amu'] * AMU_KG
        p_pa = pressure_atm * ATM_PA
        q_trans = ((2.0 * math.pi * m_kg * K_BOLTZMANN * temperature_k) / (H_PLANCK ** 2)) ** 1.5 * (
            K_BOLTZMANN * temperature_k / p_pa
        )
        u_trans = 1.5 * R_GAS * temperature_k
        s_trans = R_GAS * (math.log(q_trans) + 2.5)
        cv_trans = 1.5 * R_GAS

        # Rotational
        if linear:
            i_lin_si = 0.5 * (inertia_info['principal_moments_kg_m2'][1] + inertia_info['principal_moments_kg_m2'][2])
            theta_lin = (H_PLANCK ** 2) / (8.0 * (math.pi ** 2) * i_lin_si * K_BOLTZMANN)
            q_rot = temperature_k / (sigma * theta_lin)
            u_rot = R_GAS * temperature_k
            s_rot = R_GAS * (math.log(q_rot) + 1.0)
            cv_rot = R_GAS
        else:
            t1, t2, t3 = inertia_info['rotational_temperatures_k']
            q_rot = (math.sqrt(math.pi) / sigma) * math.sqrt((temperature_k ** 3) / (t1 * t2 * t3))
            u_rot = 1.5 * R_GAS * temperature_k
            s_rot = R_GAS * (math.log(q_rot) + 1.5)
            cv_rot = 1.5 * R_GAS
        pv_term = R_GAS * temperature_k
        cp_minus_cv = R_GAS
        standard_state = 'ideal_gas_at_reported_pressure'
    else:
        if symmetry_number is not None:
            raise KitError('symmetry_number is only applicable to thermo_model="ideal-gas"')
        u_trans = s_trans = cv_trans = 0.0
        u_rot = s_rot = cv_rot = 0.0
        pv_term = 0.0
        cp_minus_cv = 0.0
        standard_state = 'vibrational_only_no_translation_rotation'
        warnings.append(BUILTIN_VIBRATIONAL_ONLY_WARNING)
        if low_frequency in {'grimme', 'truhlar'}:
            warnings.append(BUILTIN_VIBRATIONAL_ONLY_QH_WARNING)

    # Electronic spin degeneracy
    u_elec = 0.0
    s_elec = R_GAS * math.log(float(multiplicity))
    cv_elec = 0.0

    # Vibrational (RRHO + Shermo-aligned Grimme or Truhlar quasi-harmonic treatments)
    zpe_j = 0.0
    u_vib_therm_j = 0.0
    s_vib_j = 0.0
    cv_vib_j = 0.0
    damped_modes = 0
    for nu in freqs:
        z_i, _, _, _ = _harmonic_mode_thermo(nu * scale_zpe, temperature_k)

        if low_frequency == 'harmonic':
            _, ut_i, _, _ = _harmonic_mode_thermo(nu * scale_heat, temperature_k)
            _, _, s_i, _ = _harmonic_mode_thermo(nu * scale_s, temperature_k)
            _, _, _, cv_i = _harmonic_mode_thermo(nu * scale_cv, temperature_k)
        elif low_frequency == 'grimme':
            _, ut_i, _, _ = _harmonic_mode_thermo(nu * scale_heat, temperature_k)
            _, _, s_h_i, _ = _harmonic_mode_thermo(nu * scale_s, temperature_k)
            _, _, _, cv_i = _harmonic_mode_thermo(nu * scale_cv, temperature_k)
            # Match Shermo 2.6.2 (-ilowfreq 2): weight w(nu) and free-rotor S_R(nu) use
            # unscaled frequency nu while scale_s scales the harmonic oscillator term S_H.
            w = 1.0 / (1.0 + (low_frequency_cutoff_cm_1 / nu) ** 4)
            s_r = _grimme_free_rotor_entropy(nu, temperature_k, grimme_b_av_kg_m2)
            s_i = w * s_h_i + (1.0 - w) * s_r
            if nu < low_frequency_cutoff_cm_1:
                damped_modes += 1
        else:  # truhlar (Shermo 2.6.2 -ilowfreq 1 convention)
            if nu < low_frequency_cutoff_cm_1:
                _, ut_i, s_i, cv_i = _harmonic_mode_thermo(low_frequency_cutoff_cm_1, temperature_k)
                damped_modes += 1
            else:
                _, ut_i, _, _ = _harmonic_mode_thermo(nu * scale_heat, temperature_k)
                _, _, s_i, _ = _harmonic_mode_thermo(nu * scale_s, temperature_k)
                _, _, _, cv_i = _harmonic_mode_thermo(nu * scale_cv, temperature_k)

        zpe_j += z_i
        u_vib_therm_j += ut_i
        s_vib_j += s_i
        cv_vib_j += cv_i

    u_vib_total_j = zpe_j + u_vib_therm_j
    u_corr_j = u_trans + u_rot + u_vib_total_j + u_elec
    h_corr_j = u_corr_j + pv_term
    s_total_j = s_trans + s_rot + s_vib_j + s_elec
    g_corr_j = h_corr_j - temperature_k * s_total_j
    cv_total_j = cv_trans + cv_rot + cv_vib_j + cv_elec
    cp_total_j = cv_total_j + cp_minus_cv

    zpe_h = (zpe_j / 1000.0) / KJMOL_PER_HARTREE
    u_corr_h = (u_corr_j / 1000.0) / KJMOL_PER_HARTREE
    h_corr_h = (h_corr_j / 1000.0) / KJMOL_PER_HARTREE
    g_corr_h = (g_corr_j / 1000.0) / KJMOL_PER_HARTREE

    e_elec_h = float(electronic_energy_hartree)
    formula_desc = {
        'harmonic': 'Standard RRHO harmonic oscillator for ZPE, U, S, and CV',
        'grimme': (
            f'Grimme (2012) / Shermo ilowfreq=2 free-rotor entropy damping with omega0={low_frequency_cutoff_cm_1:g} cm^-1 '
            f'and B_av={grimme_b_av_kg_m2:.3e} kg*m^2 (unscaled w and S_R; scaled S_H); ZPE, U, and CV remain harmonic'
        ),
        'truhlar': (
            f'Truhlar / Shermo ilowfreq=1 raising modes < {low_frequency_cutoff_cm_1:g} cm^-1 to omega0 '
            'in U(T)-U(0), S_vib, and CV (unscaled at floor); ZPE remains unraised harmonic'
        ),
    }[low_frequency]

    return {
        'schema_version': SCHEMA_VERSION,
        'operation': 'builtin_thermochemistry',
        'backend': 'builtin',
        'parser': {'name': 'cp2kkit', 'version': __version__},
        'software': 'cp2kkit',
        'software_version': __version__,
        'thermo_model': thermo_model,
        'standard_state': standard_state,
        'temperature': {'value': float(temperature_k), 'unit': 'K'},
        'pressure': {'value': float(pressure_atm), 'unit': 'atm'},
        'rotational_symmetry_number': sigma,
        'rotational_symmetry_origin': sigma_origin,
        'linear': linear,
        'inertia': inertia_info,
        'mode_count': len(freqs),
        'damped_low_frequency_mode_count': damped_modes,
        'low_frequency_treatment': low_frequency,
        'low_frequency_cutoff': {'value': float(low_frequency_cutoff_cm_1), 'unit': 'cm^-1'}
        if low_frequency != 'harmonic' else None,
        'grimme_b_av_kg_m2': float(grimme_b_av_kg_m2) if low_frequency == 'grimme' else None,
        'low_frequency_formula': formula_desc,
        'frequency_scales': {
            'sclZPE': float(scale_zpe),
            'sclheat': float(scale_heat),
            'sclS': float(scale_s),
            'sclCV': float(scale_cv),
        },
        'electronic_energy': {'value': e_elec_h, 'unit': 'hartree'},
        'zero_point_energy': {'value': zpe_h, 'unit': 'hartree', **_energy_bundle(zpe_j)},
        'thermal_corrections': {
            'U': {'value': u_corr_h, 'unit': 'hartree', **_energy_bundle(u_corr_j)},
            'H': {'value': h_corr_h, 'unit': 'hartree', **_energy_bundle(h_corr_j)},
            'G': {'value': g_corr_h, 'unit': 'hartree', **_energy_bundle(g_corr_j)},
        },
        'corrected_totals': {
            'U': {'value': e_elec_h + u_corr_h, 'unit': 'hartree'},
            'H': {'value': e_elec_h + h_corr_h, 'unit': 'hartree'},
            'G': {'value': e_elec_h + g_corr_h, 'unit': 'hartree'},
        },
        'entropy': _entropy_bundle(s_total_j),
        'heat_capacity_cv': _entropy_bundle(cv_total_j),
        'heat_capacity_cp': _entropy_bundle(cp_total_j),
        'components': {
            'translation': {'U': _energy_bundle(u_trans), 'S': _entropy_bundle(s_trans), 'CV': _entropy_bundle(cv_trans)},
            'rotation': {'U': _energy_bundle(u_rot), 'S': _entropy_bundle(s_rot), 'CV': _entropy_bundle(cv_rot)},
            'vibration': {
                'ZPE': _energy_bundle(zpe_j),
                'U_thermal': _energy_bundle(u_vib_therm_j),
                'U': _energy_bundle(u_vib_total_j),
                'S': _entropy_bundle(s_vib_j),
                'CV': _entropy_bundle(cv_vib_j),
            },
            'electronic': {'U': _energy_bundle(u_elec), 'S': _entropy_bundle(s_elec), 'CV': _entropy_bundle(cv_elec)},
            'pv_correction': _energy_bundle(pv_term),
        },
        'warnings': warnings,
    }


def run_builtin_thermochemistry(
    output_path: str | Path,
    geometry_path: str | Path,
    *,
    frame: int,
    masses_amu=None,
    element_masses=None,
    multiplicity: int,
    temperature: float = 298.15,
    pressure: float = 1.0,
    scale: float = 1.0,
    scale_zpe: float | None = None,
    scale_heat: float | None = None,
    scale_s: float | None = None,
    scale_cv: float | None = None,
    low_frequency: str | None = None,
    low_frequency_cutoff_cm_1: float = DEFAULT_LOW_FREQ_CUTOFF_CM_1,
    grimme_b_av_kg_m2: float = DEFAULT_GRIMME_B_AV_KG_M2,
    symmetry_number: int | None = None,
    confirm_reference: bool = False,
    segment: int | None = None,
    block: int | None = None,
    expected_source_sha256: str | None = None,
    energy_output: str | Path | None = None,
    energy_segment: int | None = None,
    thermo_model: str = 'ideal-gas',
    active_atoms: str | None = None,
) -> dict:
    """Compute built-in RRHO/quasi-harmonic thermochemistry from CP2K outputs + explicit XYZ."""
    if thermo_model not in THERMO_MODELS:
        raise KitError('Thermal model must be ideal-gas or vibrational-only')
    if confirm_reference is not True:
        raise KitError('Confirm the XYZ frame, masses and multiplicity describe the CP2K references')
    if energy_segment is not None and (energy_output is None or type(energy_segment) is not int or energy_segment < 1):
        raise KitError('The single-point segment must be a positive integer and requires a single-point output file')
    if type(frame) is not int or frame < 0:
        raise KitError('Select a nonnegative zero-based XYZ frame explicitly')
    if type(multiplicity) is not int or not 1 <= multiplicity <= 999:
        raise KitError('Multiplicity must be an explicit integer in [1, 999]')
    if thermo_model == 'ideal-gas' and active_atoms not in (None, 'off'):
        raise KitError('active_atoms is supported only with thermo_model="vibrational-only"')
    if thermo_model == 'vibrational-only' and energy_output is None:
        raise KitError('vibrational-only requires an independent full-system single-point --energy-output')

    report = parse_vibration(output_path, segment=segment, block=block)
    if expected_source_sha256 is not None and report.source['sha256'] != expected_source_sha256:
        raise KitError('CP2K output changed since the report was selected; reopen the report')
    reference = report.reference_electronic_energy
    if not report.strict_passed:
        raise KitError('Thermochemistry requires a strict CP2K vibration report')
    if energy_output is None and reference is None:
        raise KitError('No unique native vibration reference energy; provide --energy-output for a separate single point')
    if report.scf_summaries['not_converged']:
        raise KitError('Cannot use a vibration segment containing SCF nonconvergence text')
    _check_reference_state(report.reference_state, multiplicity, 'Vibration segment')

    geometry = read_xyz(geometry_path, frame)
    n = len(geometry.symbols)
    xyz_periodicity = (
        ''.join(axis for axis, flag in zip('XYZ', geometry.pbc) if flag) or 'NONE'
        if geometry.pbc is not None else None
    )
    if report.periodicity is not None and xyz_periodicity is not None and report.periodicity != xyz_periodicity:
        raise KitError(
            f'Vibration segment periodicity ({report.periodicity}) conflicts with '
            f'reference XYZ periodicity ({xyz_periodicity})'
        )

    if thermo_model == 'ideal-gas':
        if report.periodicity == 'XYZ':
            raise KitError(
                'Cannot use ideal-gas thermochemistry on a periodic XYZ CP2K vibration report; '
                'select thermo_model="vibrational-only" explicitly if appropriate'
            )
        if geometry.pbc is not None and any(geometry.pbc):
            raise KitError('ideal-gas thermochemistry requires an isolated molecule, not a periodic XYZ frame')
        if list(enumerate(geometry.symbols, 1)) != report.displacement_atoms:
            raise KitError('XYZ atom indices/elements do not match the selected displacement table')
        active_indices = tuple(range(1, n + 1))
    else:
        if report.rotovibrational_vectors is not None:
            raise KitError('vibrational-only cannot use a vibration block with gas-phase rotovibrational projection')
        if not active_atoms or active_atoms == 'off':
            raise KitError('vibrational-only requires an explicit --active-atoms selection (1-based indices/ranges in full XYZ)')
        _, active_indices = resolve_atom_indices(active_atoms, n)
        if not active_indices:
            raise KitError('vibrational-only requires at least one active atom')
        expected_atoms = [(idx, geometry.symbols[idx - 1]) for idx in active_indices]
        if expected_atoms != report.displacement_atoms:
            raise KitError('Active atom indices/elements in the full XYZ frame do not match the selected displacement table')

    masses = resolve_masses(geometry.symbols, masses_amu=masses_amu, element_masses=element_masses)
    freqs = [mode.frequency.value for mode in report.modes]
    if any(f <= 0.0 for f in freqs):
        raise KitError('Thermochemistry requires strictly positive frequencies; no modes are dropped or changed')
    if thermo_model == 'vibrational-only' and len(freqs) != 3 * len(active_indices):
        raise KitError(
            f'vibrational-only partial-Hessian mode count ({len(freqs)}) must equal '
            f'3 * active_atom_count ({3 * len(active_indices)})'
        )

    if energy_output is not None:
        energy_hartree, energy_selection = _select_single_point(
            energy_output, energy_segment, multiplicity, report.reference_state['charge'],
            expected_atom_count=n, vibration_periodicity=report.periodicity,
            xyz_periodicity=xyz_periodicity, thermo_model=thermo_model,
        )
    else:
        energy_hartree = reference.value / CP2K_KJMOL_PER_HARTREE
        energy_selection = {'kind': 'cp2k_vibration_footer', 'quantity': asdict(reference)}

    result = compute_rrho_from_modes(
        freqs,
        electronic_energy_hartree=energy_hartree,
        multiplicity=multiplicity,
        thermo_model=thermo_model,
        positions_angstrom=geometry.positions if thermo_model == 'ideal-gas' else None,
        masses_amu=masses if thermo_model == 'ideal-gas' else None,
        temperature_k=temperature,
        pressure_atm=pressure,
        symmetry_number=symmetry_number,
        low_frequency=low_frequency,
        low_frequency_cutoff_cm_1=low_frequency_cutoff_cm_1,
        grimme_b_av_kg_m2=grimme_b_av_kg_m2,
        scale_zpe=scale if scale_zpe is None else scale_zpe,
        scale_heat=scale if scale_heat is None else scale_heat,
        scale_s=scale if scale_s is None else scale_s,
        scale_cv=scale if scale_cv is None else scale_cv,
    )
    result['cp2k_reference'] = {
        'source': report.source,
        'segment': report.segment,
        'block': report.block,
        'heading': asdict(report.heading),
        'reference_state': report.reference_state,
        'periodicity': report.periodicity,
        'thermo_model': thermo_model,
        'hessian_atom_scope': 'full_molecule' if thermo_model == 'ideal-gas' else 'partial_active_atoms',
        'active_atoms': list(active_indices),
        'printed_electronic_energy': asdict(reference) if reference is not None else None,
        'selected_electronic_energy': energy_selection,
        'hartree_per_printed_kj_mol': 1.0 / CP2K_KJMOL_PER_HARTREE,
        'geometry': geometry.to_dict(),
        'geometry_association': 'caller_asserted',
        'atomic_masses_amu': list(masses),
        'spin_multiplicity': multiplicity,
    }
    return result


def _select_single_point_from_text(
    text: str,
    source: dict,
    selector: int | None,
    multiplicity: int,
    vibration_charge: dict,
    *,
    expected_atom_count: int,
    vibration_periodicity: str | None,
    xyz_periodicity: str | None,
    thermo_model: str,
) -> tuple[float, dict]:
    observed: dict[int, list[tuple[int, str]]] = defaultdict(list)

    def observe_single_point(seg_id, line_no, raw_line):
        stripped = raw_line.strip()
        if not stripped or stripped[0] not in '-EeSsTtPC':
            return
        if (ENTROPIC_ENERGY_LINE.fullmatch(stripped)
                or SMEARING_CORRECTION_LINE.fullmatch(stripped)
                or EXTRAPOLATED_ENERGY_LINE.fullmatch(stripped)
                or ATOM_COUNT_LINE.fullmatch(stripped)
                or PERIODICITY_LINE.fullmatch(stripped)):
            observed[seg_id].append((line_no, raw_line))

    run, _ = _parse_output_lines(text.splitlines(), source['path'], line_observer=observe_single_point)
    run.source = dict(source)
    candidates = [(i, seg) for i, seg in enumerate(run.segments, 1)
                  if seg.run_type in {'ENERGY', 'ENERGY_FORCE'}
                  and (selector is None or i == selector)]
    if not candidates:
        raise KitError('No CP2K ENERGY or ENERGY_FORCE segment matches the single-point selection')
    if len(candidates) > 1:
        choices = ', '.join(str(i) for i, _ in candidates)
        raise AmbiguousProject(f'Multiple single-point segments; set energy_segment. Candidates: {choices}')
    i, seg = candidates[0]
    if len(seg.energies) != 1:
        raise KitError(f'Single-point segment {i} must contain exactly one parsed total energy')
    quality = quality_report(run)['segments'][i - 1]
    if not quality['energy_usable']:
        raise KitError(f'Single-point segment {i} did not pass text checks: ' + '; '.join(quality['reasons']))
    settings = seg.normalized_settings
    _check_reference_state(settings, multiplicity, f'Single-point segment {i}')
    charge = settings['charge']
    if (charge['status'] == vibration_charge['status'] == 'parsed' and
            charge['value'] != vibration_charge['value']):
        raise KitError(f'Single-point segment {i} has a different printed charge than the vibration segment')
    energy = seg.energies[0]
    (entropic, smearing_corr, extrapolated_t0, extrapolated_sigma0,
     atom_count, periodicity) = _inspect_single_point_segment(
        observed[i - 1], run.source['path'], i, energy.quantity.value
    )
    if atom_count['status'] == 'parsed' and atom_count['value'] != expected_atom_count:
        raise KitError(
            f'Single-point segment {i} reports {atom_count["value"]} total atoms, '
            f'conflicting with {expected_atom_count} atoms in the full reference XYZ frame'
        )
    if periodicity['status'] == 'parsed':
        sp_pbc = periodicity['value']
        if thermo_model == 'ideal-gas' and sp_pbc != 'NONE':
            raise KitError(f'Single-point segment {i} periodicity ({sp_pbc}) is incompatible with ideal-gas thermochemistry')
        if vibration_periodicity is not None and sp_pbc != vibration_periodicity:
            raise KitError(
                f'Single-point segment {i} periodicity ({sp_pbc}) conflicts with '
                f'vibration segment periodicity ({vibration_periodicity})'
            )
        if xyz_periodicity is not None and sp_pbc != xyz_periodicity:
            raise KitError(
                f'Single-point segment {i} periodicity ({sp_pbc}) conflicts with '
                f'reference XYZ periodicity ({xyz_periodicity})'
            )
    return energy.quantity.value, {
        'kind': 'cp2k_single_point', 'source': dict(run.source), 'segment': i, 'run_type': seg.run_type,
        'text_quality': quality['status'], 'charge': charge, 'multiplicity': settings['multiplicity'],
        'atom_count': atom_count, 'periodicity': periodicity,
        'electronic_entropic_energy': entropic, 'smearing_free_energy_correction': smearing_corr,
        'extrapolated_t0_energy': extrapolated_t0, 'extrapolated_sigma0_energy': extrapolated_sigma0,
        'geometry_association': 'caller_asserted',
    }


def run_builtin_thermochemistry_from_texts(
    vibration_text: str,
    vibration_source: dict,
    geometry_text: str,
    geometry_source: dict,
    *,
    frame: int,
    masses_amu=None,
    element_masses=None,
    multiplicity: int,
    temperature: float = 298.15,
    pressure: float = 1.0,
    scale: float = 1.0,
    low_frequency: str | None = None,
    low_frequency_cutoff_cm_1: float = DEFAULT_LOW_FREQ_CUTOFF_CM_1,
    grimme_b_av_kg_m2: float = DEFAULT_GRIMME_B_AV_KG_M2,
    symmetry_number: int | None = None,
    confirm_reference: bool = False,
    segment: int | None = None,
    block: int | None = None,
    energy_text: str | None = None,
    energy_source: dict | None = None,
    energy_segment: int | None = None,
    thermo_model: str = 'ideal-gas',
    active_atoms: str | None = None,
) -> dict:
    """In-memory variant for dir_fd-verified MCP snapshots; never opens raw filesystem paths."""
    if thermo_model not in THERMO_MODELS:
        raise KitError('Thermal model must be ideal-gas or vibrational-only')
    if confirm_reference is not True:
        raise KitError('Confirm the XYZ frame, masses and multiplicity describe the CP2K references')
    if energy_segment is not None and (energy_text is None or type(energy_segment) is not int or energy_segment < 1):
        raise KitError('The single-point segment must be a positive integer and requires energy_path')
    if type(frame) is not int or frame < 0:
        raise KitError('Select a nonnegative zero-based XYZ frame explicitly')
    if type(multiplicity) is not int or not 1 <= multiplicity <= 999:
        raise KitError('Multiplicity must be an explicit integer in [1, 999]')
    if thermo_model == 'ideal-gas' and active_atoms not in (None, 'off'):
        raise KitError('active_atoms is supported only with thermo_model="vibrational-only"')
    if thermo_model == 'vibrational-only' and energy_text is None:
        raise KitError('vibrational-only requires an independent full-system single-point energy_path')

    report = parse_vibration_text(vibration_text, dict(vibration_source), segment=segment, block=block)
    reference = report.reference_electronic_energy
    if not report.strict_passed:
        raise KitError('Thermochemistry requires a strict CP2K vibration report')
    if energy_text is None and reference is None:
        raise KitError('No unique native vibration reference energy; provide energy_path for a separate single point')
    if report.scf_summaries['not_converged']:
        raise KitError('Cannot use a vibration segment containing SCF nonconvergence text')
    _check_reference_state(report.reference_state, multiplicity, 'Vibration segment')

    frames = read_xyz_frames_text(geometry_text, dict(geometry_source))
    if frame >= len(frames):
        raise KitError(f'Requested XYZ frame {frame} out of range (found {len(frames)} frame(s))')
    geometry, _ = frames[frame]
    n = len(geometry.symbols)
    xyz_periodicity = (
        ''.join(axis for axis, flag in zip('XYZ', geometry.pbc) if flag) or 'NONE'
        if geometry.pbc is not None else None
    )
    if report.periodicity is not None and xyz_periodicity is not None and report.periodicity != xyz_periodicity:
        raise KitError(
            f'Vibration segment periodicity ({report.periodicity}) conflicts with '
            f'reference XYZ periodicity ({xyz_periodicity})'
        )
    if thermo_model == 'ideal-gas':
        if report.periodicity == 'XYZ':
            raise KitError(
                'Cannot use ideal-gas thermochemistry on a periodic XYZ CP2K vibration report; '
                'select thermo_model="vibrational-only" explicitly if appropriate'
            )
        if geometry.pbc is not None and any(geometry.pbc):
            raise KitError('ideal-gas thermochemistry requires an isolated molecule, not a periodic XYZ frame')
        if list(enumerate(geometry.symbols, 1)) != report.displacement_atoms:
            raise KitError('XYZ atom indices/elements do not match the selected displacement table')
        active_indices = tuple(range(1, n + 1))
    else:
        if report.rotovibrational_vectors is not None:
            raise KitError('vibrational-only cannot use a vibration block with gas-phase rotovibrational projection')
        if not active_atoms or active_atoms == 'off':
            raise KitError('vibrational-only requires an explicit active_atoms selection')
        _, active_indices = resolve_atom_indices(active_atoms, n)
        if not active_indices:
            raise KitError('vibrational-only requires at least one active atom')
        expected_atoms = [(idx, geometry.symbols[idx - 1]) for idx in active_indices]
        if expected_atoms != report.displacement_atoms:
            raise KitError('Active atom indices/elements in the full XYZ frame do not match the selected displacement table')

    masses = resolve_masses(geometry.symbols, masses_amu=masses_amu, element_masses=element_masses)
    freqs = [mode.frequency.value for mode in report.modes]
    if any(f <= 0.0 for f in freqs):
        raise KitError('Thermochemistry requires strictly positive frequencies; no modes are dropped or changed')
    if thermo_model == 'vibrational-only' and len(freqs) != 3 * len(active_indices):
        raise KitError(
            f'vibrational-only partial-Hessian mode count ({len(freqs)}) must equal '
            f'3 * active_atom_count ({3 * len(active_indices)})'
        )

    if energy_text is not None:
        energy_hartree, energy_selection = _select_single_point_from_text(
            energy_text, dict(energy_source or {}), energy_segment, multiplicity,
            report.reference_state['charge'],
            expected_atom_count=n, vibration_periodicity=report.periodicity,
            xyz_periodicity=xyz_periodicity, thermo_model=thermo_model,
        )
    else:
        energy_hartree = reference.value / CP2K_KJMOL_PER_HARTREE
        energy_selection = {'kind': 'cp2k_vibration_footer', 'quantity': asdict(reference)}

    result = compute_rrho_from_modes(
        freqs,
        electronic_energy_hartree=energy_hartree,
        multiplicity=multiplicity,
        thermo_model=thermo_model,
        positions_angstrom=geometry.positions if thermo_model == 'ideal-gas' else None,
        masses_amu=masses if thermo_model == 'ideal-gas' else None,
        temperature_k=temperature,
        pressure_atm=pressure,
        symmetry_number=symmetry_number,
        low_frequency=low_frequency,
        low_frequency_cutoff_cm_1=low_frequency_cutoff_cm_1,
        grimme_b_av_kg_m2=grimme_b_av_kg_m2,
        scale_zpe=scale, scale_heat=scale, scale_s=scale, scale_cv=scale,
    )
    result['cp2k_reference'] = {
        'source': dict(report.source),
        'segment': report.segment,
        'block': report.block,
        'periodicity': report.periodicity,
        'thermo_model': thermo_model,
        'hessian_atom_scope': 'full_molecule' if thermo_model == 'ideal-gas' else 'partial_active_atoms',
        'active_atoms': list(active_indices),
        'selected_electronic_energy': energy_selection,
        'geometry_source': dict(geometry_source),
        'geometry_frame': frame,
        'geometry_association': 'caller_asserted',
        'spin_multiplicity': multiplicity,
    }
    return result
