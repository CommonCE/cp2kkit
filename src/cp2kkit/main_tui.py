"""Application-level numbered menu; batch CLI remains independent."""
import math
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .errors import AmbiguousProject, KitError
from .export import export_structure_files
from .input_tui import Cancelled, SessionExit, Field, Menu, run_interactive
from .inputgen import InputSettings
from .presentation import require_terminal
from .structure import is_structure_path, read_structure
from .viewer import (esp_view_options, render_esp_surface_png, render_mo_cube_png, view_checked_cube,
                     view_esp_surface, view_matched_structure, view_mo_cube, view_structure,
                     view_vibration_scene)


@dataclass(frozen=True)
class Action:
    id: str
    group: str
    label: str
    requires_structure: bool = False


ACTIONS = (
    Action('load', 'Structure', 'Load/change structure file'),
    Action('details', 'Structure', 'Structure details', True),
    Action('export', 'Structure', 'Export structure (extXYZ)', True),
    Action('generate', 'Calculation', 'Generate CP2K input', True),
    Action('output_analysis', 'Analysis', 'Output analysis'),
    Action('cube_analysis', 'Analysis', 'CUBE analysis'),
    Action('vibration', 'Analysis', 'Vibrational analysis'),
)

ANALYSIS_GROUPS = {
    'output_analysis': ('Output analysis', (('quality', 'Quality report'),
                                            ('parse', 'Parse & export output'),
                                            ('plot', 'Plot energy / SCF / convergence'),
                                            ('match_trajectory', 'Match trajectory to output'),
                                            ('populations', 'Atomic population charges (.out / .voronoi)'),
                                            ('dos', 'Electronic DOS / PDOS (.pdos / .dos / .bs)'),
                                            ('band_structure', 'Band structure (.bs)'))),
    'cube_analysis': ('CUBE analysis', (('cube_check', 'Check scalar CUBE'),
                                        ('cube_diff', 'Subtract density CUBEs'),
                                        ('cube_planar', 'Planar averages and cumulative integrals'),
                                        ('cube_mo', 'Analyze molecular orbital CUBE'),
                                        ('cube_esp', 'Analyze electrostatic potential (ESP) CUBE'),
                                        ('work_function', 'Work function (v_hartree CUBE + Fermi)'))),
}


def periodicity(structure):
    if structure.pbc is None:
        return 'Unknown'
    return ''.join(a for a, flag in zip('XYZ', structure.pbc) if flag) or 'NONE'


def structure_summary(structure, path):
    counts = Counter(structure.symbols)
    # Hill order when carbon is present; alphabetical order otherwise.
    order = (['C'] + (['H'] if 'H' in counts else []) + sorted(set(counts)-{'C', 'H'})
             if 'C' in counts else sorted(counts))
    formula = ''.join(s + (str(counts[s]) if counts[s] != 1 else '') for s in order)
    lengths, angles = 'Unknown', 'Unknown'
    if structure.cell is not None:
        norms = [math.sqrt(sum(x*x for x in vector)) for vector in structure.cell]
        lengths = ' / '.join(f'{x:.5f}' for x in norms)
        angle_values = []
        for i, j in ((1, 2), (0, 2), (0, 1)):
            cosine = sum(a*b for a, b in zip(structure.cell[i], structure.cell[j])) / (norms[i]*norms[j])
            angle_values.append(math.degrees(math.acos(max(-1., min(1., cosine)))))
        angles = ' / '.join(f'{x:.3f}' for x in angle_values)
    return [('File', Path(path).name), ('Formula', formula), ('Atoms', len(structure.symbols)),
            ('Cell lengths [angstrom]', lengths), ('Angles [degrees]', angles),
            ('Periodicity', periodicity(structure))]


def choose_structure(menu):
    candidates = sorted((p for p in Path.cwd().iterdir() if p.is_file() and
                         is_structure_path(p)),
                        key=lambda p: p.name)
    menu.show('\n--- Select a structure file (current directory) ---')
    for i, path in enumerate(candidates, 1):
        menu.show(f'  {i}. {path.name}')
    menu.show('  0. Back')
    while True:
        raw = menu.ask('File number or path; 0/back/Enter returns; cancel cancels; q exits: ')
        if not raw or raw.lower() in {'0', 'back'}:
            return None
        selected = candidates[int(raw)-1] if raw in {str(i) for i in range(1, len(candidates)+1)} else Path(raw).expanduser()
        try:
            return selected, read_structure(selected)
        except (KitError, OSError) as exc:
            menu.show(f'Error: Cannot load structure: {exc}. Previous structure retained; retry or back.')


def _open_in_viewer(menu, action):
    menu.show('Opening viewer (close window to return)...')
    try:
        action()
    except (KitError, OSError) as exc:
        menu.show(f'Error: {exc}')


def _view_cube_tui(menu, path, length_unit):
    if length_unit is None:
        menu.show('Error: Cannot view CUBE with unknown spatial unit; select an explicit length unit or dialect')
        return
    raw = menu.ask('Optional CUBE on the same grid (e.g. v_hartree); Enter skips; back returns: ')
    if raw.lower() in {'0', 'back'}:
        return
    color_cube = str(Path(raw).expanduser()) if raw else None
    flip_sign = False
    if color_cube is not None:
        answer = menu.ask('Flip color-cube sign (-V, e.g. CP2K V_HARTREE_CUBE -> physical ESP)? [y/N]: ').lower()
        if answer in {'0', 'back'}:
            return
        flip_sign = answer in {'y', 'yes'}
    _open_in_viewer(menu, lambda: view_checked_cube(path, length_unit, color_cube=color_cube,
                                                      flip_color_sign=flip_sign))


def optional_details(menu, report, view_action=None, png_action=None):
    from .io import json_text
    actions = {'d': 'shows full details'}
    if view_action is not None:
        actions['v'] = 'opens viewer'
    if png_action is not None:
        actions['p'] = 'exports PNG without opening a window'
    help_text = '; '.join(f'{key} {label}' for key, label in actions.items())
    prompt = f'Enter returns to main menu; {help_text}; q exits: '
    raw = menu.ask(prompt).lower()
    while raw not in {'', '0', 'back'}:
        if raw == 'd':
            menu.show(json_text(report))
        elif raw == 'v' and view_action is not None:
            view_action()
        elif raw == 'p' and png_action is not None:
            path = menu.ask('New PNG output path; Enter/0/back skips export; cancel/q: ')
            if path and path.lower() not in {'0', 'back'}:
                try:
                    report['rendered_png'] = png_action(path)
                    menu.show(f"Generated path: {report['rendered_png']['path']}")
                except (KitError, OSError) as exc:
                    menu.show(f'Error: {exc}')
        else:
            menu.show(f'Error: Select {", ".join(actions)} or Enter.')
        raw = menu.ask(prompt).lower()


def required_path(menu, label):
    raw = menu.ask(f'{label}; Enter/0/back returns; cancel cancels; q exits: ')
    if not raw or raw.lower() in {'0', 'back'}:
        raise Cancelled
    return str(Path(raw).expanduser())


