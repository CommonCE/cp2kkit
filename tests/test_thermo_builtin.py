"""Tests for pure-Python built-in RRHO/Grimme/Truhlar thermochemistry and MCP 1.2.0 tools."""
import io
import json
import math
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from unittest.mock import patch

from cp2kkit.agent import TOOL_CONTRACT_VERSION, execute_tool
from cp2kkit.agent_workspace import WorkspaceRoot
from cp2kkit.cli import main
from cp2kkit.errors import KitError
from cp2kkit.parser import parse_output
from cp2kkit.quality import quality_report
from cp2kkit.thermo_builtin import (
    KJMOL_PER_HARTREE,
    R_GAS,
    compute_rrho_from_modes,
    principal_moments_of_inertia,
    run_builtin_thermochemistry,
)

REAL_FIXTURES = Path(__file__).parent / 'fixtures' / 'cp2k-2026.2-real'

WATER_XYZ = (
    '3\nwater\n'
    'O   0.000000   0.000000   0.117300\n'
    'H   0.000000   0.757200  -0.469200\n'
    'H   0.000000  -0.757200  -0.469200\n'
)


class BuiltinThermoPhysicsTests(unittest.TestCase):
    def test_inertia_linear_and_nonlinear_rotation_invariance(self):
        # Diatomic O2 along z vs along diagonal (1,1,1)/sqrt(3)
        r = 1.21
        d = r / math.sqrt(3.0)
        lin_z = principal_moments_of_inertia([[0.0, 0.0, 0.0], [0.0, 0.0, r]], [15.9994, 15.9994])
        lin_diag = principal_moments_of_inertia([[0.0, 0.0, 0.0], [d, d, d]], [15.9994, 15.9994])
        self.assertTrue(lin_z['linear'])
        self.assertTrue(lin_diag['linear'])
        expected_i = 0.5 * 15.9994 * (r ** 2)
        self.assertAlmostEqual(lin_z['principal_moments_amu_angstrom2'][2], expected_i, places=8)
        self.assertAlmostEqual(lin_diag['principal_moments_amu_angstrom2'][2], expected_i, places=8)

        # Nonlinear water
        h2o = principal_moments_of_inertia(
            [[0.0, 0.0, 0.1173], [0.0, 0.7572, -0.4692], [0.0, -0.7572, -0.4692]],
            [15.994915, 1.007825, 1.007825],
        )
        self.assertFalse(h2o['linear'])
        self.assertTrue(all(v > 0.0 for v in h2o['principal_moments_amu_angstrom2']))

    def test_ideal_gas_identities_symmetry_and_spin_degeneracy(self):
        pos = [[0.0, 0.0, 0.1173], [0.0, 0.7572, -0.4692], [0.0, -0.7572, -0.4692]]
        masses = [15.994915, 1.007825, 1.007825]
        freqs = [1596.4063384, 3886.5406346, 3994.6327850]

        res_c1 = compute_rrho_from_modes(
            freqs, electronic_energy_hartree=-17.2110141421, multiplicity=1,
            positions_angstrom=pos, masses_amu=masses, temperature_k=298.15, pressure_atm=1.0,
            low_frequency='harmonic',
        )
        self.assertEqual(res_c1['rotational_symmetry_number'], 1)
        self.assertEqual(res_c1['rotational_symmetry_origin'], 'default_c1')
        self.assertTrue(any('sigma=1' in w for w in res_c1['warnings']))

        # Thermodynamic identities: H - U == RT, G == H - T*S, Cp - Cv == R
        rt_kj = R_GAS * 298.15 / 1000.0
        self.assertAlmostEqual(
            res_c1['thermal_corrections']['H']['kj_mol'] - res_c1['thermal_corrections']['U']['kj_mol'],
            rt_kj, places=9,
        )
        self.assertAlmostEqual(
            res_c1['thermal_corrections']['H']['kj_mol'] - 298.15 * res_c1['entropy']['j_mol_k'] / 1000.0,
            res_c1['thermal_corrections']['G']['kj_mol'], places=9,
        )
        self.assertAlmostEqual(
            res_c1['heat_capacity_cp']['j_mol_k'] - res_c1['heat_capacity_cv']['j_mol_k'],
            R_GAS, places=9,
        )

        # Explicit symmetry number sigma=2 shifts S by -R ln(2)
        res_c2v = compute_rrho_from_modes(
            freqs, electronic_energy_hartree=-17.2110141421, multiplicity=1,
            positions_angstrom=pos, masses_amu=masses, temperature_k=298.15, pressure_atm=1.0,
            symmetry_number=2, low_frequency='harmonic',
        )
        self.assertEqual(res_c2v['rotational_symmetry_origin'], 'explicit')
        self.assertAlmostEqual(
            res_c1['entropy']['j_mol_k'] - res_c2v['entropy']['j_mol_k'],
            R_GAS * math.log(2.0), places=9,
        )
        # Water experimental-scale standard molar entropy at 298.15 K, 1 atm, sigma=2 is ~188.7 J/(mol*K)
        self.assertGreater(res_c2v['entropy']['j_mol_k'], 185.0)
        self.assertLess(res_c2v['entropy']['j_mol_k'], 192.0)

        # Spin multiplicity 3 adds R ln(3) to S_elec
        res_trip = compute_rrho_from_modes(
            freqs, electronic_energy_hartree=-17.2110141421, multiplicity=3,
            positions_angstrom=pos, masses_amu=masses, temperature_k=298.15, pressure_atm=1.0,
            symmetry_number=2, low_frequency='harmonic',
        )
        self.assertAlmostEqual(
            res_trip['entropy']['j_mol_k'] - res_c2v['entropy']['j_mol_k'],
            R_GAS * math.log(3.0), places=9,
        )

    def test_grimme_and_truhlar_quasi_harmonic_damping_and_vibrational_only(self):
        # Include a very soft 20 cm^-1 mode where harmonic entropy diverges relative to Grimme/Truhlar
        freqs = [20.0, 500.0, 1500.0]
        harm = compute_rrho_from_modes(
            freqs, electronic_energy_hartree=-100.0, multiplicity=1,
            thermo_model='vibrational-only', low_frequency='harmonic',
        )
        grimme = compute_rrho_from_modes(
            freqs, electronic_energy_hartree=-100.0, multiplicity=1,
            thermo_model='vibrational-only', low_frequency='grimme', low_frequency_cutoff_cm_1=100.0,
        )
        truhlar = compute_rrho_from_modes(
            freqs, electronic_energy_hartree=-100.0, multiplicity=1,
            thermo_model='vibrational-only', low_frequency='truhlar', low_frequency_cutoff_cm_1=100.0,
        )
        # vibrational-only enforces H == U and Cp == Cv (no PV)
        self.assertAlmostEqual(harm['thermal_corrections']['H']['hartree'], harm['thermal_corrections']['U']['hartree'], places=12)
        self.assertAlmostEqual(harm['heat_capacity_cp']['j_mol_k'], harm['heat_capacity_cv']['j_mol_k'], places=12)

        # Grimme damps S_vib while keeping ZPE, U, and CV harmonic;
        # Truhlar (Shermo -ilowfreq 1 convention) raises modes < cutoff in U_therm, S_vib, and CV while keeping ZPE unraised.
        self.assertEqual(grimme['damped_low_frequency_mode_count'], 1)
        self.assertEqual(truhlar['damped_low_frequency_mode_count'], 1)
        self.assertAlmostEqual(grimme['zero_point_energy']['hartree'], harm['zero_point_energy']['hartree'], places=12)
        self.assertAlmostEqual(truhlar['zero_point_energy']['hartree'], harm['zero_point_energy']['hartree'], places=12)
        self.assertAlmostEqual(grimme['thermal_corrections']['U']['hartree'], harm['thermal_corrections']['U']['hartree'], places=12)
        self.assertLess(truhlar['thermal_corrections']['U']['hartree'], harm['thermal_corrections']['U']['hartree'])
        self.assertLess(truhlar['heat_capacity_cv']['j_mol_k'], harm['heat_capacity_cv']['j_mol_k'])
        self.assertLess(grimme['entropy']['j_mol_k'], harm['entropy']['j_mol_k'])
        self.assertLess(truhlar['entropy']['j_mol_k'], harm['entropy']['j_mol_k'])

    def test_shermo_aligned_scaling_and_low_pressure(self):
        # Reference values cross-checked directly against Shermo 2.6.2 stdout.
        pos = [[0.0, 0.0, 0.0], [0.0, 0.757, 0.586], [0.0, -0.757, 0.586]]
        masses = [15.99491461957, 1.00782503223, 1.00782503223]
        grimme_scaled = compute_rrho_from_modes(
            [25.0, 65.0, 180.0],
            electronic_energy_hartree=-100.0,
            multiplicity=1,
            thermo_model='ideal-gas',
            positions_angstrom=pos,
            masses_amu=masses,
            symmetry_number=2,
            low_frequency='grimme',
            scale_zpe=0.98, scale_heat=0.97, scale_s=0.96, scale_cv=0.95,
        )
        self.assertAlmostEqual(grimme_scaled['entropy']['j_mol_k'], 230.6890, places=3)
        self.assertAlmostEqual(grimme_scaled['heat_capacity_cv']['j_mol_k'], 49.3603, places=3)

        truhlar_scaled = compute_rrho_from_modes(
            [25.0, 99.0, 102.0, 180.0],
            electronic_energy_hartree=-100.0,
            multiplicity=1,
            thermo_model='vibrational-only',
            low_frequency='truhlar',
            scale_zpe=0.98, scale_heat=0.97, scale_s=0.96, scale_cv=0.95,
        )
        self.assertEqual(truhlar_scaled['damped_low_frequency_mode_count'], 2)
        self.assertAlmostEqual(truhlar_scaled['zero_point_energy']['kj_mol'], 2.380, places=3)
        self.assertAlmostEqual(truhlar_scaled['thermal_corrections']['U']['kj_mol'], 9.751, places=3)
        self.assertAlmostEqual(truhlar_scaled['entropy']['j_mol_k'], 53.592, places=3)
        self.assertAlmostEqual(truhlar_scaled['heat_capacity_cv']['j_mol_k'], 32.333, places=3)

        # Pure-Python builtin accepts ultra-low gas pressures without Shermo Fortran F12.3 truncation.
        uhv = compute_rrho_from_modes(
            [1596.4, 3886.5, 3994.6],
            electronic_energy_hartree=-17.2,
            multiplicity=1,
            positions_angstrom=pos,
            masses_amu=masses,
            pressure_atm=1e-6,
            symmetry_number=2,
            low_frequency='harmonic',
        )
        std = compute_rrho_from_modes(
            [1596.4, 3886.5, 3994.6],
            electronic_energy_hartree=-17.2,
            multiplicity=1,
            positions_angstrom=pos,
            masses_amu=masses,
            pressure_atm=1.0,
            symmetry_number=2,
            low_frequency='harmonic',
        )
        self.assertAlmostEqual(
            uhv['entropy']['j_mol_k'] - std['entropy']['j_mol_k'],
            -R_GAS * math.log(1e-6),
            places=8,
        )

    def test_rejects_imaginary_modes_and_bad_mode_count(self):
        with self.assertRaises(KitError):
            compute_rrho_from_modes(
                [-50.0, 1000.0, 2000.0], electronic_energy_hartree=-10.0, multiplicity=1,
                thermo_model='vibrational-only',
            )
        with self.assertRaises(KitError):
            compute_rrho_from_modes(
                [1000.0, 2000.0], electronic_energy_hartree=-10.0, multiplicity=1,
                positions_angstrom=[[0, 0, 0], [0, 1, 0], [1, 0, 0]], masses_amu=[16.0, 1.0, 1.0],
            )


