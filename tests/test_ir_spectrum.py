"""Tests for CP2K IR intensity parsing, pure-stdlib broadening, and optional PNG export."""
import builtins
import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from cp2kkit.cli import main
from cp2kkit.errors import KitError, MissingDependency, OutputExists
from cp2kkit.ir_spectrum import compute_ir_spectrum, export_ir_spectrum
from cp2kkit.vibration_results import parse_vibration

REAL_FIXTURES = Path(__file__).parent / 'fixtures' / 'cp2k-2026.2-real'
SYNTHETIC_VIB = Path(__file__).resolve().parents[1] / 'examples' / 'vibration-results' / 'molecular.txt'
HAS_MATPLOTLIB = importlib.util.find_spec('matplotlib') is not None


class IRSpectrumTests(unittest.TestCase):
    def test_parse_real_cp2k_2026_2_ir_intensities_and_area_conservation(self):
        report = parse_vibration(REAL_FIXTURES / 'water_vib_ir.out')
        self.assertTrue(report.strict_passed)
        self.assertTrue(report.has_ir_intensities)
        vals = [q.value for q in report.ir_intensities]
        self.assertEqual(len(vals), 3)
        self.assertAlmostEqual(vals[0], 71.076942561, places=6)
        self.assertAlmostEqual(vals[1], 20.008434902, places=6)
        self.assertAlmostEqual(vals[2], 97.370824844, places=6)
        self.assertIn('ir_intensities', report.to_dict())

        # Gaussian broadening over wide window conserves total integrated intensity
        gauss = compute_ir_spectrum(
            report, lineshape='gaussian', fwhm_cm_1=25.0,
            x_min_cm_1=0.0, x_max_cm_1=5000.0, points=5001,
        )
        step = gauss['grid_cm_1'][1] - gauss['grid_cm_1'][0]
        integral = sum(gauss['intensity_km_mol_per_cm_1']) * step
        self.assertAlmostEqual(integral, sum(vals), delta=0.5)

        # Lorentzian peak centers align with scaled frequencies
        lor = compute_ir_spectrum(
            report, lineshape='lorentzian', fwhm_cm_1=20.0, scale=0.98,
            x_min_cm_1=400.0, x_max_cm_1=4500.0, points=4101,
        )
        self.assertEqual(lor['peak_count'], 3)
        self.assertAlmostEqual(lor['peaks'][0]['scaled_frequency_cm_1'], 1596.4063384 * 0.98, places=4)

    def test_refuses_missing_ir_intensities(self):
        report = parse_vibration(SYNTHETIC_VIB)
        self.assertFalse(report.has_ir_intensities)
        self.assertNotIn('ir_intensities', report.to_dict())
        with self.assertRaises(KitError):
            compute_ir_spectrum(report)

    def test_cli_csv_json_and_optional_png_export(self):
        report = parse_vibration(REAL_FIXTURES / 'water_vib_ir.out')
        spec = compute_ir_spectrum(report, fwhm_cm_1=30.0)
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / 'water_ir.csv'
            buf, err = io.StringIO(), io.StringIO()
            with redirect_stdout(buf), redirect_stderr(err):
                code = main([
                    'ir-spectrum', str(REAL_FIXTURES / 'water_vib_ir.out'),
                    '--lineshape', 'gaussian', '--fwhm', '30', '-o', str(csv_path),
                ])
            self.assertEqual(code, 0, err.getvalue())
            self.assertTrue(csv_path.is_file())
            json_path = Path(str(csv_path) + '.json')
            self.assertTrue(json_path.is_file())
            meta = json.loads(json_path.read_text())
            self.assertEqual(meta['schema_version'], '0.1.0')
            self.assertEqual(meta['operation'], 'ir_spectrum')
            self.assertEqual(meta['peak_count'], 3)

            # Exclusive overwrite refusal
            with self.assertRaises(OutputExists):
                export_ir_spectrum(csv_path, spec)

            # Missing matplotlib returns OptionalDependencyError (CLI exit 6)
            real_import = builtins.__import__
            def fake_import(name, *a, **kw):
                if name == 'matplotlib' or name.startswith('matplotlib.'):
                    raise ImportError('simulated missing matplotlib')
                return real_import(name, *a, **kw)

            png_missing = Path(tmp) / 'missing_mpl.png'
            with patch('builtins.__import__', side_effect=fake_import):
                with self.assertRaises(MissingDependency):
                    export_ir_spectrum(png_missing, spec, plot_png=True)

            if HAS_MATPLOTLIB:
                png_path = Path(tmp) / 'water_ir_plot.png'
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    code_png = main([
                        'ir-spectrum', str(REAL_FIXTURES / 'water_vib_ir.out'),
                        '--plot-png', '-o', str(png_path),
                    ])
                self.assertEqual(code_png, 0)
                self.assertTrue(png_path.is_file())
                self.assertGreater(png_path.stat().st_size, 1000)

    def test_malformed_frequency_does_not_shift_ir_columns_and_rejects_negative_ir(self):
        from cp2kkit.vibration_results import parse_vibration_text
        # Column 0 frequency is malformed ('NaN'); column 1 and 2 must keep their own IR intensities (20.0, 97.4).
        corrupted = (
            ' CP2K| version string: CP2K version 2026.2\n'
            ' GLOBAL| Run type VIBRATIONAL_ANALYSIS\n'
            ' VIB| NORMAL MODES - CARTESIAN DISPLACEMENTS\n'
            ' VIB| 1 2 3\n'
            ' VIB|Frequency (cm^-1) NaN 3886.54 3994.63\n'
            ' VIB|IR int (KM/Mole) 71.08 20.01 97.37\n'
            ' VIB|Red.Masses (a.u.) 1.08 1.05 1.08\n'
            ' VIB|Frc consts (a.u.) 0.10 0.60 0.65\n'
            ' ATOM EL X Y Z X Y Z X Y Z\n'
            ' 1 O 0 0 0 0 0 0 0 0 0\n'
        )
        rep = parse_vibration_text(corrupted, {'path': 'corrupt.out', 'sha256': '0', 'size_bytes': len(corrupted)})
        self.assertFalse(rep.strict_passed)
        self.assertEqual(len(rep.modes), 2)
        self.assertAlmostEqual(rep.ir_intensities[0].value, 20.01, places=5)
        self.assertAlmostEqual(rep.ir_intensities[1].value, 97.37, places=5)

        neg_ir = corrupted.replace('NaN', '1596.41').replace('71.08', '-5.00')
        rep_neg = parse_vibration_text(neg_ir, {'path': 'neg.out', 'sha256': '0', 'size_bytes': len(neg_ir)})
        with self.assertRaises(KitError):
            compute_ir_spectrum(rep_neg)


if __name__ == '__main__':
    unittest.main()
