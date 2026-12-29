"""Tests for 0.6.1 Phase 1 SCF controls (EPS_DEFAULT, outer SCF, mixing, smearing) and restart controls."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

from cp2kkit.agent import execute_tool
from cp2kkit.agent_workspace import WorkspaceRoot
from cp2kkit.cli import main as cli_main
from cp2kkit.errors import KitError
from cp2kkit.input_editor import run_editor
from cp2kkit.input_tui import command_arguments
from cp2kkit.inputgen import InputSettings, generate_input
from cp2kkit.menu_registry import BY_NUMBER
from cp2kkit.structure import Structure

WATER_POS = [[0.0, 0.0, 0.0], [0.757, 0.586, 0.0], [-0.757, 0.586, 0.0]]
PERIODIC_CELL = [[10.0, 0.0, 0.0], [0.0, 10.0, 0.0], [0.0, 0.0, 10.0]]


def _water_structure(periodic: bool = False) -> Structure:
    return Structure(
        ["O", "H", "H"],
        [row.copy() for row in WATER_POS],
        [row.copy() for row in PERIODIC_CELL] if periodic else None,
        [True, True, True] if periodic else [False, False, False],
        {"path": "water.xyz"},
        0,
    )


class ScfSettingsTests(unittest.TestCase):
    def test_defaults_preserve_legacy_scf_and_restart_output(self):
        text_ot, m_ot = generate_input(_water_structure(True), InputSettings(project="w"))
        self.assertIn("EPS_DEFAULT 1.0E-11", text_ot)
        self.assertIn("&OUTER_SCF", text_ot)
        self.assertIn("BACKUP_COPIES 0", text_ot)
        self.assertNotIn("SCF_GUESS", text_ot)
        self.assertNotIn("WFN_RESTART_FILE_NAME", text_ot)
        self.assertTrue(m_ot["scf_controls"]["outer_scf_enabled"])
        self.assertEqual(m_ot["scf_controls"]["eps_default"], 1e-11)
        self.assertIsNone(m_ot["scf_controls"]["mixing"])
        self.assertIsNone(m_ot["scf_controls"]["smearing"])

        text_diag, m_diag = generate_input(_water_structure(True), InputSettings(project="w", scf="diag"))
        self.assertIn("METHOD BROYDEN_MIXING\n        ALPHA 0.4\n        NBROYDEN 8", text_diag)
        self.assertEqual(m_diag["scf_controls"]["mixing"]["method"], "BROYDEN_MIXING")
        self.assertEqual(m_diag["scf_controls"]["mixing"]["origin"], "default")

    def test_eps_default_and_outer_scf_toggle(self):
        text, manifest = generate_input(
            _water_structure(True),
            InputSettings(project="w", eps_default=1e-13, outer_scf=False),
        )
        self.assertIn("EPS_DEFAULT 1.0E-13", text)
        self.assertNotIn("&OUTER_SCF", text)
        self.assertFalse(manifest["scf_controls"]["outer_scf_enabled"])
        self.assertIsNone(manifest["scf_controls"]["max_outer_scf"])
        self.assertEqual(manifest["scf_controls"]["eps_default_origin"], "user_explicit")
        self.assertTrue(any("OUTER_SCF is explicitly disabled" in w for w in manifest["warnings"]))

        for bad in (0.0, -1e-10, 1.0, float("nan"), float("inf")):
            with self.assertRaises(KitError):
                generate_input(_water_structure(True), InputSettings(project="w", eps_default=bad))

        # Vibration rejects looser EPS_DEFAULT than 1e-14.
        with self.assertRaises(KitError):
            generate_input(
                _water_structure(False),
                InputSettings(project="w", run_type="VIBRATIONAL_ANALYSIS", eps_default=1e-12),
            )
        vib_text, vib_m = generate_input(
            _water_structure(False),
            InputSettings(project="w", run_type="VIBRATIONAL_ANALYSIS", eps_default=1e-15),
        )
        self.assertIn("EPS_DEFAULT 1.0E-15", vib_text)
        self.assertEqual(vib_m["scf_controls"]["eps_default"], 1e-15)

    def test_density_mixing_methods_and_validation(self):
        cases = (
            (
                dict(scf="diag", mixing_method="DIRECT_P_MIXING", mixing_alpha=0.25),
                ["METHOD DIRECT_P_MIXING", "ALPHA 0.25"],
                ["BETA", "NBUFFER", "NBROYDEN"],
            ),
            (
                dict(scf="diag", mixing_method="KERKER_MIXING", mixing_alpha=0.3, mixing_beta=1.5),
                ["METHOD KERKER_MIXING", "ALPHA 0.3", "BETA 1.5"],
                ["NBUFFER", "NBROYDEN"],
            ),
            (
                dict(scf="diag", mixing_method="PULAY_MIXING", mixing_alpha=0.2, mixing_beta=0.5, mixing_nbuffer=6),
                ["METHOD PULAY_MIXING", "ALPHA 0.2", "BETA 0.5", "NBUFFER 6"],
                ["NBROYDEN"],
            ),
            (
                dict(
                    scf="diag",
                    mixing_method="NEW_PULAY_MIXING",
                    mixing_alpha=0.2,
                    mixing_nbuffer=5,
                    mixing_qk=3.0,
                    mixing_qkappa=0.25,
                    mixing_qm=0.75,
                ),
                ["METHOD NEW_PULAY_MIXING", "ALPHA 0.2", "NBUFFER 5", "QK 3", "QKAPPA 0.25", "QM 0.75"],
                ["NBROYDEN"],
            ),
        )
        for kwargs, present, absent in cases:
            text, manifest = generate_input(_water_structure(True), InputSettings(project="w", **kwargs))
            for snippet in present:
                self.assertIn(snippet, text)
            for snippet in absent:
                self.assertNotIn(snippet, text)
            self.assertEqual(manifest["scf_controls"]["mixing"]["method"], kwargs["mixing_method"])

        # Reject mixing under OT, invalid combinations, and legacy version NEW_PULAY_MIXING.
        invalid_cases = (
            dict(scf="ot", mixing_method="PULAY_MIXING"),
            dict(scf="ot", mixing_alpha=0.2),
            dict(scf="diag", mixing_method="DIRECT_P_MIXING", mixing_beta=0.5),
            dict(scf="diag", mixing_method="DIRECT_P_MIXING", mixing_nbuffer=4),
            dict(scf="diag", mixing_method="KERKER_MIXING", mixing_nbuffer=4),
            dict(scf="diag", mixing_method="PULAY_MIXING", mixing_qk=3.0),
            dict(scf="diag", mixing_method="NEW_PULAY_MIXING", cp2k_version="2026.1"),
            dict(scf="diag", mixing_alpha=1.5),
            dict(scf="diag", mixing_alpha=0.0),
            dict(scf="diag", mixing_nbuffer=0),
        )
        for kwargs in invalid_cases:
            with self.assertRaises(KitError, msg=f"Should reject {kwargs}"):
                generate_input(_water_structure(True), InputSettings(project="w", **kwargs))

    def test_smearing_methods_and_cross_domain_gates(self):
        for method in ("GAUSSIAN", "METHFESSEL_PAXTON", "MARZARI_VANDERBILT"):
            text, manifest = generate_input(
                _water_structure(True),
                InputSettings(project="w", scf="diag", smearing_method=method, smearing_sigma=0.1),
            )
            self.assertIn(f"METHOD {method}", text)
            self.assertIn("SIGMA [eV] 0.1", text)
            self.assertNotIn("ELECTRONIC_TEMPERATURE", text)
            self.assertIn("ADDED_MOS 30", text)  # auto ADDED_MOS triggers for sigma smearing
            self.assertEqual(manifest["scf_controls"]["smearing"]["method"], method)
            self.assertEqual(manifest["scf_controls"]["smearing"]["sigma_ev"], 0.1)

        # FERMI_DIRAC explicit method still emits ELECTRONIC_TEMPERATURE [K].
        fd_text, _ = generate_input(
            _water_structure(True),
            InputSettings(project="w", scf="diag", smearing_method="FERMI_DIRAC", smearing=500.0),
        )
        self.assertIn("METHOD FERMI_DIRAC", fd_text)
        self.assertIn("ELECTRONIC_TEMPERATURE [K] 500", fd_text)

        # Reject invalid smearing combinations and ensure hybrid / MO-CUBE / vibration gates block sigma smearing.
        invalid_cases = (
            dict(scf="ot", smearing_method="GAUSSIAN", smearing_sigma=0.1),
            dict(scf="diag", smearing=300.0, smearing_sigma=0.1),
            dict(scf="diag", smearing_sigma=0.1),  # missing explicit method
            dict(scf="diag", smearing_method="GAUSSIAN"),  # missing sigma
            dict(scf="diag", smearing_method="GAUSSIAN", smearing=300.0),
            dict(scf="diag", smearing_method="FERMI_DIRAC"),  # missing temperature
            dict(scf="diag", smearing_method="METHFESSEL_PAXTON", smearing_sigma=0.1, cp2k_version="2026.1"),
            dict(scf="diag", smearing_method="GAUSSIAN", smearing_sigma=0.1, added_mos=0),
            dict(scf="diag", functional="PBE0", smearing_method="GAUSSIAN", smearing_sigma=0.1),
            dict(scf="diag", mo_cubes=True, smearing_method="GAUSSIAN", smearing_sigma=0.1),
        )
        for kwargs in invalid_cases:
            with self.assertRaises(KitError, msg=f"Should reject {kwargs}"):
                generate_input(_water_structure(True), InputSettings(project="w", **kwargs))


class RestartSettingsTests(unittest.TestCase):
    def test_wfn_and_motion_restart_controls(self):
        text, manifest = generate_input(
            _water_structure(True),
            InputSettings(
                project="w",
                run_type="GEO_OPT",
                wfn_restart_write=False,
                motion_restart_write=False,
                scf_guess="RESTART",
                wfn_restart_file="prev-RESTART.wfn",
            ),
        )
        self.assertIn("WFN_RESTART_FILE_NAME prev-RESTART.wfn", text)
        self.assertIn("SCF_GUESS RESTART", text)
        self.assertIn("&RESTART OFF", text)
        self.assertFalse(manifest["wavefunction_output"]["restart_enabled"])
        self.assertIsNone(manifest["wavefunction_output"]["restart_backup_copies"])
        self.assertFalse(manifest["motion_output"]["restart_enabled"])
        self.assertIsNone(manifest["motion_output"]["restart_backup_copies"])
        self.assertTrue(manifest["restart_template"]["enabled"])
        self.assertTrue(manifest["restart_template"]["emitted"])

        # CDD bundles reject a shared explicit wfn_restart_file across whole / fragment A / fragment B.
        with self.assertRaises(KitError):
            generate_input(
                _water_structure(False),
                InputSettings(
                    project="cdd_w",
                    run_type="ENERGY",
                    density_difference=True,
                    fragment_a_indices="1",
                    fragment_a_charge=0,
                    fragment_a_multiplicity=1,
                    fragment_b_charge=0,
                    fragment_b_multiplicity=1,
                    scf_guess="RESTART",
                    wfn_restart_file="whole-RESTART.wfn",
                ),
            )
        self.assertTrue(manifest["restart_template"]["filename_emitted"])
        self.assertEqual(manifest["restart_template"]["filename"], "prev-RESTART.wfn")

        text_bak, m_bak = generate_input(
            _water_structure(True),
            InputSettings(
                project="w",
                run_type="GEO_OPT",
                wfn_restart_backup_copies=3,
                motion_restart_backup_copies=2,
                scf_guess="ATOMIC",
            ),
        )
        self.assertIn("SCF_GUESS ATOMIC", text_bak)
        self.assertIn("BACKUP_COPIES 3", text_bak)
        self.assertIn("BACKUP_COPIES 2", text_bak)
        self.assertEqual(m_bak["wavefunction_output"]["restart_backup_copies"], 3)
        self.assertEqual(m_bak["motion_output"]["restart_backup_copies"], 2)

        invalid_cases = (
            dict(wfn_restart_file="prev.wfn"),  # requires explicit scf_guess=RESTART
            dict(scf_guess="ATOMIC", wfn_restart_file="prev.wfn"),
            dict(wfn_restart_write=False, wfn_restart_backup_copies=2),
            dict(run_type="GEO_OPT", motion_restart_write=False, motion_restart_backup_copies=1),
            dict(wfn_restart_backup_copies=-1),
            dict(motion_restart_backup_copies=-1),
            dict(scf_guess="BOGUS"),
        )
        for kwargs in invalid_cases:
            with self.assertRaises(KitError, msg=f"Should reject {kwargs}"):
                generate_input(_water_structure(True), InputSettings(project="w", **kwargs))

    def test_xtb_rejects_dft_only_scf_and_supports_motion_restart(self):
        with self.assertRaises(KitError):
            generate_input(_water_structure(False), InputSettings(project="w", method="GFN1-xTB", eps_default=1e-12))
        with self.assertRaises(KitError):
            generate_input(
                _water_structure(False),
                InputSettings(project="w", method="GFN1-xTB", scf="diag", mixing_method="PULAY_MIXING"),
            )
        with self.assertRaises(KitError):
            generate_input(_water_structure(False), InputSettings(project="w", method="GFN1-xTB", scf_guess="RESTART"))

        xtb_text, xtb_m = generate_input(
            _water_structure(False),
            InputSettings(
                project="w",
                method="GFN1-xTB",
                run_type="GEO_OPT",
                motion_restart_write=False,
            ),
        )
        self.assertIn("&RESTART OFF", xtb_text)
        self.assertFalse(xtb_m["motion_output"]["restart_enabled"])

    def test_cli_replay_and_config_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            xyz = root / "water.xyz"
            xyz.write_text(
                '3\nLattice="10 0 0 0 10 0 0 0 10" Properties=species:S:1:pos:R:3 pbc="T T T"\n'
                "O 0.0 0.0 0.0\nH 0.757 0.586 0.0\nH -0.757 0.586 0.0\n",
                encoding="utf-8",
            )
            out = root / "run.inp"
            rc = cli_main([
                "generate-input",
                str(xyz),
                "-o",
                str(out),
                "--write-json",
                "--scf",
                "diag",
                "--eps-default",
                "1e-12",
                "--mixing-method",
                "NEW_PULAY_MIXING",
                "--mixing-alpha",
                "0.2",
                "--mixing-nbuffer",
                "5",
                "--mixing-qk",
                "3.0",
                "--smearing-method",
                "MARZARI_VANDERBILT",
                "--smearing-sigma",
                "0.05",
                "--no-wfn-restart-write",
                "--scf-guess",
                "RESTART",
                "--wfn-restart-file",
                "seed.wfn",
            ])
            self.assertEqual(rc, 0)
            inp_text = out.read_text(encoding="utf-8")
            self.assertIn("METHOD NEW_PULAY_MIXING", inp_text)
            self.assertIn("METHOD MARZARI_VANDERBILT", inp_text)
            self.assertIn("SIGMA [eV] 0.05", inp_text)
            self.assertIn("&RESTART OFF", inp_text)
            self.assertIn("WFN_RESTART_FILE_NAME seed.wfn", inp_text)

            sidecar = json.loads(Path(str(out) + ".json").read_text(encoding="utf-8"))
            reloaded = InputSettings.from_config(sidecar)
            self.assertEqual(reloaded.mixing_method, "NEW_PULAY_MIXING")
            self.assertEqual(reloaded.smearing_method, "MARZARI_VANDERBILT")
            self.assertEqual(reloaded.smearing_sigma, 0.05)
            self.assertFalse(reloaded.wfn_restart_write)
            self.assertEqual(reloaded.scf_guess, "RESTART")
            self.assertEqual(reloaded.wfn_restart_file, "seed.wfn")

            # Replay emits --no-wfn-restart-write for False default-True booleans.
            replay = command_arguments(str(xyz), -1, str(out), reloaded)
            self.assertIn("--no-wfn-restart-write", replay)
            self.assertIn("--mixing-method=NEW_PULAY_MIXING", replay)
            self.assertIn("--smearing-method=MARZARI_VANDERBILT", replay)

    def test_tui_menu_registry_and_smearing_editor(self):
        for number in (304, 323, 330, 331, 340, 520, 521, 522, 523, 524):
            self.assertIn(number, BY_NUMBER)

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            xyz = root / "water.xyz"
            xyz.write_text(
                '3\nLattice="10 0 0 0 10 0 0 0 10" Properties=species:S:1:pos:R:3 pbc="T T T"\n'
                "O 0.0 0.0 0.0\nH 0.757 0.586 0.0\nH -0.757 0.586 0.0\n",
                encoding="utf-8",
            )
            out = root / "tui.inp"
            # Switch to diag, pick GAUSSIAN + 0.08 eV via 340, pick PULAY_MIXING via 330, write via 0.
            script = "4\ndiag\n330\nPULAY_MIXING\n340\nGAUSSIAN\n0.08\n0\n"
            stdin = io.StringIO(script)
            stdout = io.StringIO()
            stdin.isatty = lambda: True  # type: ignore[method-assign]
            stdout.isatty = lambda: True  # type: ignore[method-assign]
            rc = run_editor(str(xyz), -1, str(out), InputSettings(), stdin=stdin, stdout=stdout, plain=True)
            self.assertEqual(rc, 0)
            text = out.read_text(encoding="utf-8")
            self.assertIn("METHOD PULAY_MIXING", text)
            self.assertIn("METHOD GAUSSIAN", text)
            self.assertIn("SIGMA [eV] 0.08", text)

    @unittest.skipUnless(sys.platform == "linux", "Agent workspace targets Linux")
    def test_mcp_preview_passes_new_settings_and_guards_wfn_restart_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir).resolve()
            (ws / "water.xyz").write_text(
                '3\nLattice="10 0 0 0 10 0 0 0 10" Properties=species:S:1:pos:R:3 pbc="T T T"\n'
                "O 0.0 0.0 0.0\nH 0.757 0.586 0.0\nH -0.757 0.586 0.0\n",
                encoding="utf-8",
            )
            with WorkspaceRoot.open(ws) as root:
                ok_res = execute_tool(
                    root,
                    "cp2kkit_preview_input",
                    {
                        "structure_path": "water.xyz",
                        "settings": {
                            "scf": "diag",
                            "mixing_method": "KERKER_MIXING",
                            "mixing_beta": 1.2,
                            "smearing_method": "GAUSSIAN",
                            "smearing_sigma": 0.1,
                            "scf_guess": "RESTART",
                            "wfn_restart_file": "prev/water-RESTART.wfn",
                            "wfn_restart_write": False,
                        },
                    },
                )
                self.assertTrue(ok_res["ok"], ok_res)
                self.assertIn("METHOD KERKER_MIXING", ok_res["data"]["input_text"])
                self.assertIn("WFN_RESTART_FILE_NAME prev/water-RESTART.wfn", ok_res["data"]["input_text"])

                # Reject absolute or escaping host paths in wfn_restart_file.
                for bad_path in ("/etc/passwd", "../secret.wfn"):
                    bad_res = execute_tool(
                        root,
                        "cp2kkit_preview_input",
                        {
                            "structure_path": "water.xyz",
                            "settings": {
                                "scf_guess": "RESTART",
                                "wfn_restart_file": bad_path,
                            },
                        },
                    )
                    self.assertFalse(bad_res["ok"])
                    self.assertEqual(bad_res["error"]["code"], "path_denied")


if __name__ == "__main__":
    unittest.main()
