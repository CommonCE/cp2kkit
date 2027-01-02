"""Regression tests for Poisson solver selection, WAVELET box/placement checks,
real CP2K 2026.2 restart parsing, and anonymized real CP2K 2026.2 output fixtures.
"""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest

from cp2kkit.cli import build_parser
from cp2kkit.discovery import discover
from cp2kkit.errors import KitError, ParseError
from cp2kkit.input_tui import command_arguments, visible_fields
from cp2kkit.input_editor import FIELDS
from cp2kkit.inputgen import InputSettings, POISSON_SOLVERS, generate_input
from cp2kkit.menu_registry import BY_NUMBER
from cp2kkit.parser import parse_output
from cp2kkit.quality import quality_report
from cp2kkit.structure import read_restart_text, read_structure

ROOT = Path(__file__).resolve().parents[1]
REAL_FIXTURES = ROOT / "tests" / "fixtures" / "cp2k-2026.2-real"


class PoissonSolverAndWaveletBoxTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="cp2kkit-poisson-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.water_xyz = self.root / "water.xyz"
        self.water_xyz.write_text(
            "3\nDistorted water\n"
            "O 0.000000 0.000000 0.000000\n"
            "H 0.000000 0.820000 0.650000\n"
            "H 0.000000 -0.820000 0.650000\n",
            encoding="utf-8",
        )
        self.water = read_structure(self.water_xyz)
        self.base = InputSettings(project="water", periodic="NONE", vacuum=4.0)

    def test_auto_isolated_wavelet_builds_centered_cubic_cell(self):
        text, m = generate_input(self.water, self.base)
        self.assertEqual(m["poisson_solver"], "WAVELET")
        self.assertEqual(m["poisson_solver_origin"], "auto")
        self.assertIn("POISSON_SOLVER WAVELET", text)
        cell = m["generated_structure"]["cell"]
        # Max span is y: 1.64 A -> side = 1.64 + 2*4.0 = 9.64 A (cubic).
        self.assertEqual(cell, [[9.64, 0.0, 0.0], [0.0, 9.64, 0.0], [0.0, 0.0, 9.64]])
        self.assertTrue(m["coordinates_translated"])
        positions = m["generated_structure"]["positions"]
        for axis in range(3):
            lo = min(row[axis] for row in positions)
            hi = max(row[axis] for row in positions)
            self.assertAlmostEqual((lo + hi) / 2.0, 9.64 / 2.0, places=6)
            self.assertGreaterEqual(lo, 4.0 - 1e-6)
            self.assertLessEqual(hi, 9.64 - 4.0 + 1e-6)

    def test_explicit_non_cubic_or_uncentered_wavelet_cell_is_rejected(self):
        with self.assertRaisesRegex(KitError, "cubic orthorhombic cell"):
            generate_input(self.water, replace(self.base, cell=(8.0, 9.0, 10.0)))
        with self.assertRaisesRegex(KitError, "strictly inside"):
            generate_input(self.water, replace(self.base, cell=(9.0, 9.0, 9.0)))
        near_face = replace(self.water, positions=[[0.5, 4.5, 4.5], [1.2, 5.2, 4.5], [1.2, 3.8, 4.5]])
        with self.assertRaisesRegex(KitError, "clearance from every cell face"):
            generate_input(near_face, replace(self.base, cell=(9.0, 9.0, 9.0)))
        tight = replace(self.water, positions=[[2.0, 4.5, 4.5], [2.7, 5.2, 4.5], [2.7, 3.8, 4.5]])
        _, m = generate_input(tight, replace(self.base, cell=(9.0, 9.0, 9.0)))
        self.assertTrue(any("< 3.0 angstrom" in w for w in m["warnings"]))

    def test_explicit_mt_allows_non_cubic_isolated_cell_and_preserves_orthorhombic_auto_box(self):
        text, m = generate_input(self.water, replace(self.base, cell=(8.0, 9.0, 10.0), poisson_solver="MT"))
        self.assertEqual(m["poisson_solver"], "MT")
        self.assertEqual(m["poisson_solver_origin"], "user_explicit")
        self.assertIn("POISSON_SOLVER MT", text)
        self.assertTrue(any("twice the electronic-density extent" in w for w in m["warnings"]))

        _, auto_mt = generate_input(self.water, replace(self.base, poisson_solver="MT"))
        self.assertEqual(auto_mt["generated_structure"]["cell"], [[8.0, 0.0, 0.0], [0.0, 9.64, 0.0], [0.0, 0.0, 8.65]])

    def test_poisson_solver_periodicity_method_and_vibration_gates(self):
        centered = replace(self.water, positions=[[5.0, 5.0, 5.0], [5.0, 5.8, 5.6], [5.0, 4.2, 5.6]])
        # Incompatible (periodic, solver) pairs
        for periodic, solver, cell in (
            ("NONE", "PERIODIC", (10.0, 10.0, 10.0)),
            ("XYZ", "MT", (10.0, 10.0, 10.0)),
            ("X", "WAVELET", (10.0, 10.0, 10.0)),
            ("Y", "WAVELET", (10.0, 10.0, 10.0)),
            ("Z", "WAVELET", (10.0, 10.0, 10.0)),
        ):
            with self.subTest(periodic=periodic, solver=solver), self.assertRaises(KitError):
                generate_input(centered, InputSettings(project="w", periodic=periodic, cell=cell, poisson_solver=solver))
        # Valid 2D WAVELET / MT / ANALYTIC and 3D WAVELET
        for periodic, solver in (("XY", "WAVELET"), ("XZ", "MT"), ("XYZ", "WAVELET"), ("NONE", "ANALYTIC")):
            with self.subTest(periodic=periodic, solver=solver):
                _, m = generate_input(centered, InputSettings(project="w", periodic=periodic,
                                                              cell=(10.0, 10.0, 10.0), poisson_solver=solver))
                self.assertEqual(m["poisson_solver"], solver)
                self.assertEqual(m["poisson_solver_origin"], "user_explicit")
        # Skew cell rejected for MT and 2D WAVELET
        skew = replace(centered, cell=[[10.0, 0.0, 0.0], [2.0, 10.0, 0.0], [0.0, 0.0, 10.0]], pbc=[True, True, False])
        for solver in ("MT", "WAVELET"):
            with self.subTest(skew_solver=solver), self.assertRaisesRegex(KitError, "orthorhombic"):
                generate_input(skew, InputSettings(project="w", periodic="XY", poisson_solver=solver))
        # GFN-xTB rejects explicit poisson_solver
        with self.assertRaisesRegex(KitError, "poisson_solver"):
            generate_input(self.water, InputSettings(project="w", method="GFN1-xTB", periodic="NONE", poisson_solver="MT"))
        # VIBRATIONAL_ANALYSIS enforces matching solver preset
        with self.assertRaisesRegex(KitError, "MT"):
            generate_input(self.water, InputSettings(project="w", run_type="VIBRATIONAL_ANALYSIS",
                                                     periodic="NONE", poisson_solver="WAVELET"))
        _, vib_mt = generate_input(self.water, InputSettings(project="w", run_type="VIBRATIONAL_ANALYSIS",
                                                             periodic="NONE", poisson_solver="MT"))
        self.assertEqual(vib_mt["poisson_solver"], "MT")
        self.assertEqual(vib_mt["poisson_solver_origin"], "user_explicit")

    def test_cli_config_replay_and_menu_214_parity(self):
        self.assertEqual(BY_NUMBER[214].field, "poisson_solver")
        settings = replace(self.base, cell=(8.0, 9.0, 10.0), poisson_solver="MT")
        argv = command_arguments(self.water_xyz, 0, self.root / "out.inp", settings)
        self.assertIn("--poisson-solver=MT", argv)
        parsed = build_parser().parse_args(argv[3:])
        self.assertEqual(parsed.poisson_solver, "MT")
        auto_parsed = build_parser().parse_args(["generate-input", "--poisson-solver", "auto"])
        self.assertIsNone(auto_parsed.poisson_solver)
        # Config round-trip
        text, m = generate_input(self.water, settings)
        replayed = InputSettings.from_config(json.loads(json.dumps(m)))
        self.assertEqual(replayed.poisson_solver, "MT")
        self.assertEqual(generate_input(self.water, replayed)[0], text)
        # Hidden for xTB in TUI visibility
        dft_vis = {f.name for f in visible_fields(tuple(FIELDS.values()), {"method": "DFT", "periodic": "NONE",
                                                                          "run_type": "ENERGY", "scf": "ot",
                                                                          "optimizer": "BFGS", "functional": "PBE"})}
        xtb_vis = {f.name for f in visible_fields(tuple(FIELDS.values()), {"method": "GFN1-xTB", "periodic": "NONE",
                                                                          "run_type": "ENERGY", "scf": "ot",
                                                                          "optimizer": "BFGS", "functional": "PBE"})}
        self.assertIn("poisson_solver", dft_vis)
        self.assertNotIn("poisson_solver", xtb_vis)
        self.assertEqual(POISSON_SOLVERS, ("PERIODIC", "ANALYTIC", "MT", "WAVELET"))