def cube_options(menu):
    from .cube import DIALECTS, SCALAR_TYPES, SCALAR_UNITS, CubeOptions
    menu.show('CUBE interpretation: auto uses supported producer evidence; unknown is not electron count.')
    values = ['auto', None, 'auto', 'auto']
    raw = menu.ask('Enter keeps auto interpretation; a edits explicit unit/meaning assertions; q exits: ').lower()
    while raw not in {'', 'a'}:
        if raw in {'0', 'back'}:
            raise Cancelled
        menu.show('Error: Select Enter or a for CUBE interpretation.')
        raw = menu.ask('Enter keeps auto; a edits assertions; 0/back returns; cancel/q: ').lower()
    if raw == 'a':
        fields = (Field('dialect', 'Producer dialect', choices=DIALECTS),
                  Field('length', 'Spatial unit (assertion, not conversion)', choices=('bohr', 'angstrom'), optional=True),
                  Field('scalar', 'Scalar meaning', choices=SCALAR_TYPES),
                  Field('unit', 'Scalar unit', choices=SCALAR_UNITS))
        values = [menu.edit(f, v) for f, v in zip(fields, values)]
    return CubeOptions(*values)


def analysis_choice(menu, label, choices, default):
    while True:
        raw = menu.ask(f'{label} ({"/".join(choices)}); Enter uses {default}; 0/back/cancel/q: ').lower()
        if raw in {'0', 'back'}:
            raise Cancelled
        if not raw or raw in choices:
            return raw or default
        menu.show(f'Error: Choose {" or ".join(choices)}.')


def read_analysis_output(menu):
    from .discovery import resolve_output
    from .parser import parse_output

    return parse_output(resolve_output(required_path(menu, 'CP2K output file/directory path')))


def parse_analysis(menu):
    from .export import write_csv
    from .io import json_text, new_file
    from .quality import quality_report

    run = read_analysis_output(menu)
    menu.show(f"Source: {run.source['path']}")
    menu.show(f'Software: {run.software}; version: {run.software_version or "Unknown"}; '
              f'project: {run.project or "Unknown"}')
    energies = sum(len(segment.energies) for segment in run.segments)
    scf = sum(len(segment.scf_iterations) for segment in run.segments)
    opt_steps = sum(len(segment.optimization_steps) for segment in run.segments)
    menu.show(f'Segments: {len(run.segments)}; observed records: energy={energies}, SCF={scf}')
    if opt_steps:
        menu.show(f'Optimization criteria steps: {opt_steps}')
    menu.show(f'Parser warnings: {len(run.parser_warnings)}')
    for warning in run.parser_warnings[:8]:
        menu.show(f'Warning: {warning}')
    if len(run.parser_warnings) > 8:
        menu.show('Additional warnings are available in full details.')
    menu.show('Parsed observations do not establish calculation convergence.')
    while True:
        raw = menu.ask('Enter/0/back returns; d details; j JSON; c CSV; cancel/q: ').lower()
        if raw in {'', '0', 'back'}:
            return
        if raw in {'d', 'j'}:
            output = required_path(menu, 'New parsed output JSON path') if raw == 'j' else None
            details = json_text({**run.to_dict(), 'quality': quality_report(run)})
            if output is None:
                menu.show(details)
                continue
            with new_file(output) as stream:
                stream.write(details)
        elif raw == 'c':
            output = required_path(menu, 'New parsed output CSV path')
            with new_file(output) as stream:
                write_csv(stream, run)
        else:
            menu.show('Error: Select d, j, c or Enter.')
            continue
        menu.show(f'Generated path: {Path(output).resolve()}')


def plot_analysis(menu):
    from .plot import plot_run
    from .quality import quality_report

    run = read_analysis_output(menu)
    kind = analysis_choice(menu, 'Plot kind', ('energy', 'scf', 'convergence'), 'energy')
    output = required_path(menu, 'New plot .png output path')
    for target in plot_run(run, output, kind):
        menu.show(f'Generated path: {target.resolve()}')
    menu.show(f'Text quality status: {quality_report(run)["status"]}. A plot does not certify convergence or physical validity.')
    for warning in run.parser_warnings[:8]:
        menu.show(f'Warning: {warning}')
    if len(run.parser_warnings) > 8:
        menu.show('Additional warnings are available in the plot JSON sidecar.')


def match_trajectory_analysis(menu):
    from .io import json_text, write_json
    from .parser import parse_output
    from .trajectory import match_trajectory, select_matched_frame

    out_path = required_path(menu, 'CP2K .out path')
    traj_path = required_path(menu, 'Trajectory .xyz/.extxyz path')
    try:
        report = match_trajectory(out_path, traj_path)
    except AmbiguousProject:
        run = parse_output(out_path)
        for index, segment in enumerate(run.segments, 1):
            status = 'completed' if segment.completed else 'incomplete'
            menu.show(f'  {index}. {segment.run_type or "Unknown run type"}; {status}')
        choices = {str(i): i for i in range(1, len(run.segments) + 1)}
        while True:
            raw = menu.ask(f'Select 1-based segment [1-{len(choices)}]; Enter/0/back returns; cancel/q: ')
            if raw.lower() in {'', '0', 'back'}:
                return
            if raw in choices:
                report = match_trajectory(out_path, traj_path, segment=choices[raw])
                if report.source != run.source:
                    raise KitError('Output changed while selecting a segment; reopen the report')
                break
            menu.show('Error: Select a listed segment.')
    matched = sum(entry['status'] == 'matched' for entry in report.matches)
    mismatches = sum(entry['status'] == 'energy_mismatch' for entry in report.matches)
    menu.show(f"Source: {report.source['path']}")
    menu.show(f"Trajectory: {report.trajectory_source['path']}")
    menu.show(f'Segment {report.segment} (1-based): frames={len(report.frames)}; matched={matched}; '
              f'energy mismatches={mismatches}; unverified pairs={len(report.matches) - matched}')
    menu.show(f'Unmatched output steps={len(report.unmatched_output_steps)}; '
              f'unmatched trajectory frames={len(report.unmatched_trajectory_frames)}; '
              f'duplicates={len(report.duplicate_trajectory_steps)}; missing-step={len(report.frames_missing_step)}')
    final = report.converged_final_step
    menu.show(f'converged_final_status: {report.converged_final_status}')
    menu.show(f"converged_final_step: {final['step'] if final is not None else 'unavailable'}")
    for reason in report.converged_final_reasons:
        menu.show(f'  Reason: {reason}')
    for warning in report.warnings[:8]:
        menu.show(f'Warning: {warning}')
    if len(report.warnings) > 8:
        menu.show('Additional warnings are available in full details.')
    while True:
        raw = menu.ask('Enter/0/back returns; d details; j JSON; e export matched frame; v viewer; cancel/q: ').lower()
        if raw in {'', '0', 'back'}:
            return
        try:
            if raw == 'd':
                menu.show(json_text(report.to_dict()))
            elif raw == 'j':
                path = required_path(menu, 'New trajectory match JSON path')
                write_json(path, report.to_dict())
                menu.show(f'Generated path: {Path(path).resolve()}')
            elif raw in {'e', 'v'}:
                action = 'export' if raw == 'e' else 'view'
                step = menu.ask(f'Optimization step to {action}; Enter uses verified converged final step; back returns: ')
                if step.lower() == 'back':
                    continue
                try:
                    step = int(step) if step else None
                except ValueError:
                    raise KitError('Enter an integer optimization step or leave blank') from None
                frame, matched = select_matched_frame(report, step=step)
                if raw == 'e':
                    path = required_path(menu, 'New matched extXYZ path')
                    target, sidecar, warnings = export_structure_files(frame.structure, path)
                    for item in (target, sidecar):
                        menu.show(f'Generated path: {item.resolve()}')
                    for warning in warnings:
                        menu.show(f'Warning: {warning}')
                else:
                    _open_in_viewer(menu, lambda: view_matched_structure(frame.structure, stem=f"step-{matched['step']}"))
            else:
                menu.show('Error: Select d, j, e, v or Enter.')
        except (KitError, OSError) as exc:
            menu.show(f'Error: {exc}')


