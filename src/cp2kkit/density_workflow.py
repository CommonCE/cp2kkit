"""Two-fragment GPW density input preparation, never calculation or subtraction.

Uses the shared generator and exclusive staged publication. All fragments retain
whole-system geometry/cell; no independent recentering, ghosts, or spin inference.
"""
import copy
import csv
import hashlib
import io
import os
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from .constraints import parse_fixed_atoms, resolve_atom_indices
from .errors import KitError
from .io import json_text, staged_files
from .structure import Structure


@dataclass(frozen=True)
class DensityDifferencePlan:
    """Read-only validated whole/A/B density-difference bundle plan."""

    structure: Structure
    requested_settings: object
    settings: object
    whole: object
    fragment_a: object
    fragment_b: object
    fragment_a_indices: tuple[int, ...]
    fragment_b_indices: tuple[int, ...]
    atom_mapping: tuple[dict, ...]
    warnings: tuple[str, ...]

    @property
    def kind(self) -> str:
        return 'density_difference'


def bundle_paths(settings, output):
    output = Path(output)
    if not settings.density_difference:
        return [output, *([Path(str(output)+'.json')] if settings.write_json else [])]
    if output.suffix.lower() != '.inp':
        raise KitError('Density-difference bundles require an .inp output path')
    paths = [output, output.with_name(output.stem+'-fragment-A.inp'),
             output.with_name(output.stem+'-fragment-B.inp'),
             output.with_name(output.stem+'-atom-map.csv')]
    if settings.write_json:
        paths.append(Path(str(output)+'.json'))
    return paths


def partition(selection, count):
    normalized, a = resolve_atom_indices(selection, count)
    chosen = set(a)
    b = tuple(i for i in range(1, count+1) if i not in chosen)
    if not a or not b:
        raise KitError('Fragment A and its complement B must both contain atoms')
    return normalized, a, b


def _fragment_settings(settings, symbols, indices, charge, multiplicity, project):
    elements = set(symbols)
    local = {whole: index for index, whole in enumerate(indices, 1)}
    magnetism = settings.magnetism
    if magnetism is not None:
        seeds = []
        for selector, moment in magnetism:
            if selector.startswith('@'):
                index = int(selector[1:])
                if index in local:
                    seeds.append((f'@{local[index]}', moment))
            elif selector in elements:
                seeds.append((selector, moment))
        magnetism = tuple(seeds)  # Keep explicit UKS, even without local seeds.
    return replace(settings, project=project, charge=charge, multiplicity=multiplicity,
                   basis_overrides=tuple((el, basis) for el, basis in settings.basis_overrides if el in elements),
                   dft_plus_u=tuple(entry for entry in settings.dft_plus_u if entry[0] in elements),
                   magnetism=magnetism, cell=None)