class BuiltinThermoCLITests(unittest.TestCase):
    def test_real_cp2k_water_vib_ir_and_sp_end_to_end_cli_plan_a(self):
        with tempfile.TemporaryDirectory() as tmp:
            xyz = Path(tmp) / 'water.xyz'
            xyz.write_text(WATER_XYZ, encoding='utf-8')
            out_json = Path(tmp) / 'thermo.json'

            buf, err = io.StringIO(), io.StringIO()
            with redirect_stdout(buf), redirect_stderr(err):
                code = main([
                    'thermochemistry',
                    str(REAL_FIXTURES / 'water_vib_ir.out'),
                    '--energy-output', str(REAL_FIXTURES / 'water_sp_passed.out'),
                    '--geometry', str(xyz),
                    '--frame', '0',
                    '--element-masses', 'O=15.994915', 'H=1.007825',
                    '--multiplicity', '1',
                    '--symmetry-number', '2',
                    '--low-frequency', 'grimme',
                    '--confirm-reference',
                    '-o', str(out_json),
                ])
            self.assertEqual(code, 0, err.getvalue())
            data = json.loads(out_json.read_text())
            self.assertEqual(data['schema_version'], '0.1.0')
            self.assertEqual(data['backend'], 'builtin')
            self.assertEqual(data['operation'], 'builtin_thermochemistry')
            self.assertEqual(data['mode_count'], 3)
            self.assertEqual(data['rotational_symmetry_number'], 2)
            self.assertAlmostEqual(data['electronic_energy']['value'], -17.211014142109079, places=10)
            self.assertGreater(data['zero_point_energy']['hartree'], 0.02)

            # Backend flag conflict guards (including builtin-only cutoff and B_av under --shermo)
            for extra in (
                ['--backend', 'shermo'],
                ['--shermo', str(xyz), '--low-frequency-cutoff', '50'],
                ['--shermo', str(xyz), '--grimme-b-av', '2e-44'],
            ):
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    bad_code = main([
                        'thermochemistry', str(REAL_FIXTURES / 'water_vib_ir.out'),
                        *extra,
                        '--geometry', str(xyz), '--frame', '0',
                        '--element-masses', 'O=15.994915', 'H=1.007825',
                        '--multiplicity', '1', '--confirm-reference',
                    ])
                self.assertEqual(bad_code, 2, extra)

    def test_real_cell_opt_fixtures_passed_and_maxstep(self):
        q_pass = quality_report(parse_output(REAL_FIXTURES / 'si2_cell_opt_passed.out'))
        self.assertEqual(q_pass['status'], 'passed')
        seg_pass = q_pass['segments'][0]
        self.assertEqual(seg_pass['status'], 'passed')
        self.assertTrue(seg_pass['geometry_converged'])
        self.assertTrue(seg_pass['last_optimization_criteria']['criteria']['pressure']['converged'])

        q_max = quality_report(parse_output(REAL_FIXTURES / 'si2_cell_opt_maxstep.out'))
        self.assertEqual(q_max['status'], 'not_passed')
        seg_max = q_max['segments'][0]
        self.assertEqual(seg_max['status'], 'failed')
        self.assertFalse(seg_max['last_optimization_criteria']['criteria']['pressure']['converged'])