def planar_analysis(menu):
    from .cube_profile import write_planar_profile

    path = required_path(menu, 'CUBE path')
    axis = analysis_choice(menu, 'Native grid index axis (not necessarily Cartesian)', ('x', 'y', 'z'), 'z')
    options = cube_options(menu)
    output = Path(required_path(menu, 'New planar profile CSV output path'))
    report = write_planar_profile(path, output, axis, options)
    for target in (output, Path(str(output)+'.json')):
        menu.show(f'Generated path: {target.resolve()}')
    menu.show(f"Native grid axis: {report['axis']}; planes: {len(report['planes'])}; "
              f"perpendicular spacing: {report['plane_spacing_angstrom']:.6g} angstrom")
    menu.show(f"Total integral: {report['total_integral_electrons']:.8g} {report['integral_unit']}")
    for warning in report['warnings']:
        menu.show(f'Warning: {warning}')
    return report


def mo_analysis(menu):
    from .cube_mo import analyze_mo_cube, resolve_display_iso

    path = required_path(menu, 'Molecular orbital CUBE path')
    report = analyze_mo_cube(path, options=cube_options(menu))
    unit = report['input']['length_unit']
    expected_sha256 = report['input']['source']['sha256']
    norm = report['normalization']
    isosurfaces = report['isosurface_analysis']
    recommended = isosurfaces['primary_recommended_iso']
    iso, iso_source, _ = resolve_display_iso(report)
    menu.show(f'Molecular orbital CUBE: {Path(path).resolve()}')
    menu.show(f"Sampled orbital norm: {norm['l2_norm']:.8g}; within tolerance: {norm['within_tolerance']}")
    menu.show(f'Recommended isovalue: {recommended:.8g} bohr^(-3/2)' if recommended is not None
              else 'Recommended isovalue: unavailable')
    if isosurfaces['default_display_iso_adjusted']:
        menu.show(f'Default display isovalue: {iso:.8g} bohr^(-3/2)' if iso is not None
                  else 'Default display isovalue: unavailable; no isovalue passed to the viewer')
    for warning in report['warnings']:
        menu.show(f'Warning: {warning}')

    def render_png(output):
        rendered = render_mo_cube_png(path, output, unit, iso=iso, expected_sha256=expected_sha256)
        rendered.update(iso=iso, iso_sign='both', iso_source=iso_source)
        return rendered

    optional_details(menu, report,
                     view_action=lambda: _open_in_viewer(
                         menu, lambda: view_mo_cube(path, unit, iso=iso, expected_sha256=expected_sha256)),
                     png_action=render_png)


def esp_analysis(menu):
    from .cube_esp import INPUT_CONVENTIONS, analyze_esp_cube

    path = required_path(menu, 'Electrostatic potential CUBE path')
    options = cube_options(menu)
    convention = analysis_choice(menu, 'Input potential convention', INPUT_CONVENTIONS, 'auto')
    raw = menu.ask('Optional matching electron-density CUBE path; Enter skips; 0/back/cancel/q: ')
    if raw.lower() in {'0', 'back'}:
        raise Cancelled
    density = str(Path(raw).expanduser()) if raw else None
    density_options = cube_options(menu) if density is not None else None
    density_iso = (menu.edit(Field('density_iso', 'Density isovalue (e/bohr^3)', 'float', positive=True), 0.001)
                   if density is not None else 0.001)
    report = analyze_esp_cube(path, options=options, potential_convention=convention,
                              density_cube=density, density_options=density_options, density_iso=density_iso)
    potential_length_unit = report['input']['length_unit']
    viewer = esp_view_options(report)
    stats = report['converted_statistics']
    menu.show(f'Electrostatic potential (ESP) CUBE: {Path(path).resolve()}')
    menu.show(f"Physical ESP range: {stats['minimum']:.8g} to {stats['maximum']:.8g} {stats['unit']}")
    if 'surface_analysis' in report:
        surface = report['surface_analysis']
        menu.show(f"Density surface: {surface['triangle_count']} triangles; "
                  f"area: {surface['total_area_angstrom2']:.8g} angstrom^2")
    elif report['applied_sign_factor'] == -1:
        menu.show('Warning: Without a density overlay the viewer shows native potential lobes, not the converted ESP sign.')
    for warning in report['warnings']:
        menu.show(f'Warning: {warning}')
    optional_details(menu, report,
                     view_action=lambda: _open_in_viewer(menu, lambda: view_esp_surface(path, potential_length_unit, **viewer)),
                     png_action=lambda output: render_esp_surface_png(path, output, potential_length_unit, **viewer))


def analysis_group(menu, action):
    title, choices = ANALYSIS_GROUPS[action]
    menu.heading(f'\n--- {title} ---')
    by_number = {}
    for i, (action_id, label) in enumerate(choices, 1):
        menu.show(f'  {i}. {label}')
        by_number[str(i)] = action_id
    menu.show('  0. Back')
    while True:
        raw = menu.ask(f'Select [0-{len(choices)}]; cancel/q: ').lower()
        if raw in {'', '0', 'back'}:
            return
        if raw in by_number:
            analysis(menu, by_number[raw])
            return
        menu.show('Error: Invalid menu number')