def _validate_difference_request(structure, settings):
    if type(settings.density_difference) is not bool or not settings.density_difference:
        raise KitError('density_difference must be enabled as Boolean true')
    if settings.admm_variant == 'ADMMS':
        raise KitError('ADMMS does not support CDD bundles')
    if settings.admm and settings.ri_hfx:
        raise KitError('ADMM + RI-HFX does not support CDD bundles; independent ADMM or RI-HFX remains available')
    if settings.run_type != 'ENERGY':
        raise KitError('Density-difference input generation requires ENERGY; task is not changed automatically')
    if settings.wfn_restart_file is not None:
        raise KitError(
            'Density-difference bundles do not allow a shared wfn_restart_file because whole, '
            'fragment A, and fragment B have different atom and electron counts'
        )
    if isinstance(settings.center_coordinates, str) and settings.center_coordinates.strip().lower() != 'off':
        raise KitError(
            'Explicit centering (center_coordinates) is incompatible with density_difference (602); '
            'independent fragment centering breaks common-grid subtraction'
        )
    if not isinstance(settings.center_coordinates, str):
        raise KitError('center_coordinates must be a string')
    if settings.surface_dipole_correction or settings.work_function:
        raise KitError('Surface dipole correction and work-function prep (612) cannot be combined with density_difference (602)')
    try:
        ldos_active = parse_fixed_atoms(settings.ldos_atoms) != 'off'
    except ValueError:
        ldos_active = True
    if settings.dos or settings.pdos or settings.dos_curve or ldos_active or settings.band_structure:
        raise KitError('DOS/PDOS and BAND_STRUCTURE controls cannot be combined with density_difference (602)')
    if settings.sccs or settings.gce:
        raise KitError('SCCS implicit solvation and GC-SCF cannot be combined with density_difference (602)')
    for name in ('fragment_a_charge', 'fragment_b_charge', 'fragment_a_multiplicity', 'fragment_b_multiplicity'):
        value = getattr(settings, name)
        if type(value) is not int or ('multiplicity' in name and value < 1):
            raise KitError(f'{name} must be explicitly specified as an integer'+(' >= 1' if 'multiplicity' in name else ''))
    if type(settings.charge) is not int or settings.fragment_a_charge+settings.fragment_b_charge != settings.charge:
        raise KitError('Charge-conserving partition required: total charge must equal fragment A + fragment B charges')
    return partition(settings.fragment_a_indices, len(structure.symbols))


def _check_component_consistency(label, whole_kinds, frag_kinds, whole_admm, frag_admm,
                                 whole_nonlocal, frag_nonlocal, whole_hfx, frag_hfx,
                                 expected_cell, frag_cell, expected_positions, frag_positions):
    for name, kind in frag_kinds.items():
        element = kind.get('element', name)
        candidates = [k for kname, k in whole_kinds.items() if k.get('element', kname) == element]
        if not candidates:
            raise KitError(f'Cannot match fragment KIND for element {element}')
        for key in ('basis', 'potential', 'basis_file', 'potential_file', 'basis_source', 'potential_source', 'valence_electrons'):
            if kind[key] != candidates[0][key]:
                raise KitError(f'Fragment {label} changes {element} {key}; provide consistent explicit data sources')
        if kind.get('aux_fit') != candidates[0].get('aux_fit'):
            raise KitError(f'Fragment {label} changes {element} AUX_FIT basis/data identity; provide consistent data sources')
    if frag_admm != whole_admm:
        raise KitError(f'Fragment {label} changes ADMM projection/purification/correction settings')
    if frag_nonlocal != whole_nonlocal:
        raise KitError(f'Fragment {label} changes nonlocal correlation/kernel identity; provide consistent data sources')
    if frag_hfx != whole_hfx:
        raise KitError(f'Fragment {label} changes HFX operator/radius/data identity; provide consistent settings/data sources')
    if frag_cell != expected_cell or frag_positions != expected_positions:
        raise KitError('Fragment generation changed shared geometry/cell')


def _difference_warnings(component_warnings, settings):
    warnings = list(dict.fromkeys(w for items in component_warnings for w in items))
    warnings += [
        'Density-difference inputs preserve whole-system geometry; no ghosts or separate fragment relaxation. Converge the chosen fragment-density convention.',
        'Element overrides/U/magnetic seeds follow included atoms; @whole magnetic seeds are explicitly mapped to fragment-local indices. Explicit UKS is retained.',
        'Identical requested cell/grid controls are not proof of matching CUBE grids; check actual outputs before subtraction.',
        'Density-difference bundle publication is exclusive: no existing input, mapping, JSON or result is replaced.',
    ]
    if settings.fragment_a_charge or settings.fragment_b_charge:
        warnings.append('Charged fragments require review of electrostatic boundary/background treatment; no correction or charge repair is inferred.')
    return warnings


