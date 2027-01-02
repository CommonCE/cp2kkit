"""Tests for 0.6.2 centering (213), dipole (920), work function (612), SCCS (901-903), GC-SCF (921), and MCP 1.3.0."""

from __future__ import annotations

import importlib.util
import io
import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cp2kkit import cli
from cp2kkit.agent import TOOL_CONTRACT_VERSION, execute_tool
from cp2kkit.agent_workspace import WorkspaceRoot
from cp2kkit.cube import BOHR_TO_ANGSTROM, HARTREE_TO_EV
from cp2kkit.errors import KitError, OutputExists
from cp2kkit.input_editor import run_editor
from cp2kkit.input_tui import command_arguments
from cp2kkit.inputgen import InputSettings, generate_input
from cp2kkit.parser import parse_output
from cp2kkit.quality import quality_report
from cp2kkit.structure import Structure
from cp2kkit.workfunction import compute_work_function, export_work_function

HAS_MPL = importlib.util.find_spec("matplotlib") is not None
FIXTURES = Path(__file__).parent / "fixtures"
REAL_FIXTURES = FIXTURES / "cp2k-2026.2-real"
ROOT = Path(__file__).resolve().parents[1]


class TTY(io.StringIO):
    def isatty(self):
        return True


def _slab_structure() -> Structure:
    return Structure(
        symbols=["Li", "Li", "H"],
        positions=[[2.5, 2.5, 1.0], [2.5, 2.5, 3.0], [2.5, 2.5, 4.6]],
        cell=[[5.0, 0.0, 0.0], [0.0, 5.0, 0.0], [0.0, 0.0, 16.0]],
        pbc=[True, True, True],
        source={"path": "slab.extxyz"},
    )


def _h2o_structure() -> Structure:
    return Structure(
        symbols=["O", "H", "H"],
        positions=[[0.0, 0.0, 0.1173], [0.0, 0.7572, -0.4692], [0.0, -0.7572, -0.4692]],
        cell=[[10.0, 0.0, 0.0], [0.0, 10.0, 0.0], [0.0, 0.0, 10.0]],
        pbc=[False, False, False],
        source={"path": "h2o.extxyz"},
    )