def _view_vibration_tui(menu, report, loaded_path=None):
    from .constraints import parse_fixed_atoms
    from .vibration_results import build_viewer_scene

    try:
        if loaded_path is not None:
            raw_geom = menu.ask(
                f'Reference structure path; Enter uses loaded {Path(loaded_path).name}; 0/back returns: '
            )
            if raw_geom.lower() in {'0', 'back'}:
                return
            geom = loaded_path if not raw_geom else str(Path(raw_geom).expanduser())
        else:
            raw_geom = menu.ask('Reference structure path; Enter/0/back returns; cancel/q: ')
            if not raw_geom or raw_geom.lower() in {'0', 'back'}:
                return
            geom = str(Path(raw_geom).expanduser())

        raw_frame = menu.ask('XYZ frame index (0-based or negative); Enter uses -1 (last); back returns: ')
        if raw_frame.lower() == 'back':
            return
        frame = int(raw_frame) if raw_frame else -1

        raw_fixed = menu.ask('Optional fixed atoms (1-based indices/ranges, e.g. 1-180); Enter keeps off; back returns: ')
        if raw_fixed.lower() == 'back':
            return
        fixed_atoms = parse_fixed_atoms(raw_fixed) if raw_fixed else 'off'

        scene = build_viewer_scene(report, geom, frame=frame, fixed_atoms=fixed_atoms)
    except ValueError as exc:
        menu.show(f'Error: Invalid viewer setting: {exc}')
        return
    except (KitError, OSError) as exc:
        menu.show(f'Error: {exc}')
        return
    _open_in_viewer(menu, lambda: view_vibration_scene(scene))


def vibration_analysis(menu, loaded_path=None):
    from .io import json_text
    from .vibration_results import AmbiguousVibration, export_vibration, parse_threshold, parse_vibration

    path = required_path(menu, 'CP2K vibrational output file path')
    raw = menu.ask('Zero threshold [cm^-1]; Enter uses 0; back/cancel/q: ')
    if raw.lower() == 'back':
        raise Cancelled
    threshold = parse_threshold(raw) if raw else 0.0
    try:
        report = parse_vibration(path, zero_threshold_cm_1=threshold)
    except AmbiguousVibration as exc:
        choices = {f'{s}/{b}': (s, b) for s, b, _ in exc.choices}
        menu.show('Multiple normal-mode blocks (segment/block):')
        for s, b, line in exc.choices:
            menu.show(f'  {s}/{b}  heading line {line}')
        while True:
            raw = menu.ask('Segment/block; Enter/0/back returns; cancel/q: ').lower()
            if raw in {'', '0', 'back'}:
                return
            if raw in choices:
                segment, block = choices[raw]
                break
            menu.show('Error: Choose a listed segment/block.')
        report = parse_vibration(path, segment=segment, block=block, zero_threshold_cm_1=threshold)
        if report.source != exc.source:
            raise KitError('Output changed while selecting a block; reopen the report')

    menu.show(f"Source: {report.source['path']}")
    menu.show(f'Segment {report.segment}, block {report.block}: {report.status}; '
              f'program end marker: {"observed" if report.program_end else "not observed"}')
    if report.periodicity is not None or report.displacement_atoms:
        menu.show(f'Periodicity: {report.periodicity or "unknown"}; '
                  f'displacement atoms: {len(report.displacement_atoms)}')
    energy = report.reference_electronic_energy
    if energy is not None:
        menu.show(f'CP2K reference electronic energy: {energy.value:.8f} {energy.unit} '
                  f'(line {energy.source.line}; observation only)')
    counts = report.counts
    menu.show(f"Observed frequencies: {counts['observed']}; raw negatives: {counts['raw_negative']}")
    menu.show(f"Threshold: {threshold:g} cm^-1; negative={counts['negative']}, "
              f"near-zero={counts['near_zero']}, positive={counts['positive']}")
    for mode in report.modes[:10]:
        label = f'Mode {mode.mode_id}' if mode.mode_id is not None else f'Observation {mode.ordinal}'
        menu.show(f'  {label}: {mode.token} cm^-1 ({mode.classification})')
    if len(report.modes) > 10:
        menu.show('Only the first 10 frequencies are shown; use full details for all observations.')
    for warning in report.warnings[:8]:
        menu.show(f'Warning: {warning}')
    if len(report.warnings) > 8:
        menu.show('Additional warnings are available in full details.')
    menu.show('Text observations do not establish convergence, a clean process exit or a stationary point.')
    while True:
        raw = menu.ask('Enter returns; d details; j JSON; c CSV; v viewer; t builtin thermo; i IR spectrum; s Shermo; cancel/q: ').lower()
        if raw in {'', '0', 'back'}:
            return
        if raw == 'd':
            menu.show(json_text(report.to_dict()))
        elif raw in {'j', 'c'}:
            output = required_path(menu, 'New vibration report path')
            export_vibration(output, report, 'json' if raw == 'j' else 'csv')
            menu.show(f'Generated path: {Path(output).resolve()}')
        elif raw == 'v':
            _view_vibration_tui(menu, report, loaded_path=loaded_path)
        elif raw == 't':
            builtin_thermo_analysis(menu, report)
        elif raw == 'i':
            ir_spectrum_analysis(menu, report)
        elif raw == 's':
            shermo_analysis(menu, report)
        else:
            menu.show('Error: Select d, j, c, v, t, i, s or Enter.')


def population_analysis(menu):
    from .io import json_text
    from .population_results import export_population, parse_population

    path = required_path(menu, 'CP2K .out or LibVori .voronoi file path')
    last_raw = menu.ask('Keep only the last table per (segment, method)? [y/N]: ').lower()
    if last_raw in {'0', 'back'}:
        return
    report = parse_population(path, last_only=last_raw in {'y', 'yes'})
    menu.show(f"Source: {report.source['path']} ({report.source_format})")
    menu.show(f"Tables: {len(report.tables)}; methods: {', '.join(report.methods_found)}; complete: {report.all_complete}")
    for table in report.tables:
        net_sum = table.computed_sums.get('net_charge')
        net_str = f'{net_sum:+.6f}' if net_sum is not None else 'n/a'
        menu.show(f"  [{table.method} seg {table.segment} #{table.occurrence}] atoms={len(table.atoms)}; "
                  f"UKS={table.spin_polarized}; complete={table.complete}; sum_net_charge={net_str}")
        for atom in table.atoms[:6]:
            spin_str = f', spin={atom.spin_moment:+.4f}' if atom.spin_moment is not None else ''
            menu.show(f"    {atom.atom_index:>4d} {atom.element or '?':<2s}  q={atom.net_charge:+.6f}{spin_str}")
        if len(table.atoms) > 6:
            menu.show(f"    ... ({len(table.atoms) - 6} more atoms; use d/j/c for full table)")
        for warning in table.warnings[:4]:
            menu.show(f'  Warning: {warning}')
    while True:
        raw = menu.ask('Enter returns; d details; j JSON; c CSV; cancel/q: ').lower()
        if raw in {'', '0', 'back'}:
            return
        if raw == 'd':
            menu.show(json_text(report.to_dict()))
        elif raw in {'j', 'c'}:
            output = required_path(menu, 'New population export path')
            written = export_population(output, report, 'json' if raw == 'j' else 'csv')
            menu.show(f'Generated path: {written}')
        else:
            menu.show('Error: Select d, j, c or Enter.')