class RealCp2k20262FixtureTests(unittest.TestCase):
    def test_real_restart_parses_multiple_unit_cell_and_rejects_supercells(self):
        restart_path = REAL_FIXTURES / "water_opt.restart"
        st = read_structure(restart_path)
        self.assertEqual(st.symbols, ["O", "H", "H"])
        self.assertEqual(st.pbc, [False, False, False])
        self.assertAlmostEqual(st.cell[0][0], 8.55, places=6)
        self.assertAlmostEqual(st.cell[1][1], 8.55, places=6)
        self.assertAlmostEqual(st.cell[2][2], 8.55, places=6)

        raw = restart_path.read_text(encoding="utf-8")
        # Non-identity MULTIPLE_UNIT_CELL in &CELL must fail closed
        bad_cell = raw.replace("MULTIPLE_UNIT_CELL 1 1 1", "MULTIPLE_UNIT_CELL 2 1 1", 1)
        with self.assertRaisesRegex(ParseError, "non-identity MULTIPLE_UNIT_CELL"):
            read_restart_text(bad_cell, {"path": "bad.restart"})
        # Non-identity MULTIPLE_UNIT_CELL in &TOPOLOGY must also fail closed
        parts = raw.rsplit("MULTIPLE_UNIT_CELL 1 1 1", 1)
        bad_topo = "MULTIPLE_UNIT_CELL 1 2 1".join(parts)
        with self.assertRaisesRegex(ParseError, "non-identity MULTIPLE_UNIT_CELL"):
            read_restart_text(bad_topo, {"path": "bad_topo.restart"})

    def test_real_cp2k_2026_2_output_matrix(self):
        cases = (
            ("water_sp_passed.out", "passed", ["passed"], 0),
            ("water_opt_passed.out", "passed", ["passed"], 3),
            ("water_opt_maxstep.out", "not_passed", ["failed"], 2),
            ("water_scf_abort.out", "not_passed", ["failed"], 0),
        )
        for filename, expected_status, expected_segs, expected_opt_steps in cases:
            with self.subTest(filename=filename):
                run = parse_output(REAL_FIXTURES / filename)
                self.assertEqual(run.software_version, "CP2K version 2026.2")
                report = quality_report(run)
                self.assertEqual(report["status"], expected_status)
                self.assertEqual([s["status"] for s in report["segments"]], expected_segs)
                self.assertEqual(report["segments"][0]["optimization_step_count"], expected_opt_steps)

        # Derived mid-run truncated case and two-segment restart-chain case in temp dir
        with tempfile.TemporaryDirectory(prefix="cp2kkit-real-matrix-") as tmp:
            root = Path(tmp)
            maxstep_lines = (REAL_FIXTURES / "water_opt_maxstep.out").read_text(encoding="utf-8").splitlines()
            cut = next(i for i, ln in enumerate(maxstep_lines) if "MAXIMUM NUMBER OF OPTIMIZATION STEPS" in ln)
            trunc = root / "truncated.out"
            trunc.write_text("\n".join(maxstep_lines[:cut]) + "\n", encoding="utf-8")
            trunc_q = quality_report(parse_output(trunc))
            self.assertEqual(trunc_q["status"], "not_passed")
            self.assertEqual(trunc_q["segments"][0]["status"], "incomplete_or_unknown")

            chain = root / "restart_chain.out"
            chain.write_text(
                (REAL_FIXTURES / "water_opt_maxstep.out").read_text(encoding="utf-8")
                + (REAL_FIXTURES / "water_sp_passed.out").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            chain_run = parse_output(chain)
            self.assertEqual(len(chain_run.segments), 2)
            chain_q = quality_report(chain_run)
            self.assertEqual(chain_q["status"], "not_passed")
            self.assertEqual([s["status"] for s in chain_q["segments"]], ["failed", "passed"])

            projects = discover(REAL_FIXTURES)
            self.assertEqual(
                [p.name for p in projects],
                [
                    "h2o",
                    "h2o_sccs",
                    "o2",
                    "si2",
                    "si2-1",
                    "slab_gce",
                    "slab_wf",
                    "w_auto",
                    "water_maxstep",
                    "water_opt",
                    "water_scffail",
                ],
            )


if __name__ == "__main__":
    unittest.main()
