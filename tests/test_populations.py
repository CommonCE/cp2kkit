"""Tests for Phase 2 atomic population input generation and .out/.voronoi parsing."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from cp2kkit.cli import main
from cp2kkit.errors import KitError, OutputExists, ParseError
from cp2kkit.inputgen import InputSettings, generate_input
from cp2kkit.population import HIRSHFELD_I_CAVEAT, MOLECULAR_RESP_CAVEAT
from cp2kkit.population_results import (
    export_population,
    parse_population,
    parse_population_text,
    write_population,
)
from cp2kkit.structure import Structure

REAL_FIXTURES = Path(__file__).parent / 'fixtures' / 'cp2k-2026.2-real'


def _water_structure() -> Structure:
    return Structure(
        symbols=['O', 'H', 'H'],
        positions=[[0.0, 0.0, 0.1173], [0.0, 0.7572, -0.4692], [0.0, -0.7572, -0.4692]],
        cell=None,
        pbc=[False, False, False],
        source={'path': 'water.xyz', 'format': 'xyz'},
    )


class PopulationInputTests(unittest.TestCase):
    def test_defaults_emit_no_population_sections_and_record_resp_caveat(self):
        text, manifest = generate_input(_water_structure(), InputSettings(periodic='NONE'))
        for kw in ('&MULLIKEN', '&LOWDIN', '&HIRSHFELD', '&VORONOI'):
            self.assertNotIn(kw, text)
        pop = manifest['population_output']
        self.assertFalse(pop['enabled'])
        self.assertIn(MOLECULAR_RESP_CAVEAT, pop['caveats'])

    def test_mulliken_lowdin_hirshfeld_voronoi_rendering_and_caveats(self):
        settings = InputSettings(
            periodic='NONE',
            mulliken=True,
            lowdin=True,
            hirshfeld=True,
            hirshfeld_self_consistent=True,
            hirshfeld_shape_function='DENSITY',
            hirshfeld_reference_charge='MULLIKEN',
            voronoi=True,
            voronoi_radii='COVALENT',
            libvori_available=True,
        )
        text, manifest = generate_input(_water_structure(), settings)
        self.assertIn('      &MULLIKEN ON\n      &END MULLIKEN', text)
        self.assertIn('      &LOWDIN ON\n      &END LOWDIN', text)
        self.assertIn('      &HIRSHFELD ON\n        SELF_CONSISTENT T\n        SHAPE_FUNCTION DENSITY\n        REFERENCE_CHARGE MULLIKEN\n      &END HIRSHFELD', text)
        self.assertIn('      &VORONOI ON\n        OUTPUT_TEXT T\n        VORONOI_RADII COVALENT\n      &END VORONOI', text)
        self.assertTrue(manifest['population_output']['enabled'])
        self.assertEqual(manifest['population_output']['hirshfeld']['shape_function'], 'DENSITY')
        self.assertEqual(manifest['population_output']['voronoi']['voronoi_radii'], 'COVALENT')
        self.assertTrue(any('Bultinck' in w for w in manifest['warnings']))
        self.assertIn(HIRSHFELD_I_CAVEAT, manifest['warnings'])

    def test_validation_gates_for_suboptions_libvori_and_xtb(self):
        s = _water_structure()
        with self.assertRaises(KitError):
            generate_input(s, InputSettings(periodic='NONE', hirshfeld_self_consistent=True))
        with self.assertRaises(KitError):
            generate_input(s, InputSettings(periodic='NONE', hirshfeld_shape_function='DENSITY'))
        with self.assertRaises(KitError):
            generate_input(s, InputSettings(periodic='NONE', voronoi_radii='UNITY'))
        with self.assertRaises(KitError):
            generate_input(s, InputSettings(periodic='NONE', voronoi=True, libvori_available=False))
        with self.assertRaises(KitError):
            generate_input(s, InputSettings(periodic='NONE', voronoi=True, libvori_available=True, cp2k_version='2025.2'))
        with self.assertRaises(KitError):
            generate_input(s, InputSettings(periodic='NONE', method='GFN1-xTB', mulliken=True))


class PopulationParserTests(unittest.TestCase):
    def test_parse_real_cp2k_2026_2_rks_output_and_voronoi(self):
        report = parse_population(REAL_FIXTURES / 'water_pop_rks.out')
        self.assertEqual(report.source_format, 'cp2k_output')
        self.assertEqual(report.software_version, 'CP2K version 2026.2')
        self.assertEqual(report.run_type, 'ENERGY')
        self.assertEqual(report.methods_found, ['hirshfeld', 'lowdin', 'mulliken'])
        self.assertTrue(report.all_complete)
        by_method = {t.method: t for t in report.tables}

        mull = by_method['mulliken']
        self.assertFalse(mull.spin_polarized)
        self.assertEqual(len(mull.atoms), 3)
        self.assertAlmostEqual(mull.atoms[0].net_charge, -0.232991)
        self.assertAlmostEqual(mull.reported_totals['population'], 8.0)
        self.assertAlmostEqual(mull.computed_sums['net_charge'], 0.0, places=6)

        hirsh = by_method['hirshfeld']
        self.assertFalse(hirsh.spin_polarized)
        self.assertAlmostEqual(hirsh.atoms[0].reference_charge, 6.0)
        self.assertAlmostEqual(hirsh.atoms[0].net_charge, -0.305)
        self.assertAlmostEqual(hirsh.reported_totals['net_charge'], 0.0)

        lowd = by_method['lowdin']
        self.assertFalse(lowd.spin_polarized)
        self.assertAlmostEqual(lowd.atoms[0].net_charge, -0.155838)

        voro_report = parse_population(REAL_FIXTURES / 'water_pop_rks.voronoi')
        self.assertEqual(voro_report.source_format, 'cp2k_voronoi')
        self.assertTrue(voro_report.all_complete)
        vtable = voro_report.tables[0]
        self.assertEqual(vtable.method, 'voronoi')
        self.assertEqual(vtable.step, 0)
        self.assertEqual(vtable.atoms[0].element, 'O')
        self.assertEqual(vtable.atoms[0].atomic_number, 8)
        self.assertAlmostEqual(vtable.atoms[0].net_charge, -1.4278369034)
        self.assertAlmostEqual(vtable.atoms[0].voronoi_volume_angstrom3, 685.8516038645)

    def test_parse_real_cp2k_2026_2_uks_output_preserves_hirshfeld_column_order(self):
        report = parse_population(REAL_FIXTURES / 'o2_pop_uks.out')
        self.assertTrue(report.all_complete)
        by_method = {t.method: t for t in report.tables}
        for name in ('mulliken', 'lowdin', 'hirshfeld'):
            tbl = by_method[name]
            self.assertTrue(tbl.spin_polarized)
            self.assertEqual(len(tbl.atoms), 2)
            # Triplet O2: each O has spin_moment ~ 1.0 and net_charge ~ 0.0!
            self.assertAlmostEqual(tbl.atoms[0].spin_moment, 1.0, places=3)
            self.assertAlmostEqual(tbl.atoms[0].net_charge, 0.0, places=3)
        self.assertAlmostEqual(by_method['mulliken'].reported_totals['spin_moment'], 2.0)

    def test_damaged_truncated_and_last_only_filtering(self):
        truncated = (
            ' Mulliken Population Analysis\n\n'
            ' #  Atom  Element  Kind  Atomic population                           Net charge\n'
            '       1     O        1          6.232991                             -0.232991\n'
        )
        rep = parse_population_text(truncated, {'path': 'trunc.out', 'sha256': '0', 'size_bytes': len(truncated)})
        self.assertFalse(rep.all_complete)
        self.assertFalse(rep.tables[0].complete)
        self.assertTrue(any('Missing total footer' in w for w in rep.tables[0].warnings))

        malformed = (
            ' Mulliken Population Analysis\n\n'
            ' #  Atom  Element  Kind  Atomic population                           Net charge\n'
            '       1     O        1          NaN                                  -0.232991\n'
            ' # Total charge                              8.000000                  0.000000\n'
        )
        rep_bad = parse_population_text(malformed, {'path': 'bad.out', 'sha256': '0', 'size_bytes': len(malformed)})
        self.assertFalse(rep_bad.all_complete)
        self.assertEqual(len(rep_bad.tables[0].atoms), 0)

        # Two occurrences of Mulliken in one segment -> last_only keeps only #2
        two_occ = (
            ' Mulliken Population Analysis\n\n'
            ' #  Atom  Element  Kind  Atomic population                           Net charge\n'
            '       1     O        1          6.100000                             -0.100000\n'
            ' # Total charge                              6.100000                 -0.100000\n\n'
            ' Mulliken Population Analysis\n\n'
            ' #  Atom  Element  Kind  Atomic population                           Net charge\n'
            '       1     O        1          6.200000                             -0.200000\n'
            ' # Total charge                              6.200000                 -0.200000\n'
        )
        rep_last = parse_population_text(
            two_occ, {'path': 'opt.out', 'sha256': '0', 'size_bytes': len(two_occ)}, last_only=True
        )
        self.assertEqual(len(rep_last.tables), 1)
        self.assertEqual(rep_last.tables[0].occurrence, 2)
        self.assertAlmostEqual(rep_last.tables[0].atoms[0].net_charge, -0.2)

        with self.assertRaises(ParseError):
            parse_population_text('no tables here\n', {'path': 'empty.out', 'sha256': '0', 'size_bytes': 15})

        # Malformed Voronoi Time header and Position(X) must be diagnosed (never silently complete)
        bad_voro = (
            ' 1\n'
            '# Step 0, Time NaN fs\n'
            '# Atom Z Radius Position(X) Position(Y) Position(Z) Voronoi_Volume Z(eff) Charge Dipole(X) Dipole(Y) Dipole(Z)\n'
            ' 1 8 1.52 bad_x 0.0 0.0 100.0 6.0 -0.5 0.0 0.0 0.0\n'
        )
        rep_voro = parse_population_text(bad_voro, {'path': 'bad.voronoi', 'sha256': '0', 'size_bytes': len(bad_voro)})
        self.assertFalse(rep_voro.all_complete)
        self.assertFalse(rep_voro.tables[0].complete)
        self.assertTrue(any('Malformed simulation time' in w for w in rep_voro.tables[0].warnings))
        self.assertEqual(len(rep_voro.tables[0].atoms), 0)

        # Multi-segment output filtered to segment 2 reflects segment 2 run_type
        two_seg = (
            ' PROGRAM STARTED AT 2026-01-01\n'
            ' CP2K| version string: CP2K version 2026.2\n'
            ' GLOBAL| Run type ENERGY\n'
            ' Mulliken Population Analysis\n\n'
            ' #  Atom  Element  Kind  Atomic population                           Net charge\n'
            '       1     O        1          6.000000                              0.000000\n'
            ' # Total charge                              6.000000                  0.000000\n'
            ' PROGRAM ENDED AT 2026-01-01\n'
            ' PROGRAM STARTED AT 2026-01-02\n'
            ' CP2K| version string: CP2K version 2026.2\n'
            ' GLOBAL| Run type GEO_OPT\n'
            ' Mulliken Population Analysis\n\n'
            ' #  Atom  Element  Kind  Atomic population                           Net charge\n'
            '       1     O        1          6.100000                             -0.100000\n'
            ' # Total charge                              6.100000                 -0.100000\n'
            ' PROGRAM ENDED AT 2026-01-02\n'
        )
        rep_seg2 = parse_population_text(
            two_seg, {'path': 'two.out', 'sha256': '0', 'size_bytes': len(two_seg)}, segment=2
        )
        self.assertEqual(rep_seg2.run_type, 'GEO_OPT')
        self.assertAlmostEqual(rep_seg2.tables[0].atoms[0].net_charge, -0.1)

    def test_cli_populations_and_exclusive_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_json = Path(tmp) / 'pop.json'
            out_csv = Path(tmp) / 'pop.csv'
            buf, err = io.StringIO(), io.StringIO()
            with redirect_stdout(buf), redirect_stderr(err):
                code = main([
                    'populations', str(REAL_FIXTURES / 'water_pop_rks.out'),
                    '--method', 'hirshfeld', '--strict', '-o', str(out_json),
                ])
            self.assertEqual(code, 0)
            payload = json.loads(out_json.read_text())
            self.assertEqual(payload['schema_version'], '0.1.0')
            self.assertEqual(payload['operation'], 'population_observation')
            self.assertEqual(payload['methods_found'], ['hirshfeld'])

            # Refuses overwrite
            with self.assertRaises(OutputExists):
                export_population(out_json, parse_population(REAL_FIXTURES / 'water_pop_rks.out'), 'json')

            # CSV export
            csv_buf = io.StringIO()
            write_population(csv_buf, parse_population(REAL_FIXTURES / 'o2_pop_uks.out'), 'csv')
            lines = csv_buf.getvalue().splitlines()
            self.assertTrue(lines[0].startswith('source,method,segment,'))
            self.assertEqual(len(lines), 1 + 6)  # 3 methods * 2 atoms

            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                code_csv = main([
                    'populations', str(REAL_FIXTURES / 'water_pop_rks.voronoi'),
                    '--format', 'csv', '-o', str(out_csv),
                ])
            self.assertEqual(code_csv, 0)
            self.assertIn('voronoi', out_csv.read_text())


if __name__ == '__main__':
    unittest.main()