def ir_spectrum_analysis(menu, report):
    from .ir_spectrum import compute_ir_spectrum, export_ir_spectrum

    lineshape = analysis_choice(menu, 'IR lineshape', ('lorentzian', 'gaussian'), 'lorentzian')
    raw_fwhm = menu.ask('FWHM [cm^-1]; Enter uses 20: ')
    if raw_fwhm.lower() == 'back':
        return
    raw_scale = menu.ask('Wavenumber scale factor; Enter uses 1: ')
    if raw_scale.lower() == 'back':
        return
    try:
        fwhm = float(raw_fwhm) if raw_fwhm else 20.0
        scale = float(raw_scale) if raw_scale else 1.0
    except ValueError as exc:
        raise KitError('Invalid numeric IR broadening setting') from exc
    spectrum = compute_ir_spectrum(report, lineshape=lineshape, fwhm_cm_1=fwhm, scale=scale)
    menu.show(f"IR spectrum: {spectrum['peak_count']} peak(s), {lineshape}, FWHM={fwhm:g} cm^-1")
    for peak in spectrum['peaks'][:10]:
        menu.show(f"  Mode {peak['mode_id'] or peak['ordinal']}: {peak['scaled_frequency_cm_1']:.2f} cm^-1, "
                  f"I={peak['ir_intensity_km_mol']:.4f} km/mol")
    for warning in spectrum['warnings']:
        menu.show(f'Warning: {warning}')
    output = required_path(menu, 'New IR output path (.csv, .json, or .png)')
    written = export_ir_spectrum(output, spectrum, plot_png=output.lower().endswith('.png'))
    for path in written:
        menu.show(f'Generated path: {path}')


def builtin_thermo_analysis(menu, report):
    from .constraints import parse_fixed_atoms
    from .io import write_json
    from .thermochemistry import THERMO_MODELS, parse_element_masses
    from .thermo_builtin import LOW_FREQUENCY_TREATMENTS, run_builtin_thermochemistry

    if not report.strict_passed:
        raise KitError('Built-in thermochemistry requires a strict vibration report')

    class BackToReport(Exception):
        pass

    def ask_setting(label):
        value = menu.ask(f'{label}; back returns: ')
        if value.lower() == 'back':
            raise BackToReport
        return value

    try:
        model_raw = ask_setting('Thermal model: ideal-gas (default) or vibrational-only').lower()
        thermo_model = model_raw or 'ideal-gas'
        if thermo_model not in THERMO_MODELS:
            raise KitError('Thermal model must be ideal-gas or vibrational-only')
        if thermo_model == 'vibrational-only':
            raw = ask_setting('CP2K single-point output path (required for vibrational-only)')
            if not raw:
                raise KitError('vibrational-only requires an independent full-system single-point output')
            energy_output = Path(raw).expanduser()
        else:
            raw = menu.ask('CP2K single-point output path; Enter uses the vibration reference energy: ')
            if raw.lower() == 'back':
                return
            energy_output = Path(raw).expanduser() if raw else None
            if energy_output is None and report.reference_electronic_energy is None:
                raise KitError('No unique native vibration reference energy; supply a single-point output')
        geometry = required_path(menu, 'Reference XYZ geometry file')
        energy_segment = (ask_setting('Single-point segment (1-based); Enter requires a unique candidate')
                          if energy_output is not None else '')
        energy_segment = int(energy_segment) if energy_segment else None
        frame = int(ask_setting('Zero-based XYZ frame'))
        if thermo_model == 'vibrational-only':
            raw_active = ask_setting('Active Hessian atoms (1-based indices/ranges in full XYZ, e.g. 181-183)')
            try:
                active_atoms = parse_fixed_atoms(raw_active)
            except ValueError as exc:
                raise KitError(str(exc)) from exc
            if active_atoms == 'off':
                raise KitError('vibrational-only requires at least one active atom')
            symmetry_number = None
        else:
            active_atoms = None
            raw_sigma = ask_setting('Rotational symmetry number sigma; Enter uses 1 (C1)')
            symmetry_number = int(raw_sigma) if raw_sigma else None
        mass_tokens = ask_setting('Atomic masses [amu] in XYZ order, or El=mass pairs (e.g. O=15.9994 H=1.0079)').split()
        if mass_tokens and any('=' in token for token in mass_tokens):
            masses_amu, element_masses = None, parse_element_masses(mass_tokens)
        else:
            masses_amu, element_masses = [float(m) for m in mass_tokens], None
        multiplicity = int(ask_setting('Spin multiplicity'))
        temperature = float(ask_setting('Temperature [K]; Enter uses 298.15') or '298.15')
        pressure = (float(ask_setting('Pressure [atm]; Enter uses 1') or '1')
                    if thermo_model == 'ideal-gas' else 1.0)
        scale = float(ask_setting('Shared frequency scale; Enter uses 1') or '1')
        default_low = 'grimme' if thermo_model == 'ideal-gas' else 'harmonic'
        low = ask_setting(f'Low-frequency treatment ({"/".join(LOW_FREQUENCY_TREATMENTS)}); Enter uses {default_low}').lower() or default_low
    except BackToReport:
        return
    except ValueError as exc:
        raise KitError('Invalid numeric thermochemistry setting') from exc
    if menu.ask('Confirm matching reference geometry and electronic state for all sources? [y/N]: ').lower() not in {'y', 'yes'}:
        return
    data = run_builtin_thermochemistry(
        report.source['path'], geometry, frame=frame,
        masses_amu=masses_amu, element_masses=element_masses, multiplicity=multiplicity,
        confirm_reference=True, temperature=temperature, pressure=pressure, scale=scale,
        low_frequency=low, symmetry_number=symmetry_number,
        segment=report.segment, block=report.block,
        expected_source_sha256=report.source['sha256'],
        energy_output=energy_output, energy_segment=energy_segment,
        thermo_model=thermo_model, active_atoms=active_atoms,
    )
    menu.show(f"Built-in thermochemistry ({data['thermo_model']}, {data['low_frequency_treatment']}) [hartree]:")
    menu.show(f"  ZPE: {data['zero_point_energy']['value']:.6f}")
    for key, total in data['corrected_totals'].items():
        menu.show(f"  {key}: {total['value']:.7f} (correction {data['thermal_corrections'][key]['value']:+.6f})")
    menu.show(f"  S: {data['entropy']['j_mol_k']:.3f} J/(mol*K); Cp: {data['heat_capacity_cp']['j_mol_k']:.3f} J/(mol*K)")
    for warning in data.get('warnings', ()):
        menu.show(f'Warning: {warning}')
    if menu.ask('Export thermochemistry result as JSON? [y/N]: ').lower() in {'y', 'yes'}:
        path = required_path(menu, 'New thermochemistry JSON path')
        write_json(path, data)
        menu.show(f'Generated path: {Path(path).resolve()}')