def prepare_difference(structure, settings, *, _portable_data_names: bool = False) -> DensityDifferencePlan:
    """Validate and resolve a whole/A/B density-difference plan without rendering text."""
    from .inputgen import prepare_input

    selection, a, b = _validate_difference_request(structure, settings)
    common = replace(settings, density_difference=False, electron_density=True)
    whole = prepare_input(structure, common, _portable_data_names=_portable_data_names)
    if whole.all_electron:
        raise KitError('Density-difference inputs currently support GPW pseudopotential valence density only')
    resolved = whole.settings
    cell = [list(row) for row in whole.cell]
    positions_all = [list(row) for row in whole.positions]
    pbc = [axis in whole.periodic for axis in 'XYZ']
    fragments = {}
    mapping = []
    for label, indices, charge, multiplicity in (
            ('A', a, settings.fragment_a_charge, settings.fragment_a_multiplicity),
            ('B', b, settings.fragment_b_charge, settings.fragment_b_multiplicity)):
        symbols = [structure.symbols[i-1] for i in indices]
        positions = [positions_all[i-1].copy() for i in indices]
        source = {**structure.source, 'derived_fragment': label, 'whole_atom_indices': list(indices)}
        fragment = Structure(symbols, positions, [row.copy() for row in cell], pbc.copy(), source, structure.frame)
        fragment_settings = _fragment_settings(resolved, symbols, indices, charge, multiplicity,
                                               resolved.project+'-fragment-'+label)
        frag_plan = prepare_input(fragment, fragment_settings, _common_ngrids=whole.ngrids,
                                  _portable_data_names=_portable_data_names)
        _check_component_consistency(
            label,
            whole.kinds, frag_plan.kinds,
            whole.admm, frag_plan.admm,
            whole.nonlocal_xc, frag_plan.nonlocal_xc,
            whole.hfx, frag_plan.hfx,
            cell, [list(row) for row in frag_plan.cell],
            positions, [list(row) for row in frag_plan.positions],
        )
        fragments[label] = frag_plan
        for local, whole_index in enumerate(indices, 1):
            mapping.append({'whole_index': whole_index, 'element': structure.symbols[whole_index-1],
                            'fragment': label, 'fragment_index': local,
                            'position_angstrom': positions_all[whole_index-1].copy()})
    if fragments['A'].electrons + fragments['B'].electrons != whole.electrons:
        raise KitError('Fragment electron counts do not sum to the whole-system count')
    mapping.sort(key=lambda row: row['whole_index'])
    workflow_settings = replace(resolved, density_difference=True,
                                electron_density=settings.electron_density, fragment_a_indices=selection)
    warnings = _difference_warnings((whole.warnings, fragments['A'].warnings, fragments['B'].warnings), settings)
    return DensityDifferencePlan(
        structure=structure,
        requested_settings=settings,
        settings=workflow_settings,
        whole=whole,
        fragment_a=fragments['A'],
        fragment_b=fragments['B'],
        fragment_a_indices=tuple(a),
        fragment_b_indices=tuple(b),
        atom_mapping=tuple(mapping),
        warnings=tuple(warnings),
    )


def render_atom_map_csv(atom_mapping) -> str:
    """Deterministically render the whole-to-fragment atom mapping CSV."""
    mapping = io.StringIO(newline='')
    writer = csv.writer(mapping, lineterminator='\n')
    writer.writerow(['whole_index', 'element', 'fragment', 'fragment_index', 'x_angstrom', 'y_angstrom', 'z_angstrom'])
    for row in atom_mapping:
        writer.writerow([row['whole_index'], row['element'], row['fragment'], row['fragment_index'],
                         *(f'{value:.8f}' for value in row['position_angstrom'])])
    return mapping.getvalue()


def render_difference(plan: DensityDifferencePlan) -> str:
    """Deterministically render the whole-system input text from a CDD plan."""
    from .inputgen import render_input
    return render_input(plan.whole)


