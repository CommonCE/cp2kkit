"""Bounded CP2K atomic population input controls; no execution or build probing.

Supports opt-in Mulliken, Lowdin, Hirshfeld (including SHAPE_FUNCTION,
REFERENCE_CHARGE, and SELF_CONSISTENT with explicit CP2K caveats), and LibVori
Voronoi print blocks under FORCE_EVAL/DFT/PRINT. Molecular RESP is intentionally
omitted here because CP2K RESP targets periodic/surface grid-constrained fits.
"""
from dataclasses import dataclass

from .errors import KitError

POPULATION_FIELDS = (
    'mulliken',
    'lowdin',
    'hirshfeld',
    'hirshfeld_self_consistent',
    'hirshfeld_shape_function',
    'hirshfeld_reference_charge',
    'voronoi',
    'voronoi_radii',
    'libvori_available',
)

HIRSHFELD_SHAPE_FUNCTIONS = ('GAUSSIAN', 'DENSITY')
HIRSHFELD_REFERENCE_CHARGES = ('ATOMIC', 'MULLIKEN')
VORONOI_RADII_CHOICES = ('UNITY', 'VDW', 'COVALENT')

HIRSHFELD_I_CAVEAT = (
    'CP2K HIRSHFELD/SELF_CONSISTENT scales the full atomic shape function rather than '
    'implementing the original Bultinck Hirshfeld-I pro-atom interpolation; interpret '
    'charges as CP2K self-consistent Hirshfeld charges.'
)
MOLECULAR_RESP_CAVEAT = (
    'CP2K molecular RESP is not generated automatically: CP2K RESP targets periodic/surface '
    'grid constraints and differs from standard isolated-molecule RESP workflows.'
)
PARTITIONING_CAVEAT = (
    'Atomic partial charges depend on partitioning scheme, basis set, reference density, '
    'and grid/radii conventions; Mulliken and Lowdin charges are basis-set sensitive.'
)
VORONOI_CAVEAT = (
    'VORONOI requires a CP2K binary compiled with LibVori (asserted via libvori_available, '
    'never probed), integrates total electron density without spin-channel separation, and '
    'writes frame tables to a separate *.voronoi text file alongside stdout.'
)


@dataclass(frozen=True)
class PopulationConfig:
    """Validated atomic-population print configuration for a DFT input plan."""

    mulliken: bool = False
    lowdin: bool = False
    hirshfeld: bool = False
    hirshfeld_self_consistent: bool = False
    hirshfeld_shape_function: str | None = None
    hirshfeld_reference_charge: str | None = None
    voronoi: bool = False
    voronoi_radii: str | None = None
    libvori_available: bool = False

    @property
    def any_enabled(self) -> bool:
        return self.mulliken or self.lowdin or self.hirshfeld or self.voronoi


def _require_bool(value, name: str) -> bool:
    if type(value) is not bool:
        raise KitError(f'{name} must be Boolean')
    return value


