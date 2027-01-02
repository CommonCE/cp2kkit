"""Tests for 0.6.2 electronic structure inputs (620-622), DOS/PDOS/.bs parsers, CLI, TUI, and MCP 1.3.0."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from cp2kkit import cli
from cp2kkit.agent import TOOL_CONTRACT_VERSION, execute_tool
from cp2kkit.agent_workspace import WorkspaceRoot
from cp2kkit.band_results import export_band_structure, parse_band_structure, parse_band_structure_text
from cp2kkit.dos_results import analyze_dos, analyze_dos_texts, export_dos_spectrum
from cp2kkit.electronic_structure import format_band_kpoint_sets, parse_band_kpoint_sets
from cp2kkit.errors import KitError, MissingDependency, OutputExists, ParseError
from cp2kkit.input_editor import run_editor
from cp2kkit.input_tui import command_arguments
from cp2kkit.inputgen import InputSettings, generate_input
from cp2kkit.structure import Structure

HAS_MPL = importlib.util.find_spec("matplotlib") is not None
FIXTURES = Path(__file__).parent / "fixtures"
REAL_FIXTURES = FIXTURES / "cp2k-2026.2-real"
ROOT = Path(__file__).resolve().parents[1]


class TTY(io.StringIO):
    def isatty(self):
        return True


def _si2_structure() -> Structure:
    return Structure(
        symbols=["Si", "Si"],
        positions=[[0.0, 0.0, 0.0], [1.3575, 1.3575, 1.3575]],
        cell=[[0.0, 2.715, 2.715], [2.715, 0.0, 2.715], [2.715, 2.715, 0.0]],
        pbc=[True, True, True],
        source={"path": "si2.extxyz"},
    )


def _h2o_structure() -> Structure:
    return Structure(
        symbols=["O", "H", "H"],
        positions=[[5.0, 5.0, 5.1173], [5.0, 5.7572, 4.5308], [5.0, 4.2428, 4.5308]],
        cell=[[10.0, 0.0, 0.0], [0.0, 10.0, 0.0], [0.0, 0.0, 10.0]],
        pbc=[False, False, False],
        source={"path": "h2o.extxyz"},
    )


class ElectronicStructureInputTests(unittest.TestCase):
    def test_dos_pdos_curve_and_ldos_generation(self):
        text, manifest = generate_input(
            _si2_structure(),
            InputSettings(
                scf="diag",
                kpoints=(2, 2, 2),
                added_mos=6,
                dos=True,
                dos_delta_e=0.005,
                dos_nlumo=-1,
                dos_ndigits=8,
                dos_curve=True,
                dos_curve_unit="EV",
                dos_curve_zero="FERMI",
                dos_broaden_type="PSEUDO_VOIGT",
                dos_broaden_width_ev=0.15,
                dos_voigt_mixing=0.4,
                pdos=True,
                pdos_components=True,
                ldos_atoms="1-2",
            ),
        )
        self.assertIn("      &DOS ON\n", text)
        self.assertIn("        DELTA_E 0.005\n", text)
        self.assertIn("        NLUMO -1\n", text)
        self.assertIn("        NDIGITS 8\n", text)
        self.assertIn("        &PDOS\n          COMPONENTS T\n        &END PDOS\n", text)
        self.assertIn("        &LDOS\n          COMPONENTS T\n          LIST 1 2\n        &END LDOS\n", text)
        self.assertIn("          ENERGY_UNIT EV\n          ENERGY_ZERO FERMI\n", text)
        self.assertIn("            TYPE PSEUDO_VOIGT\n            WIDTH [eV] 0.15\n            VOIGT_MIXING 0.4\n", text)
        meta = manifest["electronic_structure_output"]["dos"]
        self.assertTrue(meta["enabled"])
        self.assertTrue(meta["pdos_enabled"])
        self.assertTrue(meta["curve"]["enabled"])
        self.assertEqual(meta["ldos_atoms"], [1, 2])
        self.assertEqual(meta["curve"]["broaden_type"], "PSEUDO_VOIGT")

    def test_band_structure_multi_segment_and_replay_roundtrip(self):
        raw_path = "GAMMA:0,0,0;X:0.5,0,0.5|K:0.375,0.375,0.75;GAMMA:0,0,0"
        parsed = parse_band_kpoint_sets(raw_path)
        self.assertEqual(len(parsed), 2)
        self.assertEqual(format_band_kpoint_sets(parsed), raw_path)

        settings = InputSettings(
            scf="diag",
            kpoints=(2, 2, 2),
            added_mos=6,
            band_structure=True,
            band_kpoint_sets=parsed,
            band_npoints=12,
            band_units="B_VECTOR",
            band_added_mos=8,
            band_file_name="si2_custom.bs",
        )
        text, manifest = generate_input(_si2_structure(), settings)
        self.assertIn("      &BAND_STRUCTURE\n", text)
        self.assertIn("        FILE_NAME si2_custom.bs\n", text)
        self.assertIn("        ADDED_MOS 8\n", text)
        self.assertEqual(text.count("        &KPOINT_SET\n"), 2)
        self.assertIn("          SPECIAL_POINT GAMMA 0.00000000 0.00000000 0.00000000\n", text)
        self.assertIn("          SPECIAL_POINT K 0.37500000 0.37500000 0.75000000\n", text)
        # Config round-trip
        reloaded = InputSettings.from_config(manifest)
        text2, _ = generate_input(_si2_structure(), reloaded)
        self.assertEqual(text, text2)
        # CLI replay round-trip
        argv = command_arguments("si2.extxyz", -1, "out.inp", settings)[3:]
        parsed_cli = cli.build_parser().parse_args(argv)
        self.assertTrue(parsed_cli.band_structure)
        self.assertEqual(parsed_cli.band_kpoint_sets, parsed)
        self.assertEqual(parsed_cli.band_npoints, 12)

    def test_electronic_structure_prerequisite_gates(self):
        si2 = _si2_structure()
        h2o = _h2o_structure()
        kpath = parse_band_kpoint_sets("GAMMA:0,0,0;X:0.5,0,0.5")

        # k-point PDOS without --dos-curve rejected (CP2K qs_pdos.F)
        with self.assertRaisesRegex(KitError, "dos_curve"):
            generate_input(si2, InputSettings(scf="diag", kpoints=(2, 2, 2), pdos=True))

        # Band structure requires periodic != NONE
        with self.assertRaisesRegex(KitError, "periodic"):
            generate_input(h2o, InputSettings(poisson_solver="MT", scf="diag", band_structure=True, band_kpoint_sets=kpath))

        # Band structure requires diag (never switches from OT silently)
        with self.assertRaisesRegex(KitError, "diagonalization"):
            generate_input(si2, InputSettings(scf="ot", band_structure=True, band_kpoint_sets=kpath))

        # Band structure requires explicit k-path
        with self.assertRaisesRegex(KitError, "band_kpoint_sets"):
            generate_input(si2, InputSettings(scf="diag", band_structure=True))

        # Voigt mixing requires PSEUDO_VOIGT
        with self.assertRaisesRegex(KitError, "PSEUDO_VOIGT"):
            generate_input(h2o, InputSettings(dos=True, dos_curve=True, dos_voigt_mixing=0.5))

        # Inactive retained sub-options rejected
        with self.assertRaisesRegex(KitError, "dos_curve"):
            generate_input(h2o, InputSettings(dos_broaden_width_ev=0.2))
        with self.assertRaisesRegex(KitError, "band_structure"):
            generate_input(si2, InputSettings(band_npoints=10))

        # Legacy CP2K version, GAPW, xTB, VIB, CDD rejected
        with self.assertRaisesRegex(KitError, "2026.2"):
            generate_input(h2o, InputSettings(cp2k_version="2026.1", dos=True))
        with self.assertRaisesRegex(KitError, "GAPW"):
            generate_input(h2o, InputSettings(basis="ae-6-31g-star", dos=True))
        with self.assertRaisesRegex(KitError, "GFN-xTB"):
            generate_input(h2o, InputSettings(method="GFN1-xTB", dos=True))
        with self.assertRaisesRegex(KitError, "VIBRATIONAL_ANALYSIS"):
            generate_input(h2o, InputSettings(run_type="VIBRATIONAL_ANALYSIS", dos=True))
        with self.assertRaisesRegex(KitError, "density_difference"):
            generate_input(
                h2o,
                InputSettings(
                    density_difference=True,
                    fragment_a_indices="1",
                    fragment_a_charge=0,
                    fragment_a_multiplicity=1,
                    fragment_b_charge=0,
                    fragment_b_multiplicity=1,
                    dos=True,
                ),
            )

    def test_tui_direct_editors_620_621_622(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "si2.extxyz"
            src.write_text(
                '2\nLattice="0 2.715 2.715 2.715 0 2.715 2.715 2.715 0" Properties=species:S:1:pos:R:3 pbc="T T T"\n'
                "Si 0 0 0\nSi 1.3575 1.3575 1.3575\n",
                encoding="utf-8",
            )
            out = Path(tmp) / "si2.inp"
            # Switch to diag, enable 620 DOS + CURVE, 621 PDOS, 622 BAND_STRUCTURE, generate
            script = "\n".join([
                "4", "diag",
                "620", "y", "y", "0.005", "-1", "", "EV", "AUTO", "GAUSSIAN", "0.1",
                "621", "y", "off", "y",
                "622", "y", "GAMMA:0,0,0;X:0.5,0,0.5", "10", "B_VECTOR", "4", "",
                "0",
            ]) + "\n"
            stdout = TTY()
            rc = run_editor(str(src), -1, str(out), InputSettings(), stdin=TTY(script), stdout=stdout, plain=True)
            self.assertEqual(rc, 0)
            text = out.read_text(encoding="utf-8")
            self.assertIn("&DOS ON", text)
            self.assertIn("&PDOS", text)
            self.assertIn("&CURVE", text)
            self.assertIn("&BAND_STRUCTURE", text)


class DosAndBandAnalysisTests(unittest.TestCase):
    _SYNTH_PDOS_A = """\
