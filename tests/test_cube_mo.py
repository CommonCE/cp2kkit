"""Analytical synthetic MO fields; no electronic-structure calculation is run."""
import csv
import hashlib
import io
import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from cp2kkit.cli import main
from cp2kkit.cube import CubeOptions, check_cube, diff_cubes
from cp2kkit.cube_mo import analyze_mo_cube, analyze_mo_cubes, resolve_display_iso
from cp2kkit.cube_profile import planar_profile
from cp2kkit.errors import KitError, OutputExists, ParseError
from cp2kkit.structure import BOHR_TO_ANGSTROM as BOHR
from tests.test_cube import synthetic_cube
from tests.test_viewer_integration import MOCK_PNG, _make_mock_viewer, _read_invocations


class MOTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def orbital(self, name="mo.cube", values=(0.5, -0.5, -0.5, 0.5),
                title="WAVEFUNCTION 4 spin 1 i.e. HOMO - 0", **kwargs):
        path = self.root/name
        kwargs.setdefault("comments", ("-Quickstep-", title))
        path.write_text(synthetic_cube(values, **kwargs), encoding="utf-8")
        return path

    def cli(self, *args, display=''):
        return subprocess.run([sys.executable, '-m', 'cp2kkit', 'cube-mo', *map(str, args)],
                              env={**os.environ, 'DISPLAY': display}, capture_output=True, text=True, timeout=15)

    def test_cli_single_analysis_and_explicit_iso_png(self):
        path = self.orbital()
        density, planar, png, output = (self.root / name for name in ('density.cube', 'planes.csv', 'mo.png', 'mo.json'))
        log = self.root / 'invocations.jsonl'
        viewer = _make_mock_viewer(self.root, log, version='cp2kkit-viewer 0.2.2')
        result = self.cli(path, '--iso', 0.5, '--enclose-fraction', 0.7, '--write-density-cube', density,
                          '--planar-csv', planar, '--axis', 'x', '--render-png', png, '--viewer', viewer,
                          '--rot', '-30,-45,15', '--iso-palette', 'mo-gp', '-o', output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '')
        report = json.loads(output.read_text())
        self.assertEqual(report['schema_version'], '0.1.0')
        iso = report['isosurface_analysis']
        self.assertEqual((iso['requested_iso'], iso['primary_target_enclose_fraction']), (0.5, 0.7))
        self.assertEqual(report['planar_csv']['axis'], 'x')
        self.assertEqual(check_cube(density)['scalar_type'], 'orbital-density')
        for key in ('density_cube', 'planar_csv'):
            snapshot = json.loads(Path(report[key]['sidecar_path']).read_text())
            self.assertEqual(snapshot, {k: v for k, v in report.items() if k != 'rendered_png'})
        self.assertEqual(png.read_bytes(), MOCK_PNG)
        args, version_args = [entry['args'] for entry in _read_invocations(log)]
        self.assertEqual(version_args, ['--version'])
        self.assertEqual(report['rendered_png']['command'], [str(viewer), *args])
        self.assertEqual(report['rendered_png']['viewer_version'], 'cp2kkit-viewer 0.2.2')
        for flag, value in (('--iso', '0.5'), ('--iso-sign', 'both'), ('--iso-palette', 'mo-gp')):
            self.assertEqual(args[args.index(flag)+1], value)
        self.assertIn('--rot=-30,-45,15', args)
        self.assertNotIn('--overwrite', args)

        result = self.cli(path, '--view', '--viewer', viewer, display=':0')
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        args = _read_invocations(log)[-1]['args']
        self.assertEqual(float(args[args.index('--iso')+1]), report['isosurface_analysis']['default_display_iso'])
        self.assertNotIn('--iso-palette', args)
        self.assertNotIn('--render-png', args)
        calls = _read_invocations(log)
        result = self.cli(path, '--view', '--viewer', viewer)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn('DISPLAY is not set', result.stderr)
        self.assertEqual(_read_invocations(log), calls)

    def test_cli_batch_pngs_and_all_target_preflight(self):
        a = self.orbital('a.cube')
        b = self.orbital('b.cube', values=(1, 0, 0, 0))
        log = self.root / 'invocations.jsonl'
        viewer = _make_mock_viewer(self.root, log)
        render_dir = self.root / 'renders'
        foreign = self.root / 'other'
        foreign.mkdir()
        duplicate = self.orbital('other/a.cube')
        result = self.cli(a, duplicate, '--render-dir', render_dir, '--viewer', viewer)
        self.assertEqual(result.returncode, 5, result.stderr)
        self.assertFalse(render_dir.exists())
        self.assertFalse(log.exists())
        render_dir.mkdir()
        collision = render_dir / 'b.png'
        collision.symlink_to(self.root / 'missing')
        result = self.cli(a, b, '--render-dir', render_dir, '--viewer', viewer)
        self.assertEqual(result.returncode, 5, result.stderr)
        self.assertFalse((render_dir / 'a.png').exists())
        self.assertFalse(log.exists())
        collision.unlink()
        output = self.root / 'batch.json'
        output.write_text('existing')
        result = self.cli(a, b, '--render-dir', render_dir, '--viewer', viewer, '-o', output)
        self.assertEqual(result.returncode, 5, result.stderr)
        self.assertEqual(list(render_dir.iterdir()), [])
        self.assertFalse(log.exists())
        self.assertEqual(output.read_text(), 'existing')
        output.unlink()
        render_dir.rmdir()

        result = self.cli(b, a, '--render-dir', render_dir, '--viewer', viewer, '-o', output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr.count('orbital phase is arbitrary'), 2)
        orbitals = json.loads(output.read_text())['orbitals']
        calls = _read_invocations(log)[::2]
        self.assertEqual([call['args'][0] for call in calls], [str(b), str(a)])
        for orbital, call, path in zip(orbitals, calls, (b, a)):
            png = render_dir / (path.stem + '.png')
            self.assertEqual(orbital['rendered_png']['path'], str(png))
            self.assertEqual(png.read_bytes(), MOCK_PNG)
            args = call['args']
            self.assertEqual(float(args[args.index('--iso')+1]), orbital['isosurface_analysis']['default_display_iso'])

    def test_cli_rejects_replaced_inputs_for_single_and_batch_pngs(self):
        for batch in (False, True):
            for phase in ('before-launch', 'in-viewer'):
                with self.subTest(batch=batch, phase=phase):
                    case = self.root / f'{batch}-{phase}'
                    case.mkdir()
                    first = self.orbital(f'{case.name}/first.cube')
                    changed = self.orbital(f'{case.name}/changed.cube')
                    log, output = case / 'invocations.jsonl', case / 'report.json'
                    mutation = changed if phase == 'in-viewer' else None
                    viewer = _make_mock_viewer(case, log, mutate_on_render=mutation, mutate_when_primary=mutation)
                    render_dir = case / 'renders'
                    png = render_dir / 'changed.png' if batch else case / 'changed.png'
                    argv = ['cube-mo', first, changed, '--render-dir', render_dir] if batch else [
                        'cube-mo', changed, '--render-png', png]
                    argv.extend(('--viewer', viewer, '-o', output))
                    analyze = analyze_mo_cubes if batch else analyze_mo_cube

                    def analyze_then_replace(*args, **kwargs):
                        report = analyze(*args, **kwargs)
                        if phase == 'before-launch':
                            replacement = changed.with_suffix('.replacement')
                            replacement.write_bytes(changed.read_bytes() + b'\n')
                            replacement.replace(changed)
                        return report

                    with patch.dict(os.environ, {'DISPLAY': ''}), \
                         patch(f'cp2kkit.cli.{analyze.__name__}', side_effect=analyze_then_replace), \
                         redirect_stdout(io.StringIO()) as stdout, redirect_stderr(io.StringIO()) as stderr:
                        self.assertEqual(main(list(map(str, argv))), 4, stderr.getvalue())
                    self.assertIn('Primary CUBE SHA-256 mismatch', stderr.getvalue())
                    self.assertEqual(f'Wrote {png}\n' in stderr.getvalue(), phase == 'in-viewer')
                    self.assertEqual(stdout.getvalue(), '')
                    self.assertFalse(png.exists())
                    self.assertFalse(output.exists())
                    calls = [call['args'][0] for call in _read_invocations(log) if call['args'] != ['--version']]
                    expected = ([str(first)] if batch else []) + ([str(changed)] if phase == 'in-viewer' else [])
                    self.assertEqual(calls, expected)
                    if batch:
                        self.assertEqual(list(render_dir.iterdir()), [render_dir / 'first.png'])
                        self.assertEqual((render_dir / 'first.png').read_bytes(), MOCK_PNG)

    def test_cli_view_preflights_display_before_any_outputs(self):
        path = self.orbital()
        for render in (('--render-png', self.root / 'mo.png'), ('--render-dir', self.root / 'renders')):
            with self.subTest(render=render):
                result = self.cli(path, '--view', '--write-density-cube', self.root / 'density.cube',
                                  '--planar-csv', self.root / 'planes.csv', '-o', self.root / 'report.json', *render)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn('DISPLAY is not set', result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertEqual(set(self.root.iterdir()), {path})

    def test_cli_late_view_failure_preserves_published_analysis(self):
        path = self.orbital()
        output, table = self.root / 'report.json', self.root / 'planes.csv'
        viewer = _make_mock_viewer(self.root, self.root / 'invocations.jsonl', exit_code=1, stderr_msg='cannot connect')
        result = self.cli(path, '--view', '--viewer', viewer, '--planar-csv', table, '-o', output, display=':0')
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn('cannot connect', result.stderr)
        self.assertTrue(table.is_file())
        self.assertEqual(json.loads(output.read_text()), json.loads(table.with_suffix('.csv.json').read_text()))

    def test_peak_display_iso_is_separate_from_probability_estimate(self):
        path = self.orbital(values=[0]*7+[1], shape=(2, 2, 2))
        report = analyze_mo_cubes([path])
        orbital = report['orbitals'][0]
        iso = orbital['isosurface_analysis']
        self.assertEqual(iso['primary_recommended_iso'], 1.0)
        self.assertEqual(iso['default_display_iso'], 0.99)
        self.assertIs(iso['default_display_iso_adjusted'], True)
        self.assertEqual(report['summary'][0]['default_display_iso'], 0.99)
        self.assertTrue(any('display isovalue was adjusted' in warning for warning in orbital['warnings']))

        log = self.root / 'invocations.jsonl'
        viewer = _make_mock_viewer(self.root, log)
        for index, (extra, expected) in enumerate((((), '0.99'), (('--iso', '1.0'), '1.0'))):
            with self.subTest(extra=extra):
                result = self.cli(path, '--viewer', viewer, '--render-png', self.root / f'mo-{index}.png', *extra)
                self.assertEqual(result.returncode, 0, result.stderr)
                args = _read_invocations(log)[2*index]['args']
                self.assertEqual(args[args.index('--iso')+1], expected)

    def test_cli_sign_aware_png_and_view_thresholds(self):
        log = self.root / 'invocations.jsonl'
        viewer = _make_mock_viewer(self.root, log)
        for sign, small_lobe, large_lobe in (('pos', 0.2, -1), ('neg', -0.2, 1)):
            path = self.orbital(f'{sign}.cube', values=[0]*6+[small_lobe, large_lobe], shape=(2, 2, 2))
            missing = self.orbital(f'missing-{sign}.cube', values=[0]*7+[large_lobe], shape=(2, 2, 2))
            cases = [
                (path, sign, None, 0.1, 'sign_adjusted_default_display_iso'),
                (path, 'both', None, 0.99, 'default_display_iso'),
                (missing, sign, None, None, 'none'),
            ]
            if sign == 'pos':
                cases.extend((path, sign, iso, float(iso), 'explicit') for iso in ('0.99', '2', '0.1'))
            for index, (cube, iso_sign, explicit, expected, source) in enumerate(cases):
                with self.subTest(sign=iso_sign, cube=cube.name, explicit=explicit):
                    extra = [] if iso_sign == 'both' else ['--iso-sign', iso_sign]
                    if explicit is not None:
                        extra.extend(['--iso', explicit])
                    if index == 0:
                        extra.append('--view')
                    start = len(_read_invocations(log))
                    result = self.cli(cube, '--viewer', viewer, '--render-png', self.root / f'{sign}-{index}.png',
                                      *extra, display=':0' if index == 0 else '')
                    self.assertEqual(result.returncode, 0, result.stderr)
                    report = json.loads(result.stdout)
                    analysis = report['isosurface_analysis']
                    self.assertEqual(analysis['primary_recommended_iso'], 1.0)
                    self.assertEqual(analysis['default_display_iso'], 0.99)
                    opposite = 'neg' if sign == 'pos' else 'pos'
                    self.assertEqual(analysis['default_display_iso_by_sign'],
                                     {'both': 0.99, sign: None if cube == missing else 0.1, opposite: 0.5})
                    self.assertEqual(analysis['requested_iso'], None if explicit is None else expected)
                    png = report['rendered_png']
                    self.assertEqual((png['iso'], png['iso_sign'], png['iso_source']), (expected, iso_sign, source))
                    sign_warnings = [warning for warning in report['warnings'] if f'--iso-sign {sign}' in warning]
                    if expected is None or source == 'sign_adjusted_default_display_iso':
                        self.assertEqual(len(sign_warnings), 1)
                        warning = sign_warnings[0]
                        if expected is None:
                            self.assertIn(f'No drawable {sign} lobe', warning)
                            self.assertIn('no default isovalue was passed to the viewer', warning)
                        else:
                            self.assertIn('adjusted to 0.1 bohr^(-3/2)', warning)
                            self.assertIn('the probability estimate is unchanged', warning)
                        self.assertEqual(result.stderr.count(f'WARNING: {warning}'), 1)
                    else:
                        self.assertEqual(sign_warnings, [])
                        self.assertNotIn(f'--iso-sign {sign}', result.stderr)
                    calls = [call['args'] for call in _read_invocations(log)[start:] if call['args'] != ['--version']]
                    self.assertEqual(len(calls), 2 if index == 0 else 1)
                    for args in calls:
                        self.assertEqual(args[args.index('--iso-sign')+1], iso_sign)
                        if expected is None:
                            self.assertNotIn('--iso', args)
                        else:
                            self.assertEqual(float(args[args.index('--iso')+1]), expected)

    def test_cli_batch_uses_each_orbital_sign_default(self):
        paths = [self.orbital(f'orbital-{i}.cube', values=[0]*6+[peak, -1], shape=(2, 2, 2))
                 for i, peak in enumerate((0.2, 0.4))]
        log = self.root / 'invocations.jsonl'
        viewer = _make_mock_viewer(self.root, log)
        result = self.cli(*paths, '--render-dir', self.root / 'renders', '--iso-sign', 'pos', '--viewer', viewer)
        self.assertEqual(result.returncode, 0, result.stderr)
        orbitals = json.loads(result.stdout)['orbitals']
        calls = _read_invocations(log)[::2]
        self.assertEqual([call['args'][0] for call in calls], [str(path) for path in paths])
        for orbital, call, expected in zip(orbitals, calls, (0.1, 0.2)):
            png = orbital['rendered_png']
            self.assertEqual((png['iso'], png['iso_sign'], png['iso_source']),
                             (expected, 'pos', 'sign_adjusted_default_display_iso'))
            args = call['args']
            self.assertEqual(float(args[args.index('--iso')+1]), expected)

    def test_constant_field_has_no_default_display_iso(self):
        path = self.orbital(values=[1]*4)
        report = analyze_mo_cube(path)
        iso = report['isosurface_analysis']
        self.assertEqual(iso['primary_recommended_iso'], 1.0)
        self.assertIsNone(iso['default_display_iso'])
        self.assertEqual(iso['default_display_iso_by_sign'], {'both': None, 'pos': None, 'neg': None})
        self.assertIs(iso['default_display_iso_adjusted'], True)
        self.assertTrue(any('field is constant' in warning for warning in report['warnings']))

        log = self.root / 'invocations.jsonl'
        viewer = _make_mock_viewer(self.root, log)
        result = self.cli(path, '--viewer', viewer, '--view', display=':0')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('--iso', _read_invocations(log)[0]['args'])

    def test_adjacent_binary64_values_have_no_default_display_iso(self):
        path = self.orbital(values=[1] * 7 + [1.0000000000000002], shape=(2, 2, 2))
        report = analyze_mo_cube(path)
        iso = report['isosurface_analysis']
        self.assertEqual(iso['primary_recommended_iso'], 1.0)
        self.assertIsNone(iso['default_display_iso'])
        self.assertEqual(iso['default_display_iso_by_sign'], {'both': None, 'pos': None, 'neg': None})
        self.assertIs(iso['default_display_iso_adjusted'], True)
        self.assertTrue(any('No strictly interior binary64 default display isovalue' in w for w in report['warnings']))

    def test_scaled_participation_volume_for_tiny_and_large_amplitudes(self):
        for values, norm, volume in (([0] * 7 + [1e-82], 1e-164, 1.0),
                                     ([1e150] * 8, 8e300, 8.0),
                                     ([0] * 6 + [5e149, -1e150], 1.25e300, 1.25**2 / 1.0625)):
            with self.subTest(values=values):
                path = self.orbital(values=values, shape=(2, 2, 2))
                report = analyze_mo_cube(path)
                self.assertAlmostEqual(report['normalization']['l2_norm'] / norm, 1.0)
                self.assertAlmostEqual(report['localization']['inverse_participation_volume_bohr3'], volume)

    def test_smooth_normalized_field_keeps_drawable_estimate(self):
        # A centered linear field with sum of squares equal to one on a unit grid.
        values = [v/math.sqrt(28) for v in (-3, -2, -1, 0, 0, 1, 2, 3)]
        path = self.orbital(values=values, shape=(2, 2, 2))
        report = analyze_mo_cube(path)
        self.assertAlmostEqual(report['normalization']['l2_norm'], 1)
        iso = report['isosurface_analysis']
        self.assertIs(iso['default_display_iso_adjusted'], False)
        self.assertEqual(iso['default_display_iso'], iso['primary_recommended_iso'])
        self.assertLess(iso['default_display_iso'], max(values))
        for sign in ('both', 'pos', 'neg'):
            self.assertEqual(resolve_display_iso(report, sign),
                             (iso['primary_recommended_iso'], 'primary_recommended_iso', None))

    def test_cli_rejects_incompatible_options(self):
        a, b = self.orbital('a.cube'), self.orbital('b.cube')
        for args in ((a, b, '--view'), (a, b, '--render-png', 'mo.png'), (a, b, '--planar-csv', 'profile.csv'),
                     (a, b, '--write-density-cube', 'density.cube'), (a, '--iso-style', 'solid'),
                     (a, '--viewer', 'viewer'), (a, '--light'), (a, '--width', 640),
                     (a, '--render-dir', 'render', '--render-png', 'mo.png')):
            with self.subTest(args=args):
                result = self.cli(*args)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn('require' if '--render-dir' not in args else 'mutually exclusive', result.stderr)

    def test_report_for_normalized_signed_amplitude(self):
        report = analyze_mo_cube(self.orbital(), iso=0.5)
        self.assertEqual(report["schema_version"], "0.1.0")
        self.assertEqual(report["operation"], "mo_cube_analysis")
        self.assertFalse(report["validation"]["virtual_convergence_verified"])
        amp = report["amplitude_statistics"]
        self.assertEqual((amp["value_count"], amp["minimum"], amp["maximum"], amp["max_abs"]), (4, -0.5, 0.5, 0.5))
        self.assertEqual(amp["signed_integral"]["quantity"], "raw_numerical_integral")
        self.assertEqual(amp["signed_integral"]["value"], 0)
        norm = report["normalization"]
        self.assertTrue(norm["phase_arbitrary"])
        self.assertTrue(norm["within_tolerance"])
        self.assertEqual(norm["l2_norm"], 1.0)
        for field in ("positive_lobe_weight", "negative_lobe_weight", "positive_fraction", "negative_fraction"):
            self.assertEqual(norm[field], 0.5)
        loc = report["localization"]
        self.assertEqual(loc["inverse_participation_volume_bohr3"], 4)
        self.assertAlmostEqual(loc["inverse_participation_volume_angstrom3"], 4*BOHR**3)
        for actual, expected in zip(loc["raw_grid_centroid_angstrom"], (BOHR/2, 0, BOHR/2)):
            self.assertAlmostEqual(actual, expected)
        for actual, expected in zip(loc["raw_grid_std_angstrom"], (BOHR/2, 0, BOHR/2)):
            self.assertAlmostEqual(actual, expected)
        self.assertAlmostEqual(loc["raw_grid_rms_radius_angstrom"], BOHR/math.sqrt(2))
        iso = report["isosurface_analysis"]
        self.assertEqual((iso["enclosed_fraction"], iso["enclosed_probability"]), (1, 1))
        self.assertEqual((iso["positive_voxel_count"], iso["negative_voxel_count"]), (2, 2))
        self.assertAlmostEqual(iso["enclosed_volume_angstrom3"], 4*BOHR**3)
        self.assertEqual(iso["primary_target_enclose_fraction"], 0.85)
        self.assertLessEqual(iso["primary_recommended_iso"], 0.5)
        self.assertGreater(iso["primary_recommended_iso"], 0.49)
        self.assertIs(iso["default_display_iso_adjusted"], False)
        self.assertEqual(iso["default_display_iso"], iso["primary_recommended_iso"])
        self.assertEqual(iso["recommended_isosurfaces"][0]["method"], "log_histogram_estimate")
        self.assertTrue(any("periodic" in warning for warning in report["warnings"]))

    def test_shift_invariance_phase_and_target(self):
        a = self.orbital("a.cube", values=(1, 0, 0, -0.5), shape=(4, 1, 1))
        b = self.orbital("b.cube", values=(0.5, -1, 0, 0), shape=(4, 1, 1))
        ma, mb = (analyze_mo_cube(path, iso=0.75, target_enclose_fraction=0.7, enclose_fractions=(0.99,)) for path in (a, b))
        self.assertAlmostEqual(ma["localization"]["inverse_participation_volume_bohr3"], 1.25**2/1.0625)
        self.assertEqual(ma["localization"]["inverse_participation_volume_bohr3"],
                         mb["localization"]["inverse_participation_volume_bohr3"])
        self.assertNotEqual(ma["localization"]["raw_grid_rms_radius_angstrom"], mb["localization"]["raw_grid_rms_radius_angstrom"])
        self.assertFalse(ma["normalization"]["within_tolerance"])
        self.assertEqual(ma["normalization"]["positive_fraction"], mb["normalization"]["negative_fraction"])
        iso = ma["isosurface_analysis"]
        self.assertEqual(iso["enclosed_fraction"], 0.8)
        self.assertEqual(iso["primary_recommended_iso"], 1.0)
        self.assertLessEqual(iso["recommended_isosurfaces"][0]["iso"], 0.5)

    def test_zero_and_histogram_underflow(self):
        r = analyze_mo_cube(self.orbital(values=(0,)*4), iso=1)
        self.assertEqual(r["normalization"]["l2_norm"], 0)
        self.assertIsNone(r["normalization"]["negative_fraction"])
        self.assertTrue(all(v is None for v in r["localization"].values()))
        self.assertIsNone(r["isosurface_analysis"]["primary_recommended_iso"])
        self.assertEqual(r["isosurface_analysis"]["enclosed_probability"], 0)
        for amplitude, expected in ((1e-12, None), (1e4, 1000)):
            with self.subTest(amplitude=amplitude):
                report = analyze_mo_cube(self.orbital(values=(amplitude,)*4))
                self.assertEqual(report["isosurface_analysis"]["primary_recommended_iso"], expected)

    def test_cp2k_raw_title_quirks_and_batch_order(self):
        cases = (("WAVEFUNCTION 3 spin 2 i.e. HOMO - -1", "occupied", "-", -1, True),
                 ("WAVEFUNCTION 5 spin 1 i.e. LUMO + 8", "unoccupied", "+", 8, True),
                 ("WAVEFUNCTION 5 spin 2 i.e. LUMO + -2", "unoccupied", "+", -2, True),
                 ("WAVEFUNCTION 6 spin 1 i.e. LUMO + 1", "unoccupied", "+", 1, False),
                 ("WAVEFUNCTION 1 spin 1", None, None, None, False))
        paths = [self.orbital(f"{i}.cube", title=case[0]) for i, case in enumerate(cases)]
        batch = analyze_mo_cubes(paths, enclose_fractions=iter((0.70, 0.90)))
        self.assertEqual([r["input"]["source"]["path"] for r in batch["orbitals"]], [str(p) for p in paths])
        self.assertEqual([r["input_index"] for r in batch["summary"]], [4, 1, 3, 0, 2])
        for result, (_, kind, operator, offset, quirk) in zip(batch["orbitals"], cases):
            header = result["orbital_header"]
            self.assertEqual(header["frontier_kind"], kind)
            self.assertEqual(header["raw_operator"], operator)
            self.assertEqual(header["raw_offset"], offset)
            self.assertIs(header["cp2k_offset_quirk"], quirk)
        self.assertEqual(batch["orbitals"][0]["orbital_header"]["raw_frontier_label"], "HOMO")
        self.assertEqual(batch["orbitals"][0]["isosurface_analysis"]["primary_target_enclose_fraction"], 0.70)

    def test_density_round_trip_and_skew_angstrom_planes(self):
        vectors = ((BOHR, 0, 0), (BOHR, 2*BOHR, 0), (0, BOHR, 3*BOHR))
        opts = CubeOptions(dialect="signed", scalar_type="orbital-amplitude", scalar_unit="bohr^(-3/2)")
        path = self.orbital(values=(0.5, 0, -0.5, 0), shape=(-2, -1, -2), vectors=vectors,
                            origin=(0, 0, BOHR), comments=("untagged", "synthetic amplitude"))
        density, table = self.root/"orbital-density.cube", self.root/"planes.csv"
        r = analyze_mo_cube(path, options=opts, write_density_cube=density, planar_csv=table)
        check = check_cube(density)
        self.assertEqual(check["scalar_type"], "orbital-density")
        self.assertEqual(check["length_unit"], "angstrom")
        integral = check["statistics"]["integral"]
        self.assertEqual((integral["quantity"], integral["unit"]), ("orbital_probability", "dimensionless"))
        self.assertAlmostEqual(integral["value"], 3)
        with table.open(newline="", encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 2)
        self.assertAlmostEqual(float(rows[1]["distance_angstrom"]), 4*BOHR)
        self.assertAlmostEqual(float(rows[0]["mean_orbital_density_per_angstrom3"]), 0.25/BOHR**3)
        self.assertAlmostEqual(float(rows[0]["slab_probability"]), 3)
        self.assertAlmostEqual(float(rows[1]["cumulative_probability"]), 3)
        for key, output in (("density_cube", density), ("planar_csv", table)):
            meta = r[key]
            self.assertEqual(meta["sha256"], hashlib.sha256(output.read_bytes()).hexdigest())
            self.assertEqual(meta["size_bytes"], output.stat().st_size)
            self.assertEqual(json.loads(Path(meta["sidecar_path"]).read_text()), r)
        with self.assertRaises(KitError):
            planar_profile(density)
        with self.assertRaises(KitError):
            diff_cubes([density, density], self.root/"diff.cube")

    def test_invalid_inputs_and_parse_rollback(self):
        path = self.orbital()
        for kwargs in ({"iso": 0}, {"iso": math.inf}, {"enclose_fractions": [1]}, {"enclose_fractions": None},
                       {"target_enclose_fraction": math.nan}, {"norm_atol": -1}, {"norm_atol": math.inf},
                       {"planar_axis": "xyz"}, {"options": CubeOptions(scalar_unit="bohr^(-3)")}):
            with self.subTest(kwargs=kwargs), self.assertRaises(KitError):
                analyze_mo_cube(path, **kwargs)
        with self.assertRaises(KitError):
            analyze_mo_cube(self.orbital(title="ELECTRON DENSITY"))
        generic = self.orbital(shape=(-2, -1, -2), comments=("generic", "unknown"))
        with self.assertRaises(KitError):
            analyze_mo_cube(generic, options=CubeOptions(scalar_type="orbital-amplitude", scalar_unit="bohr^(-3/2)"))
        with self.assertRaises(KitError):
            analyze_mo_cubes([])
        out, csv_path = self.root/"density.cube", self.root/"planar.csv"
        with patch("cp2kkit.cube_profile.MAX_PLANES", 1), self.assertRaisesRegex(KitError, "exceeds 1 planes"):
            analyze_mo_cube(self.orbital(), planar_csv=csv_path)
        for values in ((0.5, 0.5), (0.5, 0.5, 0.5, 0.5, 2), ("nan",)*4, (1e160,)*4):
            broken = self.orbital(values=values)
            with self.subTest(values=values), self.assertRaises(ParseError):
                analyze_mo_cube(broken, write_density_cube=out, planar_csv=csv_path)
            self.assertEqual(list(self.root.iterdir()), [broken])

    def test_output_collision_and_publication_race(self):
        path = self.orbital()
        out, table = self.root/"density.cube", self.root/"planar.csv"
        sidecar = table.with_suffix(".csv.json")
        with self.assertRaises(OutputExists):
            analyze_mo_cube(path, write_density_cube=path)
        original_link = os.link

        def race(source, target):
            if target == sidecar:
                sidecar.write_text("other writer", encoding="utf-8")
            original_link(source, target)

        with patch("cp2kkit.io.os.link", side_effect=race), self.assertRaises(OutputExists):
            analyze_mo_cube(path, write_density_cube=out, planar_csv=table)
        self.assertEqual(sidecar.read_text(), "other writer")
        with self.assertRaises(OutputExists):
            analyze_mo_cube(path, write_density_cube=out, planar_csv=table)
        self.assertEqual(set(self.root.iterdir()), {path, sidecar})