@unittest.skipUnless(sys.platform == 'linux', 'MCP WorkspaceRoot targets Linux')
class Agent120NewToolsTests(unittest.TestCase):
    def test_mcp_parse_populations_and_compute_thermochemistry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / 'water_pop.out').write_bytes((REAL_FIXTURES / 'water_pop_rks.out').read_bytes())
            (root / 'water.voronoi').write_bytes((REAL_FIXTURES / 'water_pop_rks.voronoi').read_bytes())
            (root / 'vib.out').write_bytes((REAL_FIXTURES / 'water_vib_ir.out').read_bytes())
            (root / 'sp.out').write_bytes((REAL_FIXTURES / 'water_sp_passed.out').read_bytes())
            (root / 'water.xyz').write_text(WATER_XYZ, encoding='utf-8')

            with WorkspaceRoot.open(str(root)) as ws:
                pop_res = execute_tool(ws, 'cp2kkit_parse_populations', {'path': 'water_pop.out'})
                self.assertTrue(pop_res['ok'], pop_res)
                self.assertEqual(pop_res['tool_contract_version'], TOOL_CONTRACT_VERSION)
                self.assertEqual(pop_res['data']['methods_found'], ['hirshfeld', 'lowdin', 'mulliken'])
                self.assertTrue(pop_res['data']['all_complete'])

                voro_res = execute_tool(ws, 'cp2kkit_parse_populations', {'path': 'water.voronoi'})
                self.assertTrue(voro_res['ok'], voro_res)
                self.assertEqual(voro_res['data']['source_format'], 'cp2k_voronoi')

                # Table projection budget enforces limit_exceeded cleanly
                with patch('cp2kkit.agent.MAX_POPULATION_TABLES', 2):
                    over_res = execute_tool(ws, 'cp2kkit_parse_populations', {'path': 'water_pop.out'})
                self.assertFalse(over_res['ok'])
                self.assertEqual(over_res['error']['code'], 'limit_exceeded')
                self.assertEqual(over_res['error']['details']['limit'], 'max_population_tables')

                thermo_res = execute_tool(ws, 'cp2kkit_compute_thermochemistry', {
                    'vibration_path': 'vib.out',
                    'energy_path': 'sp.out',
                    'geometry_path': 'water.xyz',
                    'frame': 0,
                    'element_masses': {'O': 15.994915, 'H': 1.007825},
                    'multiplicity': 1,
                    'symmetry_number': 2,
                    'low_frequency': 'truhlar',
                    'confirm_reference': True,
                })
                self.assertTrue(thermo_res['ok'], thermo_res)
                self.assertEqual(thermo_res['data']['backend'], 'builtin')
                self.assertEqual(thermo_res['data']['low_frequency_treatment'], 'truhlar')
                self.assertEqual(thermo_res['data']['vibration_source']['path'], 'vib.out')
                self.assertEqual(thermo_res['data']['energy_source']['path'], 'sp.out')
                self.assertGreater(thermo_res['data']['zero_point_energy']['hartree'], 0.02)

                # Population input settings accepted in cp2kkit_preview_input
                prev = execute_tool(ws, 'cp2kkit_preview_input', {
                    'structure_path': 'water.xyz',
                    'settings': {
                        'periodic': 'NONE',
                        'mulliken': True,
                        'hirshfeld': True,
                        'hirshfeld_shape_function': 'DENSITY',
                    },
                })
                self.assertTrue(prev['ok'], prev)
                self.assertIn('&MULLIKEN ON', prev['data']['input_text'])
                self.assertIn('SHAPE_FUNCTION DENSITY', prev['data']['input_text'])


if __name__ == '__main__':
    unittest.main()