# Projected DOS for atomic kind O at iteration step i = 0
# E(Fermi) =    -0.250000 a.u. =    -6.802847 eV
# E(HOCO)  =    -0.250000 a.u. =    -6.802847 eV
#          MO Energy[a.u.]      Occupation             Total                 s                 p
       1         -0.500000        2.000000        0.80000000        0.80000000        0.00000000
       2         -0.250000        2.000000        0.90000000        0.10000000        0.80000000
       3          0.100000        0.000000        0.40000000        0.20000000        0.20000000
"""
    _SYNTH_BS_UKS = """\
# Set 1: 2 special points, 3 k-points, 2 bands
#  Special point 1   0.00000000   0.00000000   0.00000000  GAMMA
#  Special point 2   0.50000000   0.00000000   0.00000000  X
#  Point 1      Spin 1:  0.00000000  0.00000000  0.00000000  0.33333333
#   Band    Energy [eV]     Occupation
       1     1.00000000     1.00000000
       2     3.50000000     0.00000000
#  Point 1      Spin 2:  0.00000000  0.00000000  0.00000000  0.33333333
#   Band    Energy [eV]     Occupation
       1     0.80000000     1.00000000
       2     3.60000000     0.00000000
#  Point 2      Spin 1:  0.25000000  0.00000000  0.00000000  0.33333333
#   Band    Energy [eV]     Occupation
       1     0.90000000     1.00000000
       2     2.80000000     0.00000000