def shermo_analysis(menu, report):
    from .constraints import parse_fixed_atoms
    from .io import write_json
    from .thermochemistry import (THERMO_MODELS, VIBRATIONAL_ONLY_GRIMME_WARNING,
                                  parse_element_masses, run_shermo)

    if not report.strict_passed:
        raise KitError('Shermo requires a strict vibration report')

    class BackToReport(Exception):
        pass

    def ask_setting(label):
        value = menu.ask(f'{label}; back returns: ')
        if value.lower() == 'back':
            raise BackToReport
        return value

    try:
        model_raw = ask_setting('Thermal model: ideal-gas (default, imode=0) or vibrational-only (imode=1)').lower()
        thermo_model = model_raw or 'ideal-gas'
        if thermo_model not in THERMO_MODELS:
            raise KitError('Thermal model must be ideal-gas or vibrational-only')
        if thermo_model == 'vibrational-only':
            raw = ask_setting('CP2K single-point output path (required for vibrational-only)')
            if not raw:
                raise KitError('vibrational-only requires an independent full-system single-point output')
            energy_output = Path(raw).expanduser()
        else:
            raw = menu.ask('CP2K single-point output path; Enter uses the vibration reference energy: ')
            if raw.lower() == 'back':
                return
            energy_output = Path(raw).expanduser() if raw else None
            if energy_output is None and report.reference_electronic_energy is None:
                raise KitError('No unique native vibration reference energy; supply a single-point output')
        executable = required_path(menu, 'Trusted Shermo 2.6.2 executable path')
        geometry = required_path(menu, 'Reference XYZ geometry file')
        energy_segment = (ask_setting('Single-point segment (1-based); Enter requires a unique candidate')
                          if energy_output is not None else '')
        energy_segment = int(energy_segment) if energy_segment else None
        frame = int(ask_setting('Zero-based XYZ frame'))
        if thermo_model == 'vibrational-only':
            raw_active = ask_setting('Active Hessian atoms (1-based indices/ranges in full XYZ, e.g. 181-183)')
            try:
                active_atoms = parse_fixed_atoms(raw_active)
            except ValueError as exc:
                raise KitError(str(exc)) from exc
            if active_atoms == 'off':
                raise KitError('vibrational-only requires at least one active atom')
        else:
            active_atoms = None
        mass_tokens = ask_setting('Atomic masses [amu] in XYZ order, or El=mass pairs (e.g. Ga=69.723 O=15.9994 H=1.0079)').split()
        if mass_tokens and any('=' in token for token in mass_tokens):
            masses_amu, element_masses = None, parse_element_masses(mass_tokens)
        else:
            masses_amu, element_masses = [float(m) for m in mass_tokens], None
        multiplicity = int(ask_setting('Spin multiplicity'))
        temperature = float(ask_setting('Temperature [K]; Enter uses 298.15') or '298.15')
        pressure = (float(ask_setting('Pressure [atm]; Enter uses 1') or '1')
                    if thermo_model == 'ideal-gas' else 1.0)
        scale = float(ask_setting('Shared frequency scale; Enter uses 1') or '1')
        default_low = 'grimme' if thermo_model == 'ideal-gas' else 'harmonic'
        low_prompt = ('Low-frequency treatment: grimme (default) or harmonic' if default_low == 'grimme'
                      else 'Low-frequency treatment: harmonic (default) or grimme')
        low = ask_setting(low_prompt).lower() or default_low
    except BackToReport:
        return
    except ValueError as exc:
        raise KitError('Invalid numeric Shermo setting') from exc
    if thermo_model == 'ideal-gas':
        menu.show(f'Shermo (ideal-gas) will run at {temperature:g} K, {pressure:g} atm, scale {scale:g}, {low}.')
    else:
        menu.show(f'Shermo (vibrational-only, imode=1) will run at {temperature:g} K, scale {scale:g}, {low} '
                  '(pressure unused in imode=1).')
    menu.show(f'Electronic energy source: {energy_output if energy_output is not None else "vibration footer"}')
    if active_atoms is not None:
        menu.show(f'Active Hessian atoms (1-based in full XYZ): {active_atoms}')
    if thermo_model == 'vibrational-only' and low == 'grimme':
        menu.show(f'Warning: {VIBRATIONAL_ONLY_GRIMME_WARNING}')
    if menu.ask('Confirm matching reference geometry and electronic state for all sources, and run Shermo? [y/N]: ').lower() not in {'y', 'yes'}:
        return
    data = run_shermo(report.source['path'], geometry, executable=executable, frame=frame,
                      masses_amu=masses_amu, element_masses=element_masses, multiplicity=multiplicity,
                      confirm_reference=True, temperature=temperature, pressure=pressure, scale=scale,
                      low_frequency=low, segment=report.segment, block=report.block,
                      expected_source_sha256=report.source['sha256'], energy_output=energy_output,
                      energy_segment=energy_segment, thermo_model=thermo_model, active_atoms=active_atoms)
    menu.show(f"Shermo thermochemistry ({data['thermo_model']}, imode={data['imode']}) [hartree]:")
    menu.show(f"  ZPE: {data['zero_point_energy']['value']:.6f}")
    for key, total in data['corrected_totals'].items():
        menu.show(f"  {key}: {total['value']:.7f} (correction {data['thermal_corrections'][key]['value']:+.6f})")
    for warning in data.get('warnings', ()):
        menu.show(f'Warning: {warning}')
    menu.show(data['citation'])
    if menu.ask('Export Shermo result as JSON? [y/N]: ').lower() in {'y', 'yes'}:
        path = required_path(menu, 'New Shermo JSON path')
        write_json(path, data)
        menu.show(f'Generated path: {Path(path).resolve()}')


def dos_analysis(menu):
    from .dos_results import analyze_dos, export_dos_spectrum
    first = required_path(menu, 'CP2K .pdos / .dos / .bs path')
    paths = [first]
    while True:
        raw = menu.ask('Additional .pdos path (Enter finishes; back/cancel/q): ')
        if not raw:
            break
        if raw.lower() in {'0', 'back'}:
            raise Cancelled
        paths.append(str(Path(raw).expanduser()))
    fwhm_raw = menu.ask('Broadening FWHM [eV] [0.1]: ')
    if fwhm_raw.lower() in {'0', 'back'}:
        raise Cancelled
    if not fwhm_raw:
        fwhm = 0.1
    else:
        try:
            fwhm = float(fwhm_raw)
        except ValueError as exc:
            raise KitError('Broadening FWHM must be a positive finite number') from exc
    report = analyze_dos(paths, fwhm_ev=fwhm)
    menu.show(f"DOS mode: {report['source_mode']}; points={report['points']}; zero={report['energy_zero_resolved']}")
    if report['e_fermi_ev'] is not None:
        menu.show(f"E(Fermi): {report['e_fermi_ev']:.4f} eV")
    if report['band_gap_ev'] is not None:
        menu.show(f"Estimated gap: {report['band_gap_ev']:.4f} eV ({report['gap_type']})")
    menu.show('Curves: ' + ', '.join(report['curves'].keys()))
    for warning in report.get('warnings', ()):
        menu.show(f'Warning: {warning}')
    while True:
        raw = menu.ask('Enter/0/back returns; c exports CSV+JSON; p plots PNG+CSV+JSON; d details; q exits: ').lower()
        if raw in {'', '0', 'back'}:
            return
        if raw == 'd':
            meta = {k: v for k, v in report.items() if k not in {'energy_ev', 'curves'}}
            meta['curve_columns'] = list(report['curves'].keys())
            from .io import json_text
            menu.show(json_text(meta))
        elif raw in {'c', 'p'}:
            out = required_path(menu, 'New DOS PNG path' if raw == 'p' else 'New DOS CSV path')
            written = export_dos_spectrum(out, report, plot_png=(raw == 'p'))
            for item in written:
                menu.show(f'Generated path: {item}')
        else:
            menu.show('Error: Select c, p, d, or Enter.')