def _normalize_choice(value, choices: tuple[str, ...], name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise KitError(f'{name} must be one of {", ".join(choices)}')
    cleaned = value.strip().upper()
    if cleaned in {'', 'AUTO'}:
        return None
    if cleaned not in choices:
        raise KitError(f'Unsupported {name}: {value!r} (expected {", ".join(choices)})')
    return cleaned


def validate_population_raw(settings) -> PopulationConfig:
    """Validate raw population fields on any draft (including xTB)."""
    mulliken = _require_bool(settings.mulliken, 'mulliken')
    lowdin = _require_bool(settings.lowdin, 'lowdin')
    hirshfeld = _require_bool(settings.hirshfeld, 'hirshfeld')
    hirshfeld_sc = _require_bool(settings.hirshfeld_self_consistent, 'hirshfeld_self_consistent')
    hirshfeld_shape = _normalize_choice(
        settings.hirshfeld_shape_function, HIRSHFELD_SHAPE_FUNCTIONS, 'hirshfeld_shape_function'
    )
    hirshfeld_ref = _normalize_choice(
        settings.hirshfeld_reference_charge, HIRSHFELD_REFERENCE_CHARGES, 'hirshfeld_reference_charge'
    )
    voronoi = _require_bool(settings.voronoi, 'voronoi')
    voronoi_radii = _normalize_choice(
        settings.voronoi_radii, VORONOI_RADII_CHOICES, 'voronoi_radii'
    )
    libvori = _require_bool(settings.libvori_available, 'libvori_available')

    if not hirshfeld and (hirshfeld_sc or hirshfeld_shape is not None or hirshfeld_ref is not None):
        raise KitError(
            'Hirshfeld sub-options (hirshfeld_self_consistent, hirshfeld_shape_function, '
            'hirshfeld_reference_charge) require hirshfeld=True'
        )
    if not voronoi and voronoi_radii is not None:
        raise KitError('voronoi_radii requires voronoi=True')

    cfg = PopulationConfig(
        mulliken=mulliken,
        lowdin=lowdin,
        hirshfeld=hirshfeld,
        hirshfeld_self_consistent=hirshfeld_sc,
        hirshfeld_shape_function=hirshfeld_shape,
        hirshfeld_reference_charge=hirshfeld_ref,
        voronoi=voronoi,
        voronoi_radii=voronoi_radii,
        libvori_available=libvori,
    )
    if (cfg.any_enabled or libvori) and settings.method != 'DFT':
        raise KitError('Atomic population print controls (Mulliken/Lowdin/Hirshfeld/Voronoi) require DFT, not GFN-xTB')
    return cfg


def resolve_population_config(settings) -> tuple[PopulationConfig, list[str]]:
    """Validate DFT population controls and return config plus explicit warnings."""
    cfg = validate_population_raw(settings)
    if not cfg.any_enabled:
        return cfg, []

    if cfg.voronoi:
        if settings.cp2k_version != '2026.2':
            raise KitError('Voronoi population output is checked only for target CP2K 2026.2')
        if not cfg.libvori_available:
            raise KitError(
                'Voronoi integration requires a CP2K build compiled with LibVori; confirm explicitly '
                'with --libvori-available / libvori_available=True (cp2kkit never probes executables)'
            )

    warnings: list[str] = [PARTITIONING_CAVEAT]
    if cfg.hirshfeld_self_consistent:
        warnings.append(HIRSHFELD_I_CAVEAT)
    if cfg.voronoi:
        warnings.append(VORONOI_CAVEAT)
    if settings.run_type in {'GEO_OPT', 'CELL_OPT'}:
        warnings.append(
            'Population tables enabled during optimization may print at intermediate steps; '
            'inspect the final converged step explicitly when parsing outputs.'
        )
    return cfg, warnings


def render_population_lines(cfg: PopulationConfig) -> list[str]:
    """Render FORCE_EVAL/DFT/PRINT population subsections (caller owns &PRINT wrapper)."""
    lines: list[str] = []
    if cfg.mulliken:
        lines += ['      &MULLIKEN ON', '      &END MULLIKEN']
    if cfg.lowdin:
        lines += ['      &LOWDIN ON', '      &END LOWDIN']
    if cfg.hirshfeld:
        lines.append('      &HIRSHFELD ON')
        if cfg.hirshfeld_self_consistent:
            lines.append('        SELF_CONSISTENT T')
        if cfg.hirshfeld_shape_function is not None:
            lines.append(f'        SHAPE_FUNCTION {cfg.hirshfeld_shape_function}')
        if cfg.hirshfeld_reference_charge is not None:
            lines.append(f'        REFERENCE_CHARGE {cfg.hirshfeld_reference_charge}')
        lines.append('      &END HIRSHFELD')
    if cfg.voronoi:
        lines += ['      &VORONOI ON', '        OUTPUT_TEXT T']
        if cfg.voronoi_radii is not None:
            lines.append(f'        VORONOI_RADII {cfg.voronoi_radii}')
        lines.append('      &END VORONOI')
    return lines


def population_manifest_section(cfg: PopulationConfig) -> dict:
    """Build deterministic manifest metadata for atomic population controls."""
    caveats = [MOLECULAR_RESP_CAVEAT]
    if cfg.any_enabled:
        caveats.insert(0, PARTITIONING_CAVEAT)
    if cfg.hirshfeld_self_consistent:
        caveats.append(HIRSHFELD_I_CAVEAT)
    if cfg.voronoi:
        caveats.append(VORONOI_CAVEAT)
    return {
        'enabled': cfg.any_enabled,
        'mulliken': {'enabled': cfg.mulliken, 'section': 'FORCE_EVAL/DFT/PRINT/MULLIKEN' if cfg.mulliken else None},
        'lowdin': {'enabled': cfg.lowdin, 'section': 'FORCE_EVAL/DFT/PRINT/LOWDIN' if cfg.lowdin else None},
        'hirshfeld': {
            'enabled': cfg.hirshfeld,
            'section': 'FORCE_EVAL/DFT/PRINT/HIRSHFELD' if cfg.hirshfeld else None,
            'self_consistent': cfg.hirshfeld_self_consistent if cfg.hirshfeld else None,
            'shape_function': (cfg.hirshfeld_shape_function or 'GAUSSIAN') if cfg.hirshfeld else None,
            'reference_charge': (cfg.hirshfeld_reference_charge or 'ATOMIC') if cfg.hirshfeld else None,
        },
        'voronoi': {
            'enabled': cfg.voronoi,
            'section': 'FORCE_EVAL/DFT/PRINT/VORONOI' if cfg.voronoi else None,
            'output_text': True if cfg.voronoi else None,
            'voronoi_radii': (cfg.voronoi_radii or 'VDW') if cfg.voronoi else None,
            'libvori_required': True if cfg.voronoi else False,
            'libvori_user_asserted': cfg.libvori_available,
            'build_verified': False,
        },
        'caveats': caveats,
        'runtime_validated': False,
    }