def build_difference_manifest(plan: DensityDifferencePlan, text: str | None = None) -> dict:
    """Assemble the schema 0.1.0 CDD bundle manifest from a validated plan."""
    from .inputgen import build_manifest
    whole = build_manifest(plan.whole, text)
    frag_a = build_manifest(plan.fragment_a)
    frag_b = build_manifest(plan.fragment_b)
    components = {'whole': whole, 'fragment_a': frag_a, 'fragment_b': frag_b}
    report = dict(whole)
    report['settings'] = asdict(plan.settings)
    report['density_difference'] = {
        'enabled': True, 'expression': 'n_whole - n_fragment_A - n_fragment_B',
        'density_meaning': 'GPW pseudopotential electron-number density; not electric charge density',
        'fragment_a_indices': list(plan.fragment_a_indices), 'fragment_b_indices': list(plan.fragment_b_indices),
        'atom_index_base': 1,
        'atom_mapping': copy.deepcopy(list(plan.atom_mapping)), 'components': components,
        'common_grid_policy': 'Whole-system cell, origin convention, cutoff, NGRIDS and stride; verify actual CUBE grids before subtraction',
        'ghost_basis': False, 'charge_conserving': True, 'runtime_validated': False,
        'magnetic_seed_policy': 'Element seeds retained for present elements; @whole indices explicitly mapped to fragment-local indices; explicit UKS retained',
        'cube_grid_match_verified': False,
    }
    report['warnings'] = list(plan.warnings)
    return report


def _generate_difference_via_components(structure, settings):
    from .inputgen import generate_input, InputSettings

    selection, a, b = _validate_difference_request(structure, settings)
    common = replace(settings, density_difference=False, electron_density=True)
    text, whole = generate_input(structure, common)
    if whole['electron_count_model'] != 'pseudopotential_valence':
        raise KitError('Density-difference inputs currently support GPW pseudopotential valence density only')
    resolved = InputSettings.from_config(whole)
    geometry = whole['generated_structure']
    cell = [row.copy() for row in geometry['cell']]
    pbc = geometry['pbc'].copy()
    components = {'whole': whole}
    mapping = []
    for label, indices, charge, multiplicity in (
            ('A', a, settings.fragment_a_charge, settings.fragment_a_multiplicity),
            ('B', b, settings.fragment_b_charge, settings.fragment_b_multiplicity)):
        symbols = [structure.symbols[i-1] for i in indices]
        positions = [geometry['positions'][i-1].copy() for i in indices]
        source = {**structure.source, 'derived_fragment': label, 'whole_atom_indices': list(indices)}
        fragment = Structure(symbols, positions, [row.copy() for row in cell], pbc.copy(), source, structure.frame)
        fragment_settings = _fragment_settings(resolved, symbols, indices, charge, multiplicity,
                                               resolved.project+'-fragment-'+label)
        _, report = generate_input(fragment, fragment_settings, _common_ngrids=whole['method_profile']['ngrids'])
        _check_component_consistency(
            label,
            whole['kinds'], report['kinds'],
            whole['method_profile'].get('admm'), report['method_profile'].get('admm'),
            whole['nonlocal_correlation'], report['nonlocal_correlation'],
            whole['method_profile'].get('hfx'), report['method_profile'].get('hfx'),
            cell, report['generated_structure']['cell'],
            positions, report['generated_structure']['positions'],
        )
        components['fragment_'+label.lower()] = report
        for local, whole_index in enumerate(indices, 1):
            mapping.append({'whole_index': whole_index, 'element': structure.symbols[whole_index-1],
                            'fragment': label, 'fragment_index': local,
                            'position_angstrom': geometry['positions'][whole_index-1].copy()})
    if sum(components[key]['explicit_electron_count'] for key in ('fragment_a', 'fragment_b')) != whole['explicit_electron_count']:
        raise KitError('Fragment electron counts do not sum to the whole-system count')
    mapping.sort(key=lambda row: row['whole_index'])
    report = dict(whole)
    report['settings'] = asdict(replace(resolved, density_difference=True,
                                        electron_density=settings.electron_density, fragment_a_indices=selection))
    report['density_difference'] = {
        'enabled': True, 'expression': 'n_whole - n_fragment_A - n_fragment_B',
        'density_meaning': 'GPW pseudopotential electron-number density; not electric charge density',
        'fragment_a_indices': list(a), 'fragment_b_indices': list(b), 'atom_index_base': 1,
        'atom_mapping': mapping, 'components': components,
        'common_grid_policy': 'Whole-system cell, origin convention, cutoff, NGRIDS and stride; verify actual CUBE grids before subtraction',
        'ghost_basis': False, 'charge_conserving': True, 'runtime_validated': False,
        'magnetic_seed_policy': 'Element seeds retained for present elements; @whole indices explicitly mapped to fragment-local indices; explicit UKS retained',
        'cube_grid_match_verified': False,
    }
    report['warnings'] = _difference_warnings(tuple(c['warnings'] for c in components.values()), settings)
    return text, report