def band_structure_analysis(menu):
    from .band_results import export_band_structure, parse_band_structure
    path = required_path(menu, 'CP2K .bs band-structure path')
    report = parse_band_structure(path)
    menu.show(f"Band structure: sets={report['set_count']}, k-points/spin={report['total_kpoints_per_spin']}, "
              f"bands={report['band_count']}, spin_polarized={report['spin_polarized']}")
    menu.show(f"Gap type: {report['gap_type']}; indirect={report['indirect_gap_ev']}; direct={report['direct_gap_ev']}")
    for warning in report.get('warnings', ()):
        menu.show(f'Warning: {warning}')
    while True:
        raw = menu.ask('Enter/0/back returns; c exports CSV+JSON; p plots PNG+CSV+JSON; d details; q exits: ').lower()
        if raw in {'', '0', 'back'}:
            return
        if raw == 'd':
            from .io import json_text
            menu.show(json_text({k: v for k, v in report.items() if k != 'points'}))
        elif raw in {'c', 'p'}:
            out = required_path(menu, 'New band PNG path' if raw == 'p' else 'New band CSV path')
            written = export_band_structure(out, report, plot_png=(raw == 'p'))
            for item in written:
                menu.show(f'Generated path: {item}')
        else:
            menu.show('Error: Select c, p, d, or Enter.')


def work_function_analysis(menu):
    from .workfunction import compute_work_function, export_work_function
    cube_path = required_path(menu, 'CP2K v_hartree CUBE path')
    axis = analysis_choice(menu, 'Slab normal grid axis', ('x', 'y', 'z'), 'z')
    out_raw = menu.ask('CP2K .out/.pdos path for Fermi energy (Enter to type explicit Fermi energy; 0/back returns): ')
    if out_raw.lower() in {'0', 'back'}:
        raise Cancelled
    output_file = str(Path(out_raw).expanduser()) if out_raw else None
    fermi_val = None
    fermi_unit = 'hartree'
    if output_file is None:
        fermi_raw = menu.ask('Explicit Fermi energy (0/back returns): ')
        if fermi_raw.lower() in {'back'}:
            raise Cancelled
        if not fermi_raw:
            raise KitError('Explicit Fermi energy is required when no .out/.pdos path is given')
        try:
            fermi_val = float(fermi_raw)
        except ValueError as exc:
            raise KitError('Explicit Fermi energy must be a finite number') from exc
        fermi_unit = analysis_choice(menu, 'Fermi energy unit', ('hartree', 'eV'), 'eV')
    report = compute_work_function(
        cube_path,
        axis=axis,
        output_file=output_file,
        fermi_energy=fermi_val,
        fermi_unit=fermi_unit,
    )
    menu.show(f"Mode: {report['mode']}; E_F = {report['fermi_energy_ev']:.4f} eV")
    if report['mode'] == 'dipole_corrected_dual_plateau':
        menu.show(f"Lower side: V_vac = {report['vacuum_lower_ev']:.4f} eV, Phi = {report['work_function_lower_ev']:.4f} eV")
        menu.show(f"Upper side: V_vac = {report['vacuum_upper_ev']:.4f} eV, Phi = {report['work_function_upper_ev']:.4f} eV")
        menu.show(f"Dipole step: {report['dipole_step_ev']:+.4f} eV")
    else:
        menu.show(f"V_vac = {report['vacuum_level_ev']:.4f} eV, Phi = {report['work_function_ev']:.4f} eV (std={report['vacuum_std_ev']:.4f} eV)")
    for warning in report.get('warnings', ()):
        menu.show(f'Warning: {warning}')
    while True:
        raw = menu.ask('Enter/0/back returns; c exports CSV+JSON; p plots PNG+CSV+JSON; d details; q exits: ').lower()
        if raw in {'', '0', 'back'}:
            return
        if raw == 'd':
            from .io import json_text
            menu.show(json_text({k: v for k, v in report.items() if k != 'planes'}))
        elif raw in {'c', 'p'}:
            out = required_path(menu, 'New work-function PNG path' if raw == 'p' else 'New work-function CSV path')
            written = export_work_function(out, report, plot_png=(raw == 'p'))
            for item in written:
                menu.show(f'Generated path: {item}')
        else:
            menu.show('Error: Select c, p, d, or Enter.')


