"""Synthetic ESP grids and analytic surfaces; no CP2K runtime is exercised."""
import csv
import hashlib
import io
import itertools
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

from cp2kkit import cube_esp
from cp2kkit.cli import main
from cp2kkit.cube import CubeOptions, check_cube, diff_cubes
from cp2kkit.cube_esp import analyze_esp_cube
from cp2kkit.cube_profile import planar_profile
from cp2kkit.errors import KitError, OutputExists, ParseError
from cp2kkit.structure import BOHR_TO_ANGSTROM as BOHR
from tests.test_cube import synthetic_cube
from tests.test_viewer_integration import MOCK_PNG, _make_mock_viewer, _read_invocations


class ESPTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def cube(self, name, values, title="HARTREE POTENTIAL", **kwargs):
        path = self.root/name
        kwargs.setdefault("comments", ("-Quickstep-", title))
        path.write_text(synthetic_cube(values, **kwargs), encoding="utf-8")
        return path

    def cli(self, *args, display=''):
        return subprocess.run([sys.executable, '-m', 'cp2kkit', 'cube-esp', *map(str, args)],
                              env={**os.environ, 'DISPLAY': display}, capture_output=True, text=True, timeout=15)

    def test_cli_raw_vs_converted_color_mapping(self):
        pot = self.cube('raw.cube', [1, -2] * 4, shape=(2, 2, 2))
        dens = self.cube('rho.cube', [0] * 4 + [0.01] * 4, 'ELECTRON DENSITY', shape=(2, 2, 2))
        log = self.root / 'invocations.jsonl'
        viewer = _make_mock_viewer(self.root, log, version='cp2kkit-viewer 0.2.2')
        common = [pot, '--density-cube', dens, '--density-iso', 0.002, '--viewer', viewer]
        result = self.cli(*common, '--view', '--color-range', '-1.5:1.5', '--colorbar-label', 'ESP (au)', display=':0')
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['applied_sign_factor'], -1)
        self.assertGreater(report['surface_analysis']['triangle_count'], 0)
        raw = _read_invocations(log)[0]['args']
        self.assertEqual(raw[0], str(dens))
        self.assertIn('--flip-color-sign', raw)
        self.assertIn('--color-range=-1.5:1.5', raw)
        for flag, value in (('--color-cube', str(pot)), ('--iso', '0.002'), ('--iso-sign', 'pos'),
                            ('--colormap', 'rwb'), ('--cube-length-unit', 'bohr'), ('--colorbar-label', 'ESP (au)')):
            self.assertEqual(raw[raw.index(flag)+1], value)

        esp, png, output = (self.root / name for name in ('converted.cube', 'esp.png', 'report.json'))
        result = self.cli(*common, '--write-esp-cube', esp, '--esp-unit', 'V', '--render-png', png,
                          '--color-symmetric', '--colormap', 'coolwarm', '--no-colorbar', '-o', output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '')
        report = json.loads(output.read_text())
        self.assertEqual(report['schema_version'], '0.1.0')
        self.assertEqual(report['converted_statistics']['unit'], 'eV/e')
        self.assertEqual(report['applied_sign_factor'], -1)
        self.assertEqual(png.read_bytes(), MOCK_PNG)
        converted = _read_invocations(log)[1]['args']
        self.assertEqual(report['rendered_png']['command'], [str(viewer), *converted])
        self.assertEqual(converted[converted.index('--color-cube')+1], str(esp))
        self.assertEqual(converted[converted.index('--colormap')+1], 'coolwarm')
        for flag in ('--color-symmetric', '--no-colorbar'):
            self.assertIn(flag, converted)
        for flag in ('--flip-color-sign', '--overwrite', '--colorbar-label'):
            self.assertNotIn(flag, converted)

    def test_cli_mixed_units_stage_raw_and_converted_colors(self):
        shape = (2, 2, 2)
        potential = self.cube('raw.cube', [1, -2] * 4, shape=shape, comments=('Generic', 'Potential'),
                              vectors=((BOHR, 0, 0), (0, BOHR, 0), (0, 0, BOHR)))
        density = self.cube('rho.cube', [0] * 4 + [2] * 4, 'ELECTRON DENSITY', shape=shape)
        output = self.root / 'converted.cube'
        log = self.root / 'invocations.jsonl'
        viewer = _make_mock_viewer(self.root, log, version='cp2kkit-viewer 0.2.1')
        common = (potential, '--length-unit', 'angstrom', '--potential-convention', 'cp2k-v-hartree',
                  '--density-cube', density, '--density-iso', '1', '--viewer', viewer)
        for convert in (False, True):
            with self.subTest(convert=convert):
                extra = ('--write-esp-cube', output, '--render-png', self.root / 'esp.png') if convert else ('--view',)
                result = self.cli(*common, *extra, display='' if convert else ':0')
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertAlmostEqual(report['surface_analysis']['total_area_angstrom2'], BOHR**2)
                call = _read_invocations(log)[int(convert)]
                args = call['args']
                self.assertEqual(args[0], str(density))
                self.assertEqual(args[args.index('--cube-length-unit')+1], 'bohr')
                self.assertEqual('--flip-color-sign' in args, not convert)
                color = Path(args[args.index('--color-cube')+1])
                self.assertNotIn(color, (potential, output))
                self.assertFalse(color.parent.exists())
                rows = bytes.fromhex(call['color_hex']).splitlines(keepends=True)
                original = (output if convert else potential).read_bytes().splitlines(keepends=True)
                self.assertEqual(rows[:2], [b'cp2kkit viewer-color-cube\n',
                                           b'length_unit=angstrom; OUTER LOOP: X, MIDDLE LOOP: Y, INNER LOOP: Z\n'])
                self.assertEqual(rows[2:6], [original[2], *(b'-' + row for row in original[3:6])])
                self.assertEqual(rows[6:], original[6:])
                self.assertEqual([float(v) for row in rows[7:] for v in row.split()],
                                 ([-1, 2] if convert else [1, -2]) * 4)

    def test_cli_standalone_headless_esp_and_protected_outputs(self):
        pot = self.cube('raw.cube', [1, -2, 3, -4])
        log = self.root / 'invocations.jsonl'
        viewer = _make_mock_viewer(self.root, log)
        png = self.root / 'esp.png'
        output = self.root / 'report.json'
        output.symlink_to(self.root / 'missing')
        args = [pot, '--render-png', png, '--viewer', viewer]
        for extra in (('-o', output), ('-o', png)):
            result = self.cli(*args, *extra)
            self.assertEqual(result.returncode, 5, result.stderr)
            self.assertFalse(png.exists())
            self.assertFalse(log.exists())
        png.write_bytes(b'keep me')
        result = self.cli(*args)
        self.assertEqual(result.returncode, 5, result.stderr)
        self.assertEqual(png.read_bytes(), b'keep me')
        self.assertFalse(log.exists())
        png.unlink()
        result = self.cli(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        call = _read_invocations(log)[0]['args']
        self.assertEqual(call[0], str(pot))
        self.assertEqual(call[call.index('--iso-sign')+1], 'both')
        self.assertNotIn('--color-cube', call)
        self.assertIn('--flip-color-sign', call)
        self.assertEqual(report['rendered_png']['path'], str(png))

    def test_cli_rejects_post_analysis_changes_to_each_render_input(self):
        for mapped, converted, changed in ((False, False, 'raw'), (True, False, 'density'),
                                           (True, False, 'raw'), (False, True, 'converted'),
                                           (True, True, 'converted')):
            with self.subTest(mapped=mapped, converted=converted, changed=changed):
                pot = self.cube('raw.cube', [-1] * 8, shape=(2, 2, 2))
                density = self.cube('rho.cube', [0] * 4 + [2] * 4, 'ELECTRON DENSITY', shape=(2, 2, 2))
                out, png, report_path, log = (self.root / name for name in
                                              ('converted.cube', 'esp.png', 'report.json', 'invocations.jsonl'))
                viewer = _make_mock_viewer(self.root, log)
                changed_path = {'raw': pot, 'density': density, 'converted': out}[changed]

                def analyze_then_change(*args, **kwargs):
                    report = analyze_esp_cube(*args, **kwargs)
                    with changed_path.open('ab') as stream:
                        stream.write(b'\n')
                    return report

                argv = ['cube-esp', pot, '--render-png', png, '--viewer', viewer, '-o', report_path]
                if mapped:
                    argv.extend(('--density-cube', density, '--density-iso', '1'))
                if converted:
                    argv.extend(('--write-esp-cube', out))
                with patch('cp2kkit.cli.analyze_esp_cube', side_effect=analyze_then_change), \
                     redirect_stdout(io.StringIO()) as stdout, redirect_stderr(io.StringIO()) as stderr:
                    self.assertEqual(main(list(map(str, argv))), 4, stderr.getvalue())
                self.assertIn('CUBE SHA-256 mismatch', stderr.getvalue())
                self.assertEqual(stdout.getvalue(), '')
                self.assertFalse(any(path.exists() for path in (png, report_path, log)))
                if converted:
                    sidecar = out.with_suffix('.cube.json')
                    snapshot = json.loads(sidecar.read_text())
                    self.assertNotIn('rendered_png', snapshot)
                    self.assertEqual(snapshot['esp_cube']['sha256'], hashlib.sha256(out.read_bytes()[:-1]).hexdigest())
                    out.unlink()
                    sidecar.unlink()

    def test_cli_view_preflights_display_before_any_outputs(self):
        pot = self.cube('raw.cube', [1, -2, 3, -4])
        result = self.cli(pot, '--view', '--write-esp-cube', self.root / 'esp.cube',
                          '--planar-csv', self.root / 'planes.csv', '--render-png', self.root / 'esp.png',
                          '-o', self.root / 'report.json')
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn('DISPLAY is not set', result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(set(self.root.iterdir()), {pot})

    def test_cli_viewer_density_iso_uses_native_scalar_unit(self):
        pot = self.cube('raw.cube', [1, -2] * 4, shape=(2, 2, 2))
        density = self.cube('rho.cube', [0] * 4 + [1] * 4, shape=(2, 2, 2),
                            comments=('generic', 'density'))
        log = self.root / 'invocations.jsonl'
        viewer = _make_mock_viewer(self.root, log)
        result = self.cli(pot, '--density-cube', density, '--density-scalar-type', 'electron-density',
                          '--density-scalar-unit', 'e/angstrom^3', '--density-iso', 0.002,
                          '--view', '--viewer', viewer, display=':0')
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['surface_analysis']['density_iso_e_per_bohr3'], 0.002)
        args = _read_invocations(log)[0]['args']
        self.assertAlmostEqual(float(args[args.index('--iso')+1]), 0.002 / BOHR**3)

    def test_cli_invalid_density_and_viewer_combinations(self):
        pot = self.cube('raw.cube', [1, -2, 3, -4])
        for args, expected in (
                (('--density-dialect', 'auto'), '--density-cube'),
                (('--density-length-unit', 'bohr'), '--density-cube'),
                (('--density-scalar-type', 'auto'), '--density-cube'),
                (('--density-scalar-unit', 'auto'), '--density-cube'),
                (('--viewer', 'mock'), '--view or --render-png'),
                (('--color-symmetric',), '--view or --render-png'),
                (('--no-axes',), '--view or --render-png'),
                (('--view', '--color-symmetric', '--color-range=-1:1'), 'mutually exclusive')):
            with self.subTest(args=args):
                result = self.cli(pot, *args)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(expected, result.stderr)

    def test_sign_unit_conversion_roundtrip_and_reporting(self):
        path = self.cube("native.cube", [1, -2, 3, -4])
        phys, electron = self.root/"esp.cube", self.root/"electron.cube"
        r = analyze_esp_cube(path, esp_unit="V", write_esp_cube=phys)
        self.assertEqual(r["operation"], "esp_cube_analysis")
        self.assertEqual(r["schema_version"], "0.1.0")
        self.assertFalse(r["validation"]["work_function_verified"])
        self.assertFalse(r["validation"]["all_electron_nuclear_esp"])
        self.assertEqual(r["input"]["potential_convention"], {"convention": "cp2k-v-hartree", "physical_esp_sign_factor": -1,
                                                              "sign_conversion_applied": False})
        self.assertTrue(any("GTH" in warning for warning in r["warnings"]))
        self.assertEqual(r["applied_sign_factor"], -1)
        raw = r["raw_statistics"]
        self.assertEqual((raw["minimum"], raw["maximum"], raw["mean"], raw["unit"], raw["value_count"]), (-4, 3, -0.5, "hartree/e", 4))
        self.assertAlmostEqual(raw["std"], math.sqrt(7.25))
        ev, kcal = 27.211386245988, 627.5094740631
        self.assertEqual(r["unit_conversion_factor"], ev)
        conv = r["converted_statistics"]
        for key, expected in (("minimum", -3*ev), ("maximum", 4*ev), ("mean", 0.5*ev), ("std", math.sqrt(7.25)*ev)):
            self.assertAlmostEqual(conv[key], expected)
        self.assertEqual(conv["unit"], "eV/e")
        self.assertEqual(json.loads(Path(r["esp_cube"]["sidecar_path"]).read_text()), r)
        self.assertEqual(r["esp_cube"]["sha256"], hashlib.sha256(phys.read_bytes()).hexdigest())
        check = check_cube(phys)
        self.assertEqual(check["scalar_type"], "physical-esp")
        self.assertEqual(check["potential_convention"], {"convention": "physical-esp", "physical_esp_sign_factor": 1,
                                                        "sign_conversion_applied": True})
        self.assertEqual(check["statistics"]["integral"]["quantity"], "raw_numerical_integral")
        unchanged = self.root/"unchanged-esp.cube"
        r = analyze_esp_cube(phys, esp_unit="V", write_esp_cube=unchanged)
        self.assertEqual(r["applied_sign_factor"], 1)
        self.assertIs(check_cube(unchanged)["potential_convention"]["sign_conversion_applied"], False)
        r = analyze_esp_cube(phys, output_convention="electron-potential", esp_unit="kcal/mol", write_esp_cube=electron)
        self.assertEqual(r["applied_sign_factor"], -1)
        self.assertEqual(r["unit_conversion_factor"], kcal/ev)
        self.assertAlmostEqual(r["converted_statistics"]["minimum"], -4*kcal)
        self.assertEqual(r["converted_statistics"]["unit"], "kcal/mol")
        self.assertEqual(check_cube(electron)["potential_convention"], {
            "convention": "electron-potential", "physical_esp_sign_factor": -1, "sign_conversion_applied": True})
        self.assertAlmostEqual(analyze_esp_cube(electron)["converted_statistics"]["maximum"], 4)
        r = analyze_esp_cube(path, output_convention="electron-potential")
        self.assertEqual((r["applied_sign_factor"], r["converted_statistics"]["unit"]), (1, "hartree"))
        for output in (phys, electron):
            with self.assertRaises(KitError):
                planar_profile(output)
            with self.assertRaises(KitError):
                diff_cubes([output, output], self.root/"no.cube")

    def test_explicit_conventions_and_parameters(self):
        generic = self.cube("generic.cube", [1]*4, comments=("generic", "HARTREE POTENTIAL"))
        self.assertEqual(check_cube(generic)["scalar_type"], "unknown")
        with self.assertRaisesRegex(KitError, "Untagged"):
            analyze_esp_cube(generic)
        r = analyze_esp_cube(generic, potential_convention="physical-esp", esp_unit="au", options=CubeOptions(scalar_unit="eV"))
        self.assertEqual(r["unit_conversion_factor"], 1/27.211386245988)
        self.assertEqual(r["applied_sign_factor"], 1)
        self.assertEqual(r["raw_statistics"]["unit"], "eV/e")
        self.assertEqual(analyze_esp_cube(generic, potential_convention="cp2k-v-hartree")["converted_statistics"]["mean"], -1)
        native = self.cube("native.cube", [1]*4)
        for kwargs in ({"potential_convention": "physical-esp"}, {"output_convention": "cp2k-v-hartree"},
                       {"esp_unit": "e/bohr^3"}, {"grid_atol": -1}, {"grid_rtol": math.inf}, {"planar_axis": "t"},
                       {"density_iso": 0}, {"density_iso": math.nan}, {"density_iso": "bad"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(KitError):
                analyze_esp_cube(native, **kwargs)
        ambiguous = self.cube("ambiguous.cube", [1]*4, shape=(-2, -1, -2), comments=("generic", "potential"))
        with self.assertRaisesRegex(KitError, "spatial unit"):
            analyze_esp_cube(ambiguous, potential_convention="physical-esp")
        self.assertEqual(analyze_esp_cube(ambiguous, potential_convention="physical-esp", options=CubeOptions(dialect="signed"))
                         ["input"]["length_unit"], "angstrom")
        malformed = self.cube("bad-derived.cube", [1]*4, comments=("cp2kkit cube-esp physical-esp",
                              "cp2kkit scalar_type=physical-esp scalar_unit=e/bohr^3 length_unit=bohr; OUTER LOOP: X, MIDDLE LOOP: Y, INNER LOOP: Z"))
        with self.assertRaises(ParseError):
            check_cube(malformed)

    def test_skew_planar_population_statistics(self):
        path = self.cube("skew.cube", [-1, -2, -3, -4], vectors=((1, 0, 0), (1, 2, 0), (1, 1, -3)), origin=(1, 0, 2))
        table = self.root/"planes.csv"
        r = analyze_esp_cube(path, planar_csv=table)
        p = r["planar_csv"]
        self.assertEqual(p["normal_cartesian"], [0, 0, -1])
        self.assertAlmostEqual(p["plane_spacing_angstrom"], 3*BOHR)
        self.assertEqual((p["min_plane_mean"], p["max_plane_mean"]), (2, 3))
        self.assertTrue(any("vacuum plateau" in warning for warning in r["warnings"]))
        with table.open(newline="", encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(list(rows[0]), p["columns"])
        self.assertAlmostEqual(float(rows[0]["distance_angstrom"]), -2*BOHR)
        self.assertAlmostEqual(float(rows[1]["distance_angstrom"]), BOHR)
        self.assertEqual([float(rows[1][key]) for key in p["columns"][2:-1]], [3, 2, 4, 1])
        self.assertEqual(rows[1]["unit"], "hartree/e")

    def test_sampled_sphere_surface_and_politzer_descriptors(self):
        radius, step, n = 1.03, 0.1, 25
        start = -(n//2)*step
        density, potential = [], []
        for i in range(n):
            x = start+i*step
            for j in range(n):
                y = start+j*step
                for k in range(n):
                    z = start+k*step
                    density.append(max(0, 2-x*x-y*y-z*z))
                    potential.append(-x)
        grid = dict(shape=(n,)*3, origin=(start/BOHR,)*3,
                    vectors=((step/BOHR, 0, 0), (0, step/BOHR, 0), (0, 0, step/BOHR)))
        pot = self.cube("pot.cube", potential, **grid)
        dens = self.cube("rho.cube", density, "ELECTRON DENSITY", **grid)
        s = analyze_esp_cube(pot, density_cube=dens, density_iso=2-radius**2)["surface_analysis"]
        self.assertGreater(s["triangle_count"], 1000)
        self.assertAlmostEqual(s["total_area_angstrom2"]/(4*math.pi*radius**2), 1, delta=0.015)
        self.assertAlmostEqual(s["positive_area_fraction"], 0.5, delta=0.006)
        self.assertAlmostEqual(s["negative_area_fraction"], 0.5, delta=0.006)
        self.assertAlmostEqual(s["surface_min"]["value"], -radius, delta=0.004)
        self.assertAlmostEqual(s["surface_max"]["value"], radius, delta=0.004)
        for key in ("surface_min", "surface_max"):
            extreme = s[key]
            self.assertAlmostEqual(extreme["value"], extreme["position_angstrom"][0])
            atom = extreme["nearest_atom"]
            self.assertEqual((atom["index"], atom["atomic_number"], atom["symbol"]), (1, 1, "H"))
            self.assertAlmostEqual(atom["distance_angstrom"], radius, delta=0.005)
        self.assertAlmostEqual(s["overall_average"], 0, delta=0.001)
        for key, expected in (("positive_average", radius/2), ("negative_average", -radius/2),
                              ("overall_variance", radius**2/3),
                              ("sigma_pos_sq", radius**2/12), ("sigma_neg_sq", radius**2/12), ("sigma_tot_sq", radius**2/6),
                              ("nu", 0.25), ("nu_sigma_tot_sq", radius**2/24),
                              ("pi_internal_charge_separation", radius/2), ("mpi_molecular_polarity_index", radius/2)):
            self.assertAlmostEqual(s[key], expected, delta=0.012, msg=key)
        self.assertAlmostEqual(s["sigma_tot_sq"], s["sigma_pos_sq"]+s["sigma_neg_sq"])
        self.assertAlmostEqual(s["nu"], s["sigma_pos_sq"]*s["sigma_neg_sq"]/s["sigma_tot_sq"]**2)
        self.assertAlmostEqual(s["nu_sigma_tot_sq"], s["nu"]*s["sigma_tot_sq"])
        ranges = s["suggested_color_ranges"]
        self.assertAlmostEqual(ranges["percentile_2_98"][0], -0.96*radius, delta=0.02)
        self.assertAlmostEqual(ranges["percentile_2_98"][1], 0.96*radius, delta=0.02)
        self.assertEqual(ranges["symmetric_98"][1], -ranges["symmetric_98"][0])
        self.assertEqual(ranges["full_range"], [s["surface_min"]["value"], s["surface_max"]["value"]])

    def test_shared_exact_diagonal_face_inside_one_cell(self):
        # Corners 000, 110 and 111 lie on the face shared by two tetrahedra.
        pot = self.cube('pot.cube', [-1]*8, shape=(2, 2, 2))
        dens = self.cube('rho.cube', [1, 0, 0, 0, 0, 0, 1, 1], 'ELECTRON DENSITY', shape=(2, 2, 2))
        surface = analyze_esp_cube(pot, density_cube=dens, density_iso=1)['surface_analysis']
        self.assertEqual(surface['triangle_count'], 1)
        self.assertAlmostEqual(surface['total_area_angstrom2'], BOHR**2 / math.sqrt(2))
        self.assertEqual(surface['overall_average'], 1.0)

    def test_shared_exact_faces_and_ordinary_crossing(self):
        cases = [(axis, (0, 1, 0), 2) for axis in range(3)]
        cases += [(0, (0, 1, 2), 2), (0, (2, 1, 0), 2), (0, (0, 0.5, 2), 8)]
        for axis, levels, count in cases:
            with self.subTest(axis=axis, levels=levels):
                shape = tuple(3 if i == axis else 2 for i in range(3))
                values = [levels[point[axis]] for point in itertools.product(*(range(n) for n in shape))]
                pot = self.cube('pot.cube', [-1]*12, shape=shape)
                dens = self.cube('rho.cube', values, 'ELECTRON DENSITY', shape=shape)
                surface = analyze_esp_cube(pot, density_cube=dens, density_iso=1)['surface_analysis']
                # An exact plane is a two-triangle square. The interior cut crosses
                # four tetrahedra in triangles and two in quadrilaterals (eight triangles).
                self.assertEqual(surface['triangle_count'], count)
                self.assertAlmostEqual(surface['total_area_angstrom2'], BOHR**2)

    def test_interpolates_tiny_inside_weight_without_cancellation(self):
        pot = self.cube('pot.cube', [0] * 4 + [-1e20] * 4, shape=(2, 2, 2))
        density = self.cube('rho.cube', [0] * 4 + [1e20] * 4, 'ELECTRON DENSITY', shape=(2, 2, 2))
        surface = analyze_esp_cube(pot, density_cube=density, density_iso=1)['surface_analysis']
        self.assertEqual(surface['surface_min']['value'], 1.0)
        self.assertEqual(surface['surface_max']['value'], 1.0)
        self.assertEqual(surface['positive_area_fraction'], 1.0)
        self.assertEqual(surface['mpi_molecular_polarity_index'], 1.0)

    def test_interpolation_handles_overflowing_span_and_exact_endpoint(self):
        vertices = [(2, -1, 7, 8), (0, 5, 7, -2)]
        self.assertEqual(cube_esp._intersect(0, 1, [1e308, -1e308], vertices, 1), (1, 2, 7, 3))
        self.assertEqual(cube_esp._intersect(0, 1, [1e308, -1e308], vertices, 1e308), vertices[0])

    def test_tetrahedral_surface_potential_differs_from_trilinear_sampling(self):
        physical_esp = [1, -1, -1, -1, -1, -1, -1, 1]
        pot = self.cube('pot.cube', [-value for value in physical_esp], shape=(2, 2, 2))
        density = self.cube('rho.cube', [0] * 4 + [2] * 4, 'ELECTRON DENSITY', shape=(2, 2, 2))
        surface = analyze_esp_cube(pot, density_cube=density, density_iso=1)['surface_analysis']
        # The cut intersects the body diagonal at the center. That edge has ESP +1
        # at both ends; trilinear interpolation at the same point averages all corners.
        self.assertEqual(surface['surface_max']['value'], 1.0)
        self.assertEqual(surface['surface_max']['position_angstrom'], [BOHR / 2] * 3)
        self.assertEqual(sum(physical_esp) / 8, -0.5)

    def test_area_is_invariant_to_large_origin_shift(self):
        for origin in ((0, 0, 0), (0, 1e17, 1e17)):
            with self.subTest(origin=origin):
                grid = dict(shape=(2, 2, 2), origin=origin)
                pot = self.cube('pot.cube', [-1] * 8, **grid)
                density = self.cube('rho.cube', [0] * 4 + [2] * 4, 'ELECTRON DENSITY', **grid)
                surface = analyze_esp_cube(pot, density_cube=density, density_iso=1)['surface_analysis']
                self.assertEqual(surface['triangle_count'], 8)
                self.assertAlmostEqual(surface['total_area_angstrom2'], BOHR**2)

    def test_multiple_exact_planes_on_each_axis_of_a_skew_grid(self):
        vectors = ((1, 0, 0), (1, 2, 0), (1, 1, 3))
        # Squared norms of the transverse step-vector cross products in bohr^4.
        for axis, cross_norm_sq in enumerate((46, 10, 4)):
            with self.subTest(axis=axis):
                shape = [4, 3]
                shape.insert(axis, 5)
                levels = (0, 1, 0, 1, 0)
                values = [levels[p[axis]] for p in itertools.product(*(range(n) for n in shape))]
                pot = self.cube('pot.cube', [-1] * len(values), shape=shape, vectors=vectors)
                density = self.cube('rho.cube', values, 'ELECTRON DENSITY', shape=shape, vectors=vectors)
                surface = analyze_esp_cube(pot, density_cube=density, density_iso=1)['surface_analysis']
                self.assertEqual(surface['triangle_count'], 24)
                self.assertAlmostEqual(surface['total_area_angstrom2'], 12 * math.sqrt(cross_norm_sq) * BOHR**2)

    def test_exact_corner_and_body_diagonal_have_no_area(self):
        pot = self.cube('pot.cube', [-1] * 8, shape=(2, 2, 2))
        for endpoint in (0, 1):
            with self.subTest(endpoint=endpoint):
                density = self.cube('rho.cube', [1] + [0] * 6 + [endpoint], 'ELECTRON DENSITY', shape=(2, 2, 2))
                surface = analyze_esp_cube(pot, density_cube=density, density_iso=1)['surface_analysis']
                self.assertEqual(surface['triangle_count'], 0)
                self.assertEqual(surface['total_area_angstrom2'], 0)
                self.assertIsNone(surface['surface_min'])

    def test_mixed_unit_grid_plane_and_one_sign_nulls(self):
        shape = (2, 2, 2)
        dens = self.cube("rho.cube", [0]*4+[2/BOHR**3]*4, shape=(-2,)*3, atoms=0,
                         vectors=((BOHR, 0, 0), (0, BOHR, 0), (0, 0, BOHR)), comments=("generic", "density"))
        opts = CubeOptions(dialect="signed", scalar_type="electron-density", scalar_unit="e/angstrom^3")
        for potential in (3, -3, 0):
            with self.subTest(potential=potential):
                pot = self.cube("pot.cube", [-potential]*8, shape=shape, atoms=0)
                r = analyze_esp_cube(pot, density_cube=dens, density_options=opts, density_iso=1)
                s = r["surface_analysis"]
                self.assertAlmostEqual(s["total_area_angstrom2"], BOHR**2)
                self.assertEqual(s["overall_average"], potential)
                self.assertEqual(s["overall_variance"], 0)
                self.assertEqual(s["sigma_tot_sq"], 0)
                self.assertAlmostEqual(s["mpi_molecular_polarity_index"], abs(potential))
                self.assertIsNone(s["nu"])
                self.assertIsNone(s["nu_sigma_tot_sq"])
                self.assertIsNone(s["surface_max"]["nearest_atom"])
                self.assertAlmostEqual(s["surface_max"]["position_angstrom"][0], BOHR/2)
                for sign, exists in (("positive", potential > 0), ("negative", potential < 0)):
                    self.assertEqual(s[f"{sign}_area_fraction"], int(exists))
                    self.assertEqual(s[f"{sign}_average"], potential if exists else None)
                    self.assertEqual(s[f"sigma_{sign[:3]}_sq"], 0 if exists else None)
        empty = analyze_esp_cube(pot, density_cube=dens, density_options=opts, density_iso=3)["surface_analysis"]
        self.assertEqual(empty["triangle_count"], 0)
        self.assertIsNone(empty["surface_min"])
        self.assertIsNone(empty["overall_average"])
        self.assertIsNone(empty["overall_variance"])
        self.assertIsNone(empty["sigma_tot_sq"])

    def test_density_validation_surface_limit_and_rollback(self):
        pot = self.cube("pot.cube", [1]*8, shape=(2, 2, 2))
        out, table = self.root/"out.cube", self.root/"out.csv"
        for kwargs in ({"origin": (0, 0, 0.01)}, {"vectors": ((1.01, 0, 0), (0, 1, 0), (0, 0, 1))},
                       {"shape": (4, 1, 2)}, {"title": "SPIN DENSITY"}):
            shape = kwargs.get("shape", (2, 2, 2))
            title = kwargs.get("title", "ELECTRON DENSITY")
            dens = self.cube("dens.cube", [1]*8, title, shape=shape, **{k: v for k, v in kwargs.items() if k in ("origin", "vectors")})
            with self.subTest(kwargs=kwargs), self.assertRaises(KitError):
                analyze_esp_cube(pot, density_cube=dens, write_esp_cube=out)
        dens = self.cube("dens.cube", [0]*4+[2]*4, "ELECTRON DENSITY", shape=(2, 2, 2))
        with patch("cp2kkit.cube_esp.MAX_SURFACE_TRIANGLES", 1), self.assertRaisesRegex(KitError, "triangles"):
            analyze_esp_cube(pot, density_cube=dens, density_iso=0.5, write_esp_cube=out, planar_csv=table)
        self.assertEqual(set(self.root.iterdir()), {pot, dens})
        for values in ([1]*7, [1]*9, [1]*7+["NaN"]):
            self.cube("dens.cube", values, "ELECTRON DENSITY", shape=(2, 2, 2))
            with self.subTest(values=values), self.assertRaises(ParseError):
                analyze_esp_cube(pot, density_cube=dens, write_esp_cube=out, planar_csv=table)
            self.assertEqual(set(self.root.iterdir()), {pot, dens})
        sidecar = table.with_suffix(".csv.json")
        sidecar.write_text("existing", encoding="utf-8")
        with self.assertRaises(OutputExists):
            analyze_esp_cube(pot, write_esp_cube=out, planar_csv=table)
        self.assertEqual(sidecar.read_text(), "existing")
        self.assertEqual(set(self.root.iterdir()), {pot, dens, sidecar})

    def test_between_pass_source_mutation_discards_output(self):
        pot = self.cube("pot.cube", [-1]*8, shape=(2, 2, 2))
        dens = self.cube("rho.cube", [0]*4+[2]*4, "ELECTRON DENSITY", shape=(2, 2, 2))
        out = self.root/"out.cube"
        triangles = cube_esp._surface_triangles
        calls = 0

        def changed(*args):
            nonlocal calls
            calls += 1
            yield from triangles(*args)
            if calls == 1:
                # Numerically identical data still changes exact-byte provenance.
                with dens.open("a", encoding="utf-8") as stream:
                    stream.write("\n")

        with patch("cp2kkit.cube_esp._surface_triangles", side_effect=changed), self.assertRaisesRegex(ParseError, "between ESP surface passes"):
            analyze_esp_cube(pot, density_cube=dens, density_iso=1, write_esp_cube=out)
        self.assertEqual(calls, 2)
        self.assertEqual(set(self.root.iterdir()), {pot, dens})