def _write_synthetic_vhartree_cube(
    path: Path,
    nz: int = 32,
    *,
    dipole_step_ev: float = 0.0,
    comment1: str = "-Quickstep-",
    header: str = " HARTREE POTENTIAL",
):
    """Write a small synthetic 2x2xnz CP2K v_hartree cube in Hartree."""
    dz_ang = 16.0 / nz
    dz_bohr = dz_ang / BOHR_TO_ANGSTROM
    dxy_bohr = 2.5 / BOHR_TO_ANGSTROM
    # Slab atoms at z=7.0 and z=9.0 angstrom; vacuum around z in [0, 4] and [12, 16]
    lines = [
        comment1,
        header,
        f"    2    0.000000    0.000000    0.000000",
        f"    2  {dxy_bohr:10.6f}    0.000000    0.000000",
        f"    2    0.000000  {dxy_bohr:10.6f}    0.000000",
        f"   {nz:2d}    0.000000    0.000000  {dz_bohr:10.6f}",
        f"    3    3.000000    2.000000    2.000000  {7.0 / BOHR_TO_ANGSTROM:10.6f}",
        f"    3    3.000000    2.000000    2.000000  {9.0 / BOHR_TO_ANGSTROM:10.6f}",
    ]
    v_slab_ha = -0.5
    v_vac_lo_ha = 0.05  # +1.36057 eV
    v_vac_hi_ha = v_vac_lo_ha + dipole_step_ev / HARTREE_TO_EV
    vals = []
    for _ix in range(2):
        for _iy in range(2):
            for iz in range(nz):
                z_ang = iz * dz_ang
                if 5.5 <= z_ang <= 10.5:
                    v = v_slab_ha
                elif dipole_step_ev != 0.0 and z_ang < 8.0:
                    v = v_vac_hi_ha
                else:
                    v = v_vac_lo_ha
                vals.append(v)
    for start in range(0, len(vals), 6):
        lines.append("".join(f"{v:13.5E}" for v in vals[start : start + 6]))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class SurfaceAndElectrochemInputTests(unittest.TestCase):
    def test_centering_modes_213(self):
        slab = _slab_structure()
        # cp2k mode emits &TOPOLOGY/&CENTER_COORDINATES T with explicit [angstrom] CENTER_POINT
        text, manifest = generate_input(
            slab,
            InputSettings(center_coordinates="cp2k", center_point=(2.5, 2.5, 8.0)),
        )
        self.assertIn("    &TOPOLOGY\n      &CENTER_COORDINATES T\n        CENTER_POINT [angstrom] 2.50000000 2.50000000 8.00000000\n      &END CENTER_COORDINATES\n    &END TOPOLOGY\n", text)
        self.assertEqual(manifest["surface_controls"]["centering"]["mode"], "cp2k")

        # slab-z centers coordinates in cp2kkit without emitting &CENTER_COORDINATES
        text2, manifest2 = generate_input(slab, InputSettings(center_coordinates="slab-z"))
        self.assertNotIn("CENTER_COORDINATES", text2)
        self.assertTrue(manifest2["coordinates_translated"])
        zs = [pos[2] for pos in manifest2["generated_structure"]["positions"]]
        self.assertAlmostEqual(0.5 * (min(zs) + max(zs)), 8.0, places=5)

        # center_point requires center_coordinates='cp2k'
        with self.assertRaisesRegex(KitError, "center_coordinates='cp2k'"):
            generate_input(slab, InputSettings(center_point=(1.0, 1.0, 1.0)))

        # slab-z requires periodic != NONE
        with self.assertRaisesRegex(KitError, "PERIODIC != NONE"):
            generate_input(_h2o_structure(), InputSettings(center_coordinates="slab-z"))

    def test_surface_dipole_920_and_work_function_prep_612(self):
        slab = _slab_structure()
        settings = InputSettings(
            scf="diag",
            kpoints=(2, 2, 1),
            smearing=300.0,
            added_mos=6,
            surface_dipole_correction=True,
            surf_dip_dir="Z",
            surf_dip_pos=1.5,
            surf_dip_switch=True,
            work_function=True,
            work_function_axis="z",
            cube_stride=(2, 2, 1),
        )
        text, manifest = generate_input(slab, settings)
        self.assertIn("    SURFACE_DIPOLE_CORRECTION T\n    SURF_DIP_DIR Z\n    SURF_DIP_POS 1.5\n    SURF_DIP_SWITCH T\n", text)
        self.assertIn("      &V_HARTREE_CUBE ON\n        STRIDE 2 2 1\n", text)
        self.assertTrue(manifest["surface_controls"]["work_function_prep"]["enabled"])
        self.assertTrue(manifest["extra_cube_output"]["potential"]["enabled"])

        # Replay parity
        argv = command_arguments("slab.extxyz", -1, "slab.inp", settings)[3:]
        parsed_cli = cli.build_parser().parse_args(argv)
        self.assertTrue(parsed_cli.surface_dipole_correction)
        self.assertTrue(parsed_cli.work_function)
        self.assertEqual(parsed_cli.surf_dip_pos, 1.5)

        # Skew cell rejected for dipole / work function
        skew = Structure(
            symbols=["Li", "H"],
            positions=[[0.0, 0.0, 2.0], [0.0, 0.0, 4.0]],
            cell=[[5.0, 0.0, 0.0], [0.0, 5.0, 0.0], [1.0, 0.0, 14.0]],
            pbc=[True, True, True],
            source={"path": "skew.extxyz"},
        )
        with self.assertRaisesRegex(KitError, "orthogonal"):
            generate_input(skew, InputSettings(surface_dipole_correction=True))
        with self.assertRaisesRegex(KitError, "orthogonal"):
            generate_input(skew, InputSettings(work_function=True))

        # Axis conflict rejected
        with self.assertRaisesRegex(KitError, "conflicts"):
            generate_input(slab, InputSettings(surface_dipole_correction=True, surf_dip_dir="X", work_function=True, work_function_axis="z"))

        # Out-of-cell surf_dip_pos rejected
        with self.assertRaisesRegex(KitError, "strictly less"):
            generate_input(slab, InputSettings(surface_dipole_correction=True, surf_dip_pos=20.0))

    def test_sccs_901_903_and_gce_921(self):
        h2o = _h2o_structure()
        # ANDREUSSI on isolated MT molecule
        text_sol, man_sol = generate_input(
            h2o,
            InputSettings(
                periodic="NONE",
                poisson_solver="MT",
                sccs=True,
                sccs_method="ANDREUSSI",
                sccs_dielectric=78.36,
                sccs_rho_min=0.0001,
                sccs_rho_max=0.0035,
                sccs_gamma=72.0,
                sccs_alpha=0.5,
                sccs_beta=-0.1,
                sccs_derivative_method="CD5",
                sccs_eps_sccs=1e-7,
                sccs_eps_scf=1e-2,
                sccs_max_iter=80,
                sccs_mixing=0.6,
            ),
        )
        self.assertIn("    &SCCS ON\n      METHOD ANDREUSSI\n      RELATIVE_PERMITTIVITY 78.36\n", text_sol)
        self.assertIn("      GAMMA 72\n      ALPHA 0.5\n      BETA -0.1\n      DERIVATIVE_METHOD CD5\n", text_sol)
        self.assertIn("      &ANDREUSSI\n        RHO_MIN 0.0001\n        RHO_MAX 0.0035\n      &END ANDREUSSI\n", text_sol)
        self.assertTrue(man_sol["electrochemistry_controls"]["sccs"]["enabled"])

        # SAA_ANDREUSSI + GC-SCF on 3D periodic slab
        slab = _slab_structure()
        gce_settings = InputSettings(
            scf="diag",
            smearing=300.0,
            added_mos=8,
            mixing_method="NEW_PULAY_MIXING",
            sccs=True,
            sccs_method="SAA_ANDREUSSI",
            sccs_r_solv=2.6,
            sccs_f0=0.65,
            gce=True,
            gce_target_workfunction_ev=4.44,
            gce_mixing_coef=0.25,
            pcc_parallel_plane="XY",
            pcc_dist_edge_angstrom=1.2,
            pcc_gau_c_angstrom=0.15,
        )
        text_gce, man_gce = generate_input(slab, gce_settings)
        self.assertIn("      &GCE ON\n        TARGET_WORKFUNCTION [eV] 4.44\n        MIXING_COEF 0.25\n      &END GCE\n", text_gce)
        self.assertIn("    &PLANAR_COUNTER_CHARGE ON\n      PARALLEL_PLANE XY\n      DIST_EDGE 1.2\n      GAU_C 0.15\n    &END PLANAR_COUNTER_CHARGE\n", text_gce)
        self.assertIn("      &SAA_ANDREUSSI\n        R_SOLV 2.6\n        F0 0.65\n      &END SAA_ANDREUSSI\n", text_gce)
        self.assertTrue(man_gce["electrochemistry_controls"]["gce"]["enabled"])

        # Config round-trip
        reloaded = InputSettings.from_config(man_gce)
        text_gce2, _ = generate_input(slab, reloaded)
        self.assertEqual(text_gce, text_gce2)

    def test_sccs_and_gce_strict_prerequisite_rejections(self):
        slab = _slab_structure()
        h2o = _h2o_structure()

        # SAA_ANDREUSSI requires PERIODIC XYZ
        with self.assertRaisesRegex(KitError, "PERIODIC XYZ"):
            generate_input(h2o, InputSettings(periodic="NONE", poisson_solver="MT", sccs=True, sccs_method="SAA_ANDREUSSI"))
        # rho_max <= rho_min rejected
        with self.assertRaisesRegex(KitError, "sccs_rho_max"):
            generate_input(slab, InputSettings(sccs=True, sccs_rho_min=0.005, sccs_rho_max=0.001))
        # r_solv on ANDREUSSI rejected
        with self.assertRaisesRegex(KitError, "SAA_ANDREUSSI"):
            generate_input(slab, InputSettings(sccs=True, sccs_method="ANDREUSSI", sccs_r_solv=2.6))

        # GCE requires explicit target workfunction
        with self.assertRaisesRegex(KitError, "gce-target-workfunction-ev"):
            generate_input(slab, InputSettings(scf="diag", smearing=300.0, gce=True))
        # GCE rejects OT (never silently switches solver)
        with self.assertRaisesRegex(KitError, "diagonalization"):
            generate_input(slab, InputSettings(scf="ot", gce=True, gce_target_workfunction_ev=4.4))
        # GCE rejects missing smearing
        with self.assertRaisesRegex(KitError, "FERMI_DIRAC"):
            generate_input(slab, InputSettings(scf="diag", added_mos=8, gce=True, gce_target_workfunction_ev=4.4))
        # GCE rejects GAUSSIAN smearing (CP2K qs_environment.F requires FERMI_DIRAC!)
        with self.assertRaisesRegex(KitError, "FERMI_DIRAC"):
            generate_input(
                slab,
                InputSettings(
                    scf="diag", smearing_method="GAUSSIAN", smearing_sigma=0.1, added_mos=8,
                    gce=True, gce_target_workfunction_ev=4.4,
                ),
            )
        # GCE rejects SURFACE_DIPOLE_CORRECTION
        with self.assertRaisesRegex(KitError, "SURFACE_DIPOLE_CORRECTION"):
            generate_input(
                slab,
                InputSettings(
                    scf="diag", smearing=300.0, added_mos=8,
                    surface_dipole_correction=True, gce=True, gce_target_workfunction_ev=4.4,
                ),
            )
        # GCE rejects dist_edge >= L/2
        with self.assertRaisesRegex(KitError, "half the normal cell length"):
            generate_input(
                slab,
                InputSettings(
                    scf="diag", smearing=300.0, added_mos=8,
                    gce=True, gce_target_workfunction_ev=4.4, pcc_dist_edge_angstrom=8.5,
                ),
            )

    def test_tui_category_900_direct_access(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "slab.extxyz"
            src.write_text(
                '2\nLattice="5 0 0 0 5 0 0 0 16" Properties=species:S:1:pos:R:3 pbc="T T T"\n'
                "Li 2.5 2.5 6.8\nLi 2.5 2.5 9.2\n",
                encoding="utf-8",
            )
            out = Path(tmp) / "slab.inp"
            script = "\n".join([
                "900",
                "901", "y", "SAA_ANDREUSSI", "78.36",
                "920", "y", "Z", "auto", "n",
                "0",  # back to generator main
                "0",  # generate directly
            ]) + "\n"
            stdout = TTY()
            rc = run_editor(str(src), -1, str(out), InputSettings(), stdin=TTY(script), stdout=stdout, plain=True)
            self.assertEqual(rc, 0)
            text = out.read_text(encoding="utf-8")
            self.assertIn("&SCCS ON", text)
            self.assertIn("METHOD SAA_ANDREUSSI", text)
            self.assertIn("SURFACE_DIPOLE_CORRECTION T", text)


class WorkFunctionAnalysisTests(unittest.TestCase):
    def test_symmetric_and_dipole_synthetic_work_function_and_exports(self):
        with tempfile.TemporaryDirectory() as tmp:
            sym_cube = Path(tmp) / "sym-v_hartree-1_0.cube"
            _write_synthetic_vhartree_cube(sym_cube, nz=32, dipole_step_ev=0.0)
            # V_vac = 0.05 Ha = 1.36057 eV; E_F = -0.10 Ha = -2.72114 eV => Phi = 0.15 Ha = 4.08171 eV
            wf_sym = compute_work_function(sym_cube, axis="z", fermi_energy=-0.10, fermi_unit="hartree")
            self.assertEqual(wf_sym["mode"], "single_plateau")
            self.assertAlmostEqual(wf_sym["work_function_ev"], 0.15 * HARTREE_TO_EV, places=4)
            self.assertTrue(wf_sym["validation"]["vacuum_plateau_flat"])

            csv_out = Path(tmp) / "wf.csv"
            written = export_work_function(csv_out, wf_sym, plot_png=False)
            self.assertEqual(len(written), 2)
            with self.assertRaises(OutputExists):
                export_work_function(csv_out, wf_sym, plot_png=False)
            if HAS_MPL:
                png_out = Path(tmp) / "wf_plot.png"
                w_png = export_work_function(png_out, wf_sym, plot_png=True)
                self.assertEqual(len(w_png), 3)
                self.assertTrue(png_out.read_bytes().startswith(b"\x89PNG"))

            # Asymmetric dipole-corrected cube with +1.5 eV step across periodic boundary z=15.5 -> 0.0
            dip_cube = Path(tmp) / "dip-v_hartree-1_0.cube"
            _write_synthetic_vhartree_cube(dip_cube, nz=32, dipole_step_ev=1.5)
            wf_dip = compute_work_function(dip_cube, axis="z", fermi_energy=-0.10, fermi_unit="hartree")
            self.assertEqual(wf_dip["mode"], "dipole_corrected_dual_plateau")
            # In synthetic cube, z<8 (-z/lower face) is +1.5 eV above z>=8 (+z/upper face), so V_upper - V_lower = -1.5 eV
            self.assertAlmostEqual(wf_dip["dipole_step_ev"], -1.5, places=3)
            # Circular wraparound step position must lie near z=15.75 A, NOT 7.75 A inside the slab
            self.assertGreater(wf_dip["dipole_step_position_angstrom"], 15.0)

            # Reject physical-esp tagged cube
            esp_cube = Path(tmp) / "esp.cube"
            _write_synthetic_vhartree_cube(
                esp_cube,
                nz=16,
                comment1="cp2kkit cube-esp 0.6.2",
                header="cp2kkit scalar_type=physical-esp scalar_unit=hartree/e length_unit=bohr sign_conversion_applied=true; OUTER LOOP: X, MIDDLE LOOP: Y, INNER LOOP: Z",
            )
            with self.assertRaisesRegex(KitError, "physical-esp"):
                compute_work_function(esp_cube, axis="z", fermi_energy=-0.10, fermi_unit="hartree")

    def test_real_cp2k_2026_2_slab_work_function_cli_and_mcp(self):
        cube_path = REAL_FIXTURES / "slab_wf_dip-v_hartree.cube"
        out_path = REAL_FIXTURES / "slab_wf_dip.out"
        if not cube_path.exists() or not out_path.exists():
            self.skipTest("Real CP2K 2026.2 slab work-function fixtures not installed yet")

        wf = compute_work_function(cube_path, axis="z", output_file=out_path)
        self.assertEqual(wf["mode"], "dipole_corrected_dual_plateau")
        self.assertAlmostEqual(wf["fermi_energy_hartree"], -0.13807221907586, places=6)
        # Physical slab faces of Li2H2 (Li at -z=6.2 A, H at +z=9.8 A):
        # -z (lower, Li) face has lower work function (~3.91 eV); +z (upper, H) face has higher (~4.83 eV)
        self.assertAlmostEqual(wf["work_function_lower_ev"], 3.913, delta=0.05)
        self.assertAlmostEqual(wf["work_function_upper_ev"], 4.827, delta=0.05)
        self.assertAlmostEqual(wf["dipole_step_ev"], 0.914, delta=0.05)
        self.assertTrue(wf["validation"]["vacuum_plateau_flat"])
        self.assertGreater(wf["dipole_step_position_angstrom"], 15.0)

        # CLI smoke
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONDONTWRITEBYTECODE="1")
        proc = subprocess.run(
            [sys.executable, "-m", "cp2kkit", "work-function", str(cube_path), "--output-file", str(out_path)],
            capture_output=True, text=True, env=env, timeout=15,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["mode"], "dipole_corrected_dual_plateau")

        # MCP 1.3.0 work-function + preview_input with 0.6.2 settings
        if sys.platform == "linux":
            with tempfile.TemporaryDirectory() as tmp:
                ws = Path(tmp).resolve()
                (ws / cube_path.name).write_bytes(cube_path.read_bytes())
                (ws / out_path.name).write_bytes(out_path.read_bytes())
                (ws / "slab.extxyz").write_text(
                    '2\nLattice="5 0 0 0 5 0 0 0 16" Properties=species:S:1:pos:R:3 pbc="T T T"\n'
                    "Li 2.5 2.5 6.8\nLi 2.5 2.5 9.2\n",
                    encoding="utf-8",
                )
                with WorkspaceRoot.open(ws) as root:
                    res_wf = execute_tool(
                        root,
                        "cp2kkit_compute_work_function",
                        {"cube_path": cube_path.name, "output_path": out_path.name, "axis": "z"},
                    )
                    self.assertTrue(res_wf["ok"], res_wf)
                    self.assertEqual(res_wf["tool_contract_version"], TOOL_CONTRACT_VERSION)
                    self.assertEqual(res_wf["data"]["mode"], "dipole_corrected_dual_plateau")
                    self.assertAlmostEqual(abs(res_wf["data"]["dipole_step_ev"]), 0.912, delta=0.05)

                    res_prev = execute_tool(
                        root,
                        "cp2kkit_preview_input",
                        {
                            "structure_path": "slab.extxyz",
                            "settings": {
                                "scf": "diag",
                                "smearing": 300.0,
                                "added_mos": 6,
                                "sccs": True,
                                "sccs_method": "SAA_ANDREUSSI",
                                "gce": True,
                                "gce_target_workfunction_ev": 4.44,
                                "dos": True,
                                "dos_curve": True,
                                "pdos": True,
                                "band_structure": True,
                                "band_kpoint_sets": "GAMMA:0,0,0;X:0.5,0,0",
                            },
                        },
                    )
                    self.assertTrue(res_prev["ok"], res_prev)
                    inp_txt = res_prev["data"]["input_text"]
                    self.assertIn("&GCE ON", inp_txt)
                    self.assertIn("&SCCS ON", inp_txt)
                    self.assertIn("&DOS ON", inp_txt)
                    self.assertIn("&BAND_STRUCTURE", inp_txt)

    def test_real_cp2k_2026_2_sccs_dipole_and_gce_outputs_parse_and_pass_quality(self):
        for name, expected_steps in (
            ("h2o_sccs.out", 10),
            ("slab_wf_dip.out", 43),
            ("slab_gce.out", 33),
        ):
            path = REAL_FIXTURES / name
            self.assertTrue(path.is_file(), f"missing real fixture {name}")
            parsed = parse_output(path)
            report = quality_report(parsed)
            self.assertEqual(report["status"], "passed", f"{name}: {report}")
            self.assertEqual(len(parsed.segments), 1, name)
            self.assertTrue(parsed.segments[0].completed, name)
            self.assertTrue(parsed.segments[0].scf_converged, name)
            self.assertEqual(parsed.segments[0].scf_iterations[-1].value, expected_steps, name)

    def test_wrapped_slab_centering_and_menu_902_retained_reset(self):
        # Periodic slab split across z=0/L boundary (atoms at 0.5, 14.5, 15.5 A in 16 A cell)
        wrapped = Structure(
            symbols=["Al", "Al", "Al"],
            positions=[[2.5, 2.5, 0.5], [2.5, 2.5, 14.5], [2.5, 2.5, 15.5]],
            cell=[[5.0, 0.0, 0.0], [0.0, 5.0, 0.0], [0.0, 0.0, 16.0]],
            pbc=[True, True, True],
            source={"path": "wrapped.extxyz"},
        )
        text, manifest = generate_input(wrapped, InputSettings(center_coordinates="slab-z"))
        # Unwrapped atoms should sit at z=7.0, 8.0, 9.0 A (centered at 8.0 A)
        self.assertIn(" 7.00000000\n", text)
        self.assertIn(" 8.00000000\n", text)
        self.assertIn(" 9.00000000\n", text)
        self.assertEqual(manifest["surface_controls"]["centering"]["mode"], "slab-z")

        # Menu 902 allows clearing retained sccs_r_solv/sccs_f0 after switching SAA_ANDREUSSI -> ANDREUSSI
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "slab.extxyz"
            src.write_text(
                '2\nLattice="5 0 0 0 5 0 0 0 16" Properties=species:S:1:pos:R:3 pbc="T T T"\n'
                "Li 2.5 2.5 6.8\nLi 2.5 2.5 9.2\n",
                encoding="utf-8",
            )
            out = Path(tmp) / "slab.inp"
            seeded = InputSettings(sccs=True, sccs_method="ANDREUSSI", sccs_r_solv=1.4, sccs_f0=0.05)
            script = "\n".join([
                "902",
                "",      # sccs_dielectric
                "",      # sccs_rho_min
                "",      # sccs_rho_max
                "auto",  # clear retained sccs_r_solv
                "auto",  # clear retained sccs_f0
                "",      # derivative_method
                "",      # eps_sccs
                "",      # eps_scf
                "",      # max_iter
                "",      # mixing
                "0",     # generate directly
            ]) + "\n"
            rc = run_editor(str(src), -1, str(out), seeded, stdin=TTY(script), stdout=TTY(), plain=True)
            self.assertEqual(rc, 0)
            self.assertIn("METHOD ANDREUSSI", out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