def generate_difference(structure, settings):
    from . import inputgen
    if inputgen.generate_input is not inputgen._DEFAULT_GENERATE_INPUT:
        return _generate_difference_via_components(structure, settings)
    plan = prepare_difference(structure, settings)
    text = render_difference(plan)
    return text, build_difference_manifest(plan, text)


def plan_difference_outputs(plan: DensityDifferencePlan, output, *, manifest=None, recorded_output_paths=None):
    """Build deterministic planned output files for a CDD bundle without touching disk."""
    from .inputgen import PlannedOutputFile
    if manifest is None:
        manifest = build_difference_manifest(plan)
    else:
        manifest = dict(manifest)
        manifest['density_difference'] = dict(manifest['density_difference'])
    paths = bundle_paths(plan.settings, output)
    components = manifest['density_difference']['components']
    csv_text = render_atom_map_csv(manifest['density_difference']['atom_mapping'])
    manifest['density_difference']['output_paths'] = (
        list(recorded_output_paths) if recorded_output_paths is not None
        else [str(path.resolve()) for path in paths]
    )
    entries = [
        (paths[0], 'cp2k_input', components['whole']['input_text']),
        (paths[1], 'fragment_a_input', components['fragment_a']['input_text']),
        (paths[2], 'fragment_b_input', components['fragment_b']['input_text']),
        (paths[3], 'atom_map_csv', csv_text),
    ]
    if plan.settings.write_json:
        entries.append((paths[4], 'manifest_json', json_text(manifest)))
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


def _publish_difference_manifest(manifest, settings, output):
    paths = bundle_paths(settings, output)
    components = manifest['density_difference']['components']
    data = [components[key]['input_text'] for key in ('whole', 'fragment_a', 'fragment_b')]
    data.append(render_atom_map_csv(manifest['density_difference']['atom_mapping']))
    manifest['density_difference']['output_paths'] = [str(path.resolve()) for path in paths]
    if settings.write_json:
        data.append(json_text(manifest))
    for path in paths:
        for component in components.values():
            for source in (component['source_structure']['source'], *component['data_sources'].values()):
                if isinstance(source, dict) and source.get('path'):
                    original = Path(source['path'])
                    if path.resolve() == original.resolve() or path.exists() and original.exists() and path.samefile(original):
                        raise KitError(f'Refusing to replace a source/data file: {path}')
    with staged_files(paths) as streams:
        for stream, content in zip(streams, data):
            stream.write(content)
    warnings = list(manifest['warnings'])
    if not settings.write_json and os.path.lexists(str(output)+'.json'):
        warnings.append('Existing JSON sidecar was not updated or deleted; it may describe an earlier input.')
    return Path(output), paths[-1] if settings.write_json else None, warnings


def publish_difference(plan: DensityDifferencePlan, output, *, manifest=None):
    """Exclusively stage and publish a validated CDD bundle."""
    if manifest is None:
        manifest = build_difference_manifest(plan)
    return _publish_difference_manifest(manifest, plan.settings, output)


def write_difference(structure, settings, output):
    _, manifest = generate_difference(structure, settings)
    return _publish_difference_manifest(manifest, settings, output)