def analysis(menu, action):
    if action == 'parse':
        return parse_analysis(menu)
    if action == 'match_trajectory':
        return match_trajectory_analysis(menu)
    if action == 'populations':
        return population_analysis(menu)
    if action == 'dos':
        return dos_analysis(menu)
    if action == 'band_structure':
        return band_structure_analysis(menu)
    if action == 'work_function':
        return work_function_analysis(menu)
    if action == 'cube_mo':
        return mo_analysis(menu)
    if action == 'cube_esp':
        return esp_analysis(menu)
    if action == 'plot':
        plot_analysis(menu)
        menu.ask('Enter/0/back returns; cancel/q: ')
        return
    view_action = None
    if action == 'cube_planar':
        report = planar_analysis(menu)
    elif action == 'quality':
        from .quality import quality_report
        report = quality_report(read_analysis_output(menu))
        menu.show('Success: Output parsed. Parsing success is not calculation convergence.')
        menu.show(f"Source: {report['source']['path']}")
        menu.show(f"Software: {report['software']} {report['software_version']}; project: {report['project']}")
        menu.show(f"{'Success' if report['status'] == 'passed' else 'Warning'}: Text quality status: {report['status']}")
        for segment in report['segments']:
            menu.show(f"Segment {segment['segment']}: {segment['status']}; completed={segment['completed']}; "
                      f"SCF={segment['electronic_converged']}; geometry={segment['geometry_converged']}")
            for key in ('final_energy', 'wall_time'):
                value = segment[key]
                menu.show(f"{key}: {value['value']} {value['unit']}" if value else f'{key}: Unknown')
            count = segment['optimization_step_count']
            if count > 0:
                menu.show(f'Optimization steps: {count}')
            criteria = segment['last_optimization_criteria']
            if criteria is not None:
                menu.show(f"Observed optimization steps: {segment['optimization_step_count']}; "
                          f"last criteria step={criteria['step']}; Cartesian={criteria['all_cartesian_converged']}; "
                          f"all observed={criteria['all_observed_converged']}")
                for name, item in criteria['criteria'].items():
                    menu.show(f"  {name}: value={item['value']}, limit={item['limit']} {item['unit']}; "
                              f"converged={item['converged']}")
            for reason in segment['reasons']:
                menu.show(f'Warning: {reason}')
        for warning in report['parser_warnings']:
            menu.show(f'Warning: {warning}')
        menu.show('Passed text checks do not certify physical validity. Missing exit status/forces are not inferred.')
    elif action in {'cube_check', 'cube_diff'}:
        from .cube import check_cube, diff_cubes
        first = required_path(menu, 'CUBE path')
        paths = [first]
        output = None
        if action == 'cube_diff':
            while True:
                raw = menu.ask('Fragment CUBE path (one per line); Enter finishes; back/cancel/q: ')
                if not raw:
                    if len(paths) > 1:
                        break
                    menu.show('Error: At least one fragment is required.')
                elif raw.lower() in {'0', 'back'}:
                    raise Cancelled
                else:
                    paths.append(str(Path(raw).expanduser()))
            output = Path(required_path(menu, 'New difference CUBE output path'))
        options = cube_options(menu)
        report = check_cube(first, options) if output is None else diff_cubes(paths, output, options)
        menu.show('Success: Scalar CUBE processing completed; reference-state validity is not certified.')
        if output is not None:
            for target in (output, Path(str(output)+'.json')):
                menu.show(f'Generated path: {target.resolve()}')
        else:
            menu.show(f'Source: {Path(first).resolve()}')
        # The summary is bounded; complete format/unit/hash/statistics evidence is optional.
        metadata = report.get('output', report)
        for key in ('shape', 'scalar_type', 'scalar_unit', 'length_unit'):
            if key in metadata:
                menu.show(f'{key}: {metadata[key]}')
        stats = report['statistics']
        menu.show(f"Samples: {stats['value_count']}; min={stats['minimum']}; max={stats['maximum']}")
        for key in ('integral', 'positive_integral', 'negative_integral'):
            quantity = stats[key]
            menu.show(f"{key}: {quantity['value']} {quantity['unit']} ({quantity['quantity']})")
        for warning in report['warnings']:
            menu.show(f'Warning: {warning}')
        if output is not None:
            view_action = lambda: _open_in_viewer(
                menu, lambda: view_checked_cube(output, metadata['length_unit'], iso_sign='both'))
        else:
            view_action = lambda: _view_cube_tui(menu, first, metadata['length_unit'])
    else:
        raise KitError(f'Unknown analysis action: {action}')
    optional_details(menu, report, view_action=view_action)


def export_structure(menu, path):
    output = required_path(menu, 'New extXYZ output path')
    structure = read_structure(path)
    output, sidecar, warnings = export_structure_files(structure, output)
    menu.show('Success: Structure exported; source unchanged.')
    menu.show(f'Atoms: {len(structure.symbols)}; Periodicity: {periodicity(structure)}')
    for target in (output, sidecar):
        menu.show(f'Generated path: {Path(target).resolve()}')
    for warning in warnings:
        menu.show('Warning: '+warning)
    while True:
        raw = menu.ask('Enter to return to the main menu; v opens viewer; q exits: ').lower()
        if raw in {'', '0', 'back'}:
            return
        if raw == 'v':
            _open_in_viewer(menu, lambda: view_structure(output))
        else:
            menu.show('Error: Select v or Enter.')


def run_main_menu(path=None, stdin=None, stdout=None, plain=False):
    stdin = sys.stdin if stdin is None else stdin
    stdout = sys.stdout if stdout is None else stdout
    require_terminal(stdin, stdout, 'Main menu')
    menu = Menu(stdin, stdout, plain)
    loaded, loaded_path = None, None
    if path is not None:
        try:
            loaded_path = str(Path(path).expanduser())
            loaded = read_structure(loaded_path)
        except (KitError, OSError) as exc:
            menu.show(f'Error: Cannot load initial structure: {exc}. Select another file from the menu.')
        except KeyboardInterrupt:
            menu.show('Cancelled initial load; returning to the main menu.')
    try:
        while True:
            menu.presenter.heading('\n=== cp2kkit Main menu ===')
            if loaded is None:
                menu.show('No structure loaded')
            else:
                menu.presenter.rows(structure_summary(loaded, loaded_path))
            group = None
            for i, action in enumerate(ACTIONS, 1):
                if group != action.group:
                    group = action.group
                    menu.presenter.heading(group)
                suffix = ' [Requires a structure]' if action.requires_structure and loaded is None else ''
                menu.show(f'  {i}. {action.label}{suffix}')
            menu.show('  0. Exit')
            # Interrupt at the main prompt exits; interrupts during an operation cancel it.
            raw = menu.ask(f'Select [0-{len(ACTIONS)}]: ')
            if raw == '0':
                return 0
            if raw not in {str(i) for i in range(1, len(ACTIONS)+1)}:
                menu.show('Error: Invalid menu number')
                continue
            action = ACTIONS[int(raw)-1]
            try:
                if action.id == 'load' or action.requires_structure and loaded is None:
                    selected = choose_structure(menu)
                    if selected is None:
                        continue
                    selected_path, structure = selected
                    loaded, loaded_path = structure, str(selected_path)
                    menu.show(f'Success: Structure loaded: {Path(loaded_path).resolve()}')
                    if action.id == 'load':
                        continue
                if action.id == 'details':
                    menu.presenter.rows(structure_summary(loaded, loaded_path))
                    menu.show(f'Full path: {Path(loaded_path).resolve()}')
                    optional_details(menu, loaded.to_dict(),
                                     view_action=lambda: _open_in_viewer(menu, lambda: view_structure(loaded_path)))
                elif action.id == 'generate':
                    run_interactive(loaded_path, -1, None, InputSettings(),
                                    stdin=stdin, stdout=stdout, plain=plain, parent_session=True)
                elif action.id == 'export':
                    export_structure(menu, loaded_path)
                elif action.id in ANALYSIS_GROUPS:
                    analysis_group(menu, action.id)
                elif action.id == 'vibration':
                    vibration_analysis(menu, loaded_path=loaded_path)
            except (Cancelled, KeyboardInterrupt):
                menu.show('Cancelled; returning to the main menu. Completed files, if any, are retained.')
            except (KitError, OSError) as exc:
                menu.show(f'Error: {exc}. Existing files unchanged; no unfinished output retained.')
                try:
                    menu.ask('Enter to return to the main menu; q exits: ')
                except (Cancelled, KeyboardInterrupt):
                    menu.show('Cancelled; returning to the main menu.')
    except (SessionExit, EOFError, KeyboardInterrupt, Cancelled):
        menu.show('Exited the session; completed files, if any, are retained.')
        return 0