#  Point 2      Spin 2:  0.25000000  0.00000000  0.00000000  0.33333333
#   Band    Energy [eV]     Occupation
       1     0.70000000     1.00000000
       2     3.00000000     0.00000000
#  Point 3      Spin 1:  0.50000000  0.00000000  0.00000000  0.33333333
#   Band    Energy [eV]     Occupation
       1     0.50000000     1.00000000
       2     2.20000000     0.00000000
#  Point 3      Spin 2:  0.50000000  0.00000000  0.00000000  0.33333333
#   Band    Energy [eV]     Occupation
       1     0.40000000     1.00000000
       2     2.50000000     0.00000000
"""

    def test_discrete_pdos_broadening_export_and_collision(self):
        prov = {"path": "mol-k1-1.pdos", "sha256": "a" * 64, "size_bytes": len(self._SYNTH_PDOS_A)}
        report = analyze_dos_texts([(self._SYNTH_PDOS_A, prov)], lineshape="pseudo_voigt", fwhm_ev=0.2, points=201)
        self.assertEqual(report["source_mode"], "pdos_discrete")
        self.assertEqual(report["gap_type"], "gapped")
        self.assertAlmostEqual(report["band_gap_ev"], 0.35 * 27.211386245988, places=4)
        self.assertIn("O_s", report["curves"])
        self.assertIn("O_p", report["curves"])
        with tempfile.TemporaryDirectory() as tmp:
            csv_out = Path(tmp) / "dos.csv"
            written = export_dos_spectrum(csv_out, report, plot_png=False)
            self.assertEqual(len(written), 2)
            self.assertTrue(csv_out.exists())
            self.assertTrue(Path(str(csv_out) + ".json").exists())
            with self.assertRaises(OutputExists):
                export_dos_spectrum(csv_out, report, plot_png=False)
            if HAS_MPL:
                png_out = Path(tmp) / "dos_plot.png"
                w_png = export_dos_spectrum(png_out, report, plot_png=True)
                self.assertEqual(len(w_png), 3)
                self.assertTrue(png_out.read_bytes().startswith(b"\x89PNG"))

    def test_uks_band_structure_indirect_and_direct_gap_and_kpoint_dos(self):
        prov = {"path": "uks.bs", "sha256": "b" * 64, "size_bytes": len(self._SYNTH_BS_UKS)}
        bs = parse_band_structure_text(
            self._SYNTH_BS_UKS,
            prov,
            cell_angstrom=[[5.0, 0.0, 0.0], [0.0, 5.0, 0.0], [0.0, 0.0, 5.0]],
        )
        self.assertTrue(bs["spin_polarized"])
        self.assertEqual(bs["gap_type"], "indirect")
        self.assertEqual(bs["k_distance_unit"], "angstrom^-1")
        self.assertAlmostEqual(bs["vbm"]["energy_ev"], 1.0, places=6)
        self.assertAlmostEqual(bs["cbm"]["energy_ev"], 2.2, places=6)
        self.assertAlmostEqual(bs["indirect_gap_ev"], 1.2, places=6)
        self.assertAlmostEqual(bs["direct_gap_ev"], 1.7, places=6)

        # K-point eigenvalue DOS from .bs
        dos_from_bs = analyze_dos_texts([(self._SYNTH_BS_UKS, prov)], points=101)
        self.assertEqual(dos_from_bs["source_mode"], "kpoint_eigenvalues_bs")
        self.assertAlmostEqual(dos_from_bs["band_gap_ev"], 1.2, places=6)
        self.assertIn("total_spin1", dos_from_bs["curves"])
        self.assertIn("total_spin2", dos_from_bs["curves"])

        with tempfile.TemporaryDirectory() as tmp:
            csv_out = Path(tmp) / "band.csv"
            written = export_band_structure(csv_out, bs, plot_png=False)
            self.assertEqual(len(written), 2)
            with self.assertRaises(OutputExists):
                export_band_structure(csv_out, bs, plot_png=False)
            if HAS_MPL:
                png_out = Path(tmp) / "band_plot.png"
                w_png = export_band_structure(png_out, bs, plot_png=True, e_min_ev=-2.0, e_max_ev=4.0)
                self.assertEqual(len(w_png), 3)
                self.assertTrue(png_out.read_bytes().startswith(b"\x89PNG"))

    def test_malformed_dos_and_bs_rejected(self):
        prov = {"path": "bad.bs", "sha256": "c" * 64, "size_bytes": 10}
        with self.assertRaises(ParseError):
            parse_band_structure_text("not a band file\n", prov)
        with self.assertRaises(ParseError):
            analyze_dos_texts([("not a dos file\n", prov)])

    def test_real_cp2k_2026_2_dos_pdos_bs_fixtures_cli_and_mcp(self):
        bs_path = REAL_FIXTURES / "si2_eb.bs"
        dos_raw = REAL_FIXTURES / "si2_eb-1.dos"
        pdos_o = REAL_FIXTURES / "h2o_sccs-k1-1.pdos"
        pdos_h = REAL_FIXTURES / "h2o_sccs-k2-1.pdos"
        if not bs_path.exists():
            self.skipTest("Real CP2K 2026.2 DOS/band fixtures not installed yet")

        bs = parse_band_structure(bs_path)
        self.assertEqual(bs["gap_type"], "indirect")
        self.assertGreater(bs["indirect_gap_ev"], 0.4)
        self.assertGreater(bs["direct_gap_ev"], bs["indirect_gap_ev"])

        dos_rep = analyze_dos([pdos_o, pdos_h])
        self.assertEqual(dos_rep["source_mode"], "pdos_discrete")
        self.assertGreater(dos_rep["band_gap_ev"], 10.0)
        self.assertIn("O_p", dos_rep["curves"])
        self.assertIn("H_s", dos_rep["curves"])

        raw_rep = analyze_dos([dos_raw])
        self.assertEqual(raw_rep["source_mode"], "dos_raw")

        # CLI subprocess smoke
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONDONTWRITEBYTECODE="1")
        proc_bs = subprocess.run(
            [sys.executable, "-m", "cp2kkit", "band-structure", str(bs_path)],
            capture_output=True, text=True, env=env, timeout=15,
        )
        self.assertEqual(proc_bs.returncode, 0, proc_bs.stderr)
        bs_json = json.loads(proc_bs.stdout)
        self.assertEqual(bs_json["gap_type"], "indirect")

        proc_dos = subprocess.run(
            [sys.executable, "-m", "cp2kkit", "dos", str(pdos_o), str(pdos_h)],
            capture_output=True, text=True, env=env, timeout=15,
        )
        self.assertEqual(proc_dos.returncode, 0, proc_dos.stderr)
        dos_json = json.loads(proc_dos.stdout)
        self.assertEqual(dos_json["source_mode"], "pdos_discrete")

        # MCP 1.3.0 read-only tools
        if sys.platform == "linux":
            with tempfile.TemporaryDirectory() as tmp:
                ws = Path(tmp).resolve()
                for src in (bs_path, pdos_o, pdos_h):
                    (ws / src.name).write_bytes(src.read_bytes())
                with WorkspaceRoot.open(ws) as root:
                    res_dos = execute_tool(root, "cp2kkit_analyze_dos", {"paths": [pdos_o.name, pdos_h.name]})
                    self.assertTrue(res_dos["ok"], res_dos)
                    self.assertEqual(res_dos["tool_contract_version"], TOOL_CONTRACT_VERSION)
                    self.assertGreater(res_dos["data"]["band_gap_ev"], 10.0)
                    self.assertTrue(res_dos["data"]["downsampled"])

                    res_bs = execute_tool(root, "cp2kkit_analyze_band_structure", {"path": bs_path.name})
                    self.assertTrue(res_bs["ok"], res_bs)
                    self.assertEqual(res_bs["data"]["gap_type"], "indirect")

    def test_review_regressions_metallic_band_spin_names_classic_pdos_cli_and_mcp(self):
        # 1. Smeared metallic band structure where same band crosses E_F with monotonic occupations
        metal_bs = (
            "# Set 1: 2 special points, 3 k-points, 2 bands\n"
            "#  Special point 1   0.00000000   0.00000000   0.00000000  GAMMA\n"
            "#  Special point 2   0.50000000   0.00000000   0.00000000  X\n"
            "#  Point   1  Spin   1:    0.00000000    0.00000000    0.00000000   0.33333333\n"
            "#   Band    Energy [eV]     Occupation\n"
            "       1      -2.00000000     2.00000000\n"
            "       2      -0.30000000     1.80000000\n"
            "#  Point   2  Spin   1:    0.25000000    0.00000000    0.00000000   0.33333333\n"
            "#   Band    Energy [eV]     Occupation\n"
            "       1      -1.80000000     2.00000000\n"
            "       2       0.10000000     0.30000000\n"
            "#  Point   3  Spin   1:    0.50000000    0.00000000    0.00000000   0.33333333\n"
            "#   Band    Energy [eV]     Occupation\n"
            "       1      -1.50000000     2.00000000\n"
            "       2       0.80000000     0.01000000\n"
        )
        m_rep = parse_band_structure_text(
            metal_bs,
            {"path": "al.bs", "sha256": "1" * 64, "size_bytes": len(metal_bs)},
            fermi_energy_ev=0.0,
        )
        self.assertEqual(m_rep["gap_type"], "metallic")
        self.assertEqual(m_rep["indirect_gap_ev"], 0.0)
        self.assertEqual(m_rep["energy_zero_resolved"], "fermi")
        self.assertEqual(m_rep["spin_summaries"][0]["crossed_bands"], [2])

        # 2. Project names containing 'alpha' must not misclassify RKS or UKS beta files
        classic_rks = (
            "# Projected DOS for atomic kind Al at iteration step i = 0, E(Fermi) = -0.100000 a.u.\n"
            "#     MO Eigenvalue [a.u.]               Occupation                 s                 p\n"
            "       1         -0.200000                 2.000000          0.800000          0.200000\n"
            "       2          0.100000                 0.000000          0.200000          0.800000\n"
        )
        rks_rep = analyze_dos_texts([
            (classic_rks, {"path": "alpha_al2o3-k1-1.pdos", "sha256": "2" * 64, "size_bytes": len(classic_rks)})
        ])
        self.assertFalse(rks_rep["spin_polarized"])
        self.assertAlmostEqual(rks_rep["band_gap_ev"], 0.3 * 27.211386245988, places=4)

        uks_alpha = (
            "# Projected DOS for atomic kind Fe at iteration step i = 0, E(Fermi) = -0.100000 a.u.\n"
            "#     MO Eigenvalue[a.u.]  Occupation  s  d\n"
            "       1  -0.200000  1.000000  0.5  0.5\n"
            "       2   0.100000  0.000000  0.5  0.5\n"
        )
        uks_beta = (
            "# Projected DOS for atomic kind Fe at iteration step i = 0, E(Fermi) = -0.100000 a.u.\n"
            "#     MO Eigenvalue[a.u.]  Occupation  s  d\n"
            "       1  -0.150000  1.000000  0.5  0.5\n"
            "       2  -0.050000  0.000000  0.5  0.5\n"
        )
        uks_rep = analyze_dos_texts([
            (uks_alpha, {"path": "alpha_fe2o3-ALPHA_k1-1.pdos", "sha256": "3" * 64, "size_bytes": len(uks_alpha)}),
            (uks_beta, {"path": "alpha_fe2o3-BETA_k1-1.pdos", "sha256": "4" * 64, "size_bytes": len(uks_beta)}),
        ])
        self.assertTrue(uks_rep["spin_polarized"])
        # Gap across both spins is min(cbm) - max(vbm) = (-0.05) - (-0.15) = 0.10 Ha = 2.721 eV
        self.assertAlmostEqual(uks_rep["band_gap_ev"], 0.10 * 27.211386245988, places=4)

        # 3. Malformed ldos_atoms raises KitError (not ValueError), and out-of-bounds does not say 'Fixed-atom'
        with self.assertRaises(KitError):
            generate_input(_si2_structure(), InputSettings(ldos_atoms="bad"))
        with self.assertRaisesRegex(KitError, "Atom index exceeds"):
            generate_input(_si2_structure(), InputSettings(ldos_atoms="5"))

        # 4. Malformed --band-path exits with CLI exit code 2 (not uncaught traceback exit 1)
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONDONTWRITEBYTECODE="1")
        with tempfile.TemporaryDirectory() as tmp:
            xyz = Path(tmp) / "si.xyz"
            xyz.write_text("2\n\nSi 0 0 0\nSi 1.35 1.35 1.35\n", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "-m", "cp2kkit", "generate-input", str(xyz), "-o", str(Path(tmp) / "o.inp"),
                 "--band-structure", "--band-path", "NOT_A_VALID_PATH"],
                capture_output=True, text=True, env=env, timeout=15,
            )
            self.assertEqual(proc.returncode, 2, proc.stderr)

        # 5. MCP 1.3.0 redaction & strict schema bounds
        if sys.platform == "linux":
            with tempfile.TemporaryDirectory() as tmp:
                ws = Path(tmp).resolve()
                bad_bs = ws / "bad.bs"
                bad_bs.write_text("SECRET_RAW_LINE_TOKEN_XYZ\n", encoding="utf-8")
                bad_pdos = ws / "ok.pdos"
                bad_pdos.write_text(classic_rks, encoding="utf-8")
                with WorkspaceRoot.open(ws) as root:
                    err_bs = execute_tool(root, "cp2kkit_analyze_band_structure", {"path": "bad.bs"})
                    self.assertFalse(err_bs["ok"])
                    self.assertEqual(err_bs["error"]["code"], "parse_error")
                    self.assertNotIn("SECRET_RAW_LINE_TOKEN_XYZ", json.dumps(err_bs))

                    err_occ = execute_tool(root, "cp2kkit_analyze_dos", {"paths": ["ok.pdos"], "occ_threshold": 0.0})
                    self.assertFalse(err_occ["ok"])
                    self.assertEqual(err_occ["error"]["code"], "invalid_argument")

                    err_orphan = execute_tool(root, "cp2kkit_analyze_band_structure", {"path": "bad.bs", "frame": 0})
                    self.assertFalse(err_orphan["ok"])
                    self.assertEqual(err_orphan["error"]["code"], "invalid_argument")


if __name__ == "__main__":
    unittest.main()
