"""SDK-free tests for AGENT-2 read-only tools, preview, guarded publication, and rollback."""

from __future__ import annotations

import errno
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from cp2kkit import __version__
from cp2kkit.agent import (
    MAX_INLINE_INPUT_TEXT_BYTES,
    MAX_VIBRATION_MODES,
    TOOL_CONTRACT_VERSION,
    TOOL_SPECS,
    execute_tool,
    visible_tool_specs,
)
from cp2kkit.agent_workspace import (
    MAX_CUBE_BYTES,
    MAX_CUBE_VALUES,
    AgentToolError,
    WorkspaceRoot,
)
from cp2kkit.cube import check_cube
from cp2kkit.inputgen import InputSettings, generate_input
from cp2kkit.mcp_server import build_parser, main as mcp_main
from cp2kkit.structure import read_structure
from cp2kkit.vibration_results import parse_vibration
from tests.synthetic_cp2k_data import basis_entry, potential_entry

ROOT = Path(__file__).resolve().parents[1]


def _real_tempdir(testcase: unittest.TestCase) -> Path:
    temp = tempfile.TemporaryDirectory()
    testcase.addCleanup(temp.cleanup)
    return Path(temp.name).resolve()


def _tree_snapshot(root: Path) -> dict[str, bytes]:
    snap = {}
    for path in sorted(root.rglob("*")):
        if path.is_file() and not path.is_symlink():
            snap[path.relative_to(root).as_posix()] = path.read_bytes()
    return snap


def _make_cp2k_data_dir(base: Path) -> Path:
    data = base / "cp2k_data_secret_host"
    data.mkdir(parents=True, exist_ok=True)
    (data / "BASIS_MOLOPT").write_text(
        basis_entry("O", "DZVP-MOLOPT-SR-GTH-q6")
        + basis_entry("H", "DZVP-MOLOPT-SR-GTH-q1"),
        encoding="utf-8",
    )
    (data / "GTH_POTENTIALS").write_text(
        potential_entry("O", 6, "GTH-PBE-q6")
        + potential_entry("H", 1, "GTH-PBE-q1"),
        encoding="utf-8",
    )
    (data / "BASIS_ADMM_UZH").write_text(
        basis_entry("O", "admm-dzp-q6") + basis_entry("H", "admm-dzp-q1"),
        encoding="utf-8",
    )
    (data / "t_c_g.dat").write_text("synthetic t_c_g\n", encoding="utf-8")
    (data / "dftd3.dat").write_text("synthetic dftd3\n", encoding="utf-8")
    (data / "rVV10_kernel_table.dat").write_text("synthetic rvv10\n", encoding="utf-8")
    return data


def _sample_vibration_output(
    *,
    version: str = "CP2K version 2026.2",
    periodic: str = "NONE",
    include_second_block: bool = False,
    complete: bool = True,
) -> str:
    header = [
        " PROGRAM STARTED AT 2026-01-01 00:00:00",
        f" CP2K| version string: {version}",
        " GLOBAL| Run type VIBRATIONAL_ANALYSIS",
        f" CELL| Periodicity {periodic}",
    ]
    if periodic == "NONE":
        header.append(" ROT| Number of rotovibrational vectors 6")
    header.append(" SCF run converged in 5 steps")
    block = [
        " VIB| Internal Low frequencies ---",
        " VIB|   -50.0  1595.0  3657.0",
        " VIB| NORMAL MODES - CARTESIAN DISPLACEMENTS",
        " VIB|                         1                     2                     3",
        " VIB|Frequency (cm^-1)      -50.000000           1595.000000           3657.000000",
        " VIB|Red.Masses (a.u.)        1.08                  1.08                  1.04",
        " VIB|Frc consts (a.u.)        0.01                  0.10                  0.50",
        " ATOM  EL             X     Y     Z        X     Y     Z        X     Y     Z",
        "    1  O           0.10  0.00  0.00     0.00  0.10  0.00     0.00  0.00  0.10",
        "    2  H          -0.20  0.00  0.00     0.00 -0.20  0.00     0.00  0.00 -0.20",
        "    3  H          -0.20  0.00  0.00     0.00 -0.20  0.00     0.00  0.00 -0.20",
        "",
    ]
    if not complete:
        block = block[:-3]
    lines = header + block
    if include_second_block:
        lines += block
    if complete:
        lines += [
            " VIB| NORMAL MODES - THERMOCHEMICAL DATA",
            " VIB| Electronic energy (U) [kJ/mol]: -45000.123456",
            " PROGRAM ENDED AT 2026-01-01 00:01:00",
        ]
    return "\n".join(lines) + "\n"


def _sample_cp2k_cube(*, title: str = "ELECTRON DENSITY", shape: tuple[int, int, int] = (2, 2, 2)) -> str:
    nx, ny, nz = shape
    header = [
        "-Quickstep-",
        f"  {title}",
        "    1    0.000000    0.000000    0.000000",
        f"   {nx:2d}    0.500000    0.000000    0.000000",
        f"   {ny:2d}    0.000000    0.500000    0.000000",
        f"   {nz:2d}    0.000000    0.000000    0.500000",
        "    8    6.000000    0.000000    0.000000    0.000000",
    ]
    rows = []
    for i in range(nx):
        for j in range(ny):
            vals = [f" {0.1 * (i + j + k + 1):12.5E}" for k in range(nz)]
            rows.append("".join(vals))
    return "\n".join(header + rows) + "\n"


@unittest.skipUnless(sys.platform == "linux", "AGENT-2 targets Linux")
class Agent2ReadOnlyToolsTests(unittest.TestCase):
    def test_contract_version_and_visible_specs_gating(self):
        self.assertEqual(TOOL_CONTRACT_VERSION, "1.3.0")
        ro_names = [s.name for s in visible_tool_specs(allow_publish=False)]
        all_names = [s.name for s in visible_tool_specs(allow_publish=True)]
        self.assertEqual(len(ro_names), 12)
        self.assertEqual(len(all_names), 13)
        self.assertIn("cp2kkit_parse_populations", ro_names)
        self.assertIn("cp2kkit_compute_thermochemistry", ro_names)
        self.assertIn("cp2kkit_analyze_dos", ro_names)
        self.assertIn("cp2kkit_analyze_band_structure", ro_names)
        self.assertIn("cp2kkit_compute_work_function", ro_names)
        self.assertNotIn("cp2kkit_publish_input", ro_names)
        self.assertIn("cp2kkit_publish_input", all_names)
        pub_spec = next(s for s in TOOL_SPECS if s.name == "cp2kkit_publish_input")
        self.assertFalse(pub_spec.read_only)
        self.assertFalse(pub_spec.destructive)
        self.assertFalse(pub_spec.idempotent)

    def test_inspect_structure_formats_frames_and_errors(self):
        ws = _real_tempdir(self)
        (ws / "traj.xyz").write_text(
            "3\nframe zero SECRET_COMMENT\nO 0 0 0\nH 0.757 0.586 0\nH -0.757 0.586 0\n"
            "3\nframe one\nO 0 0 1\nH 0.757 0.586 1\nH -0.757 0.586 1\n",
            encoding="utf-8",
        )
        (ws / "cell.extxyz").write_text(
            '2\nProperties=species:S:1:pos:R:3 Lattice="10 0 0 0 10 0 0 0 10" pbc="T T T"\n'
            "O 0 0 0\nH 0 0 1\n",
            encoding="utf-8",
        )
        (ws / "POSCAR").write_text(
            "water\n1.0\n10 0 0\n0 10 0\n0 0 10\nO H\n1 2\nSelective dynamics\nCartesian\n"
            "0 0 0 F F F\n0.757 0.586 0 T T T\n-0.757 0.586 0 T T T\n",
            encoding="utf-8",
        )
        (ws / "bad.xyz").write_text("not_an_int\ncomment\n", encoding="utf-8")
        (ws / "note.txt").write_text("hello\n", encoding="utf-8")

        before = _tree_snapshot(ws)
        with WorkspaceRoot.open(ws) as root:
            res = execute_tool(root, "cp2kkit_inspect_structure", {"path": "traj.xyz", "frame": 0})
            self.assertTrue(res["ok"])
            data = res["data"]
            self.assertEqual(data["format"], "xyz")
            self.assertEqual(data["frame"], 0)
            self.assertEqual(data["frame_count"], 2)
            self.assertEqual(data["atom_count"], 3)
            self.assertEqual(data["element_counts"], {"H": 2, "O": 1})
            self.assertIsNone(data["cell"])
            self.assertIsNone(data["pbc"])
            self.assertIsNone(data["cell_volume_angstrom3"])
            self.assertNotIn("SECRET_COMMENT", json.dumps(res))

            ext = execute_tool(root, "cp2kkit_inspect_structure", {"path": "cell.extxyz"})
            self.assertTrue(ext["ok"])
            self.assertEqual(ext["data"]["pbc"], [True, True, True])
            self.assertAlmostEqual(ext["data"]["cell_volume_angstrom3"], 1000.0)

            pos = execute_tool(root, "cp2kkit_inspect_structure", {"path": "POSCAR"})
            self.assertTrue(pos["ok"])
            self.assertEqual(pos["data"]["format"], "poscar")
            self.assertTrue(pos["data"]["has_selective_dynamics"])
            self.assertIsNone(pos["data"]["frame"])

            # Errors
            self.assertEqual(
                execute_tool(root, "cp2kkit_inspect_structure", {"path": "POSCAR", "frame": 0})["error"]["code"],
                "invalid_argument",
            )
            self.assertEqual(
                execute_tool(root, "cp2kkit_inspect_structure", {"path": "traj.xyz", "frame": 9})["error"]["code"],
                "invalid_argument",
            )
            self.assertEqual(
                execute_tool(root, "cp2kkit_inspect_structure", {"path": "note.txt"})["error"]["code"],
                "invalid_argument",
            )
            self.assertEqual(
                execute_tool(root, "cp2kkit_inspect_structure", {"path": "bad.xyz"})["error"]["code"],
                "parse_error",
            )
            self.assertEqual(
                execute_tool(root, "cp2kkit_inspect_structure", {"path": "../traj.xyz"})["error"]["code"],
                "path_denied",
            )
        self.assertEqual(_tree_snapshot(ws), before)

    def test_parse_vibration_parity_ambiguity_and_caps(self):
        ws = _real_tempdir(self)
        (ws / "vib.out").write_text(_sample_vibration_output(), encoding="utf-8")
        (ws / "vib_pbc.out").write_text(_sample_vibration_output(periodic="XYZ"), encoding="utf-8")
        (ws / "vib_multi.out").write_text(_sample_vibration_output(include_second_block=True), encoding="utf-8")
        (ws / "vib_inc.out").write_text(_sample_vibration_output(complete=False), encoding="utf-8")

        core = parse_vibration(ws / "vib.out", zero_threshold_cm_1=60.0)
        with WorkspaceRoot.open(ws) as root:
            res = execute_tool(root, "cp2kkit_parse_vibration", {"path": "vib.out", "zero_threshold_cm_1": 60.0})
            self.assertTrue(res["ok"])
            d = res["data"]
            self.assertEqual(d["software_version"], "CP2K version 2026.2")
            self.assertEqual(d["run_type"], "VIBRATIONAL_ANALYSIS")
            self.assertTrue(d["complete"])
            self.assertTrue(d["strict_passed"])
            self.assertEqual(d["periodicity"], "NONE")
            self.assertEqual(d["counts"], core.counts)
            self.assertEqual(d["displacement_atom_count"], 3)
            self.assertEqual(len(d["modes"]), 3)
            self.assertEqual(d["modes"][0]["classification"], "near_zero")
            self.assertIsNotNone(d["reference_electronic_energy"])
            self.assertNotIn("text", d["reference_electronic_energy"]["source"])

            pbc = execute_tool(root, "cp2kkit_parse_vibration", {"path": "vib_pbc.out"})
            self.assertTrue(pbc["ok"])
            self.assertEqual(pbc["data"]["periodicity"], "XYZ")
            self.assertIsNone(pbc["data"]["rotovibrational_vectors"])

            inc = execute_tool(root, "cp2kkit_parse_vibration", {"path": "vib_inc.out"})
            self.assertTrue(inc["ok"])
            self.assertEqual(inc["data"]["status"], "incomplete")
            self.assertFalse(inc["data"]["strict_passed"])

            amb = execute_tool(root, "cp2kkit_parse_vibration", {"path": "vib_multi.out"})
            self.assertFalse(amb["ok"])
            self.assertEqual(amb["error"]["code"], "ambiguous_vibration")
            self.assertEqual(len(amb["error"]["details"]["candidates"]), 2)

            sel = execute_tool(root, "cp2kkit_parse_vibration", {"path": "vib_multi.out", "segment": 1, "block": 2})
            self.assertTrue(sel["ok"])
            self.assertEqual(sel["data"]["block"], 2)

            miss = execute_tool(root, "cp2kkit_parse_vibration", {"path": "vib.out", "segment": 9})
            self.assertFalse(miss["ok"])
            self.assertEqual(miss["error"]["code"], "validation_error")

            with patch("cp2kkit.agent.MAX_VIBRATION_MODES", 2):
                capped = execute_tool(root, "cp2kkit_parse_vibration", {"path": "vib.out"})
                self.assertFalse(capped["ok"])
                self.assertEqual(capped["error"]["code"], "limit_exceeded")
                self.assertEqual(capped["error"]["details"]["limit"], "max_vibration_modes")

    def test_check_cube_parity_redaction_limits_and_mutation(self):
        ws = _real_tempdir(self)
        (ws / "dens.cube").write_text(_sample_cp2k_cube(title="ELECTRON DENSITY"), encoding="utf-8")
        (ws / "vhartree.cube").write_text(_sample_cp2k_cube(title="HARTREE POTENTIAL"), encoding="utf-8")
        (ws / "mo.cube").write_text(
            _sample_cp2k_cube(title="WAVEFUNCTION 4 spin 1 i.e. HOMO - 0"),
            encoding="utf-8",
        )
        (ws / "huge_grid.cube").write_text(
            "-Quickstep-\n  ELECTRON DENSITY\n"
            "  1 0 0 0\n  200 0.1 0 0\n  200 0 0.1 0\n  200 0 0 0.1\n  8 6 0 0 0\n",
            encoding="utf-8",
        )
        (ws / "bad.cube").write_text("-Quickstep-\n  ELECTRON DENSITY\n  1 0 0 0\n", encoding="utf-8")

        core = check_cube(ws / "dens.cube")
        with WorkspaceRoot.open(ws) as root:
            res = execute_tool(root, "cp2kkit_check_cube", {"path": "dens.cube"})
            self.assertTrue(res["ok"])
            d = res["data"]
            self.assertEqual(d["source"]["path"], "dens.cube")
            self.assertEqual(d["source"]["sha256"], core["source"]["sha256"])
            self.assertEqual(d["scalar_type"], "electron-density")
            self.assertEqual(d["scalar_unit"], "e/bohr^3")
            self.assertAlmostEqual(d["statistics"]["integral"]["value"], core["statistics"]["integral"]["value"])
            self.assertNotIn("comments", d)
            self.assertNotIn("atoms", d)

            vh = execute_tool(root, "cp2kkit_check_cube", {"path": "vhartree.cube"})
            self.assertTrue(vh["ok"])
            self.assertEqual(vh["data"]["potential_convention"]["physical_esp_sign_factor"], -1)

            mo = execute_tool(root, "cp2kkit_check_cube", {"path": "mo.cube"})
            self.assertTrue(mo["ok"])
            self.assertEqual(mo["data"]["orbital_header"]["mo_index"], 4)

            # Voxel budget enforced before iterating voxels
            big = execute_tool(root, "cp2kkit_check_cube", {"path": "huge_grid.cube"})
            self.assertFalse(big["ok"])
            self.assertEqual(big["error"]["code"], "limit_exceeded")
            self.assertEqual(big["error"]["details"]["limit"], "max_cube_values")
            self.assertEqual(big["error"]["details"]["budget"], MAX_CUBE_VALUES)

            # Byte budget enforced while streaming
            with patch("cp2kkit.agent.MAX_CUBE_BYTES", 64):
                over = execute_tool(root, "cp2kkit_check_cube", {"path": "dens.cube"})
                self.assertFalse(over["ok"])
                self.assertEqual(over["error"]["code"], "limit_exceeded")
                self.assertEqual(over["error"]["details"]["limit"], "max_cube_bytes")

            # Conflicting user assertion -> validation_error
            conflict = execute_tool(root, "cp2kkit_check_cube", {"path": "dens.cube", "scalar_type": "spin-density"})
            self.assertFalse(conflict["ok"])
            self.assertEqual(conflict["error"]["code"], "validation_error")

            # Truncated -> parse_error
            bad = execute_tool(root, "cp2kkit_check_cube", {"path": "bad.cube"})
            self.assertFalse(bad["ok"])
            self.assertEqual(bad["error"]["code"], "parse_error")

            # Wrong suffix -> invalid_argument
            (ws / "notcube.txt").write_text("x\n", encoding="utf-8")
            self.assertEqual(
                execute_tool(root, "cp2kkit_check_cube", {"path": "notcube.txt"})["error"]["code"],
                "invalid_argument",
            )

            # Concurrent mutation during stream -> source_changed
            def mutate_cube(dir_fd, _fd, name):
                (ws / name).write_text(_sample_cp2k_cube(title="SPIN DENSITY"), encoding="utf-8")

            with self.assertRaises(AgentToolError) as cm:
                with root.open_regular_stream(
                    "dens.cube",
                    allowed_suffixes=frozenset({".cube"}),
                    max_bytes=MAX_CUBE_BYTES,
                    _after_open_hook=mutate_cube,
                ) as (_rel, stream):
                    stream.read()
            self.assertEqual(cm.exception.code, "source_changed")


@unittest.skipUnless(sys.platform == "linux", "AGENT-2 targets Linux")
class Agent2PreviewAndPublishTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CP2K_DATA_DIR", None)

    def _setup_workspace(self) -> Path:
        ws = _real_tempdir(self)
        (ws / "water.xyz").write_text(
            "3\nsynthetic water\nO 0.0 0.0 0.0\nH 0.757 0.586 0.0\nH -0.757 0.586 0.0\n",
            encoding="utf-8",
        )
        (ws / "dimer.xyz").write_text(
            "6\nsynthetic dimer\n"
            "O 0.0 0.0 0.0\nH 0.757 0.586 0.0\nH -0.757 0.586 0.0\n"
            "O 3.0 0.0 0.0\nH 3.757 0.586 0.0\nH 2.243 0.586 0.0\n",
            encoding="utf-8",
        )
        (ws / "calc").mkdir()
        return ws

    def test_preview_is_zero_write_and_matches_core_generator(self):
        ws = self._setup_workspace()
        (ws / "calc" / "taken.inp").write_text("existing\n", encoding="utf-8")
        before = _tree_snapshot(ws)

        with WorkspaceRoot.open(ws) as root:
            prev = execute_tool(
                root,
                "cp2kkit_preview_input",
                {
                    "structure_path": "water.xyz",
                    "settings": {"periodic": "NONE", "run_type": "ENERGY", "write_json": True},
                    "output_path": "calc/water.inp",
                },
            )
            self.assertTrue(prev["ok"], prev)
            d = prev["data"]
            self.assertFalse(d["data_dir_configured"])
            self.assertFalse(d["runtime_validated"])
            self.assertEqual(d["plan_kind"], "dft")
            self.assertEqual(d["project"], "water")
            self.assertEqual(len(d["planned_files"]), 2)
            self.assertEqual(d["planned_files"][0]["path"], "calc/water.inp")
            self.assertFalse(d["planned_files"][0]["exists"])
            self.assertTrue(d["planned_files"][0]["parent_exists"])

            core_text, core_manifest = generate_input(
                read_structure(ws / "water.xyz"),
                InputSettings(periodic="NONE", run_type="ENERGY", write_json=True),
            )
            self.assertEqual(d["input_text"], core_text)
            self.assertEqual(d["input_sha256"], core_manifest["input_sha256"])

            # Existing target and missing parent reported accurately without writing
            taken = execute_tool(
                root,
                "cp2kkit_preview_input",
                {
                    "structure_path": "water.xyz",
                    "settings": {"periodic": "NONE"},
                    "output_path": "calc/taken.inp",
                    "include_input_text": False,
                },
            )
            self.assertTrue(taken["ok"])
            self.assertIsNone(taken["data"]["input_text"])
            self.assertTrue(taken["data"]["planned_files"][0]["exists"])

            missing_parent = execute_tool(
                root,
                "cp2kkit_preview_input",
                {
                    "structure_path": "water.xyz",
                    "settings": {"periodic": "NONE"},
                    "output_path": "no_such_dir/water.inp",
                },
            )
            self.assertTrue(missing_parent["ok"])
            self.assertFalse(missing_parent["data"]["planned_files"][0]["parent_exists"])

            # Forbidden host-path settings -> path_denied
            for bad_field in ("data_dir", "basis_files", "potential_files", "aux_basis_files", "custom_basis_file"):
                res = execute_tool(
                    root,
                    "cp2kkit_preview_input",
                    {"structure_path": "water.xyz", "settings": {bad_field: "/etc/passwd"}},
                )
                self.assertFalse(res["ok"])
                self.assertEqual(res["error"]["code"], "path_denied")

            # Unknown setting or bad type -> invalid_argument
            self.assertEqual(
                execute_tool(root, "cp2kkit_preview_input", {"structure_path": "water.xyz", "settings": {"unknown_key": 1}})["error"]["code"],
                "invalid_argument",
            )
            self.assertEqual(
                execute_tool(root, "cp2kkit_preview_input", {"structure_path": "water.xyz", "settings": {"charge": True}})["error"]["code"],
                "invalid_argument",
            )

            # Scientific validation error -> validation_error
            bad_spin = execute_tool(
                root,
                "cp2kkit_preview_input",
                {"structure_path": "water.xyz", "settings": {"periodic": "NONE", "multiplicity": 2}},
            )
            self.assertFalse(bad_spin["ok"])
            self.assertEqual(bad_spin["error"]["code"], "validation_error")

            # Inline text cap
            with patch("cp2kkit.agent.MAX_INLINE_INPUT_TEXT_BYTES", 32):
                over = execute_tool(
                    root,
                    "cp2kkit_preview_input",
                    {"structure_path": "water.xyz", "settings": {"periodic": "NONE"}},
                )
                self.assertFalse(over["ok"])
                self.assertEqual(over["error"]["code"], "limit_exceeded")
                self.assertEqual(over["error"]["details"]["limit"], "max_inline_input_text_bytes")

        # Zero filesystem writes across all preview calls
        self.assertEqual(_tree_snapshot(ws), before)

    def test_pinned_cp2k_data_dir_checks_data_without_leaking_host_paths(self):
        ws = self._setup_workspace()
        data_base = _real_tempdir(self)
        data_dir = _make_cp2k_data_dir(data_base)

        with WorkspaceRoot.open(ws) as root, WorkspaceRoot.open(data_dir) as data_root:
            prev = execute_tool(
                root,
                "cp2kkit_preview_input",
                {
                    "structure_path": "water.xyz",
                    "settings": {"periodic": "NONE", "functional": "PBE0", "admm": True, "ri_hfx": True},
                    "output_path": "calc/pbe0.inp",
                },
                data_root=data_root,
            )
            self.assertTrue(prev["ok"], prev)
            d = prev["data"]
            self.assertTrue(d["data_dir_configured"])
            self.assertEqual(d["data_validation"], "data_checked")
            self.assertIn("BASIS_SET_FILE_NAME BASIS_MOLOPT", d["input_text"])
            self.assertIn("BASIS_SET_FILE_NAME BASIS_ADMM_UZH", d["input_text"])
            self.assertNotIn(str(data_dir), json.dumps(prev))
            self.assertNotIn(str(ws), json.dumps(prev))

            # Publish with write_json=True must also scrub host paths from sidecar JSON
            pub = execute_tool(
                root,
                "cp2kkit_publish_input",
                {
                    "structure_path": "water.xyz",
                    "output_path": "calc/pbe0.inp",
                    "settings": {"periodic": "NONE", "functional": "PBE0", "admm": True, "write_json": True},
                },
                allow_publish=True,
                data_root=data_root,
            )
            self.assertTrue(pub["ok"], pub)
            self.assertNotIn(str(data_dir), json.dumps(pub))
            self.assertNotIn(str(data_dir), (ws / "calc" / "pbe0.inp").read_text(encoding="utf-8"))
            sidecar_text = (ws / "calc" / "pbe0.inp.json").read_text(encoding="utf-8")
            self.assertNotIn(str(data_dir), sidecar_text)
            self.assertNotIn(str(ws), sidecar_text)

            # Official CP2K-style single-hop same-directory relative alias (e.g. BASIS_MOLOPT_UZH -> BASIS_MOLOPT_UZH_2026.2)
            (data_dir / "BASIS_MOLOPT_UZH_2026.2").write_text(
                basis_entry("O", "DZVP-MOLOPT-PBE-GTH-q6") + basis_entry("H", "DZVP-MOLOPT-PBE-GTH-q1"),
                encoding="utf-8",
            )
            (data_dir / "POTENTIAL_UZH_2026.2").write_text(
                potential_entry("O", 6, "GTH-PBE-q6") + potential_entry("H", 1, "GTH-PBE-q1"),
                encoding="utf-8",
            )
            (data_dir / "BASIS_MOLOPT_UZH").symlink_to("BASIS_MOLOPT_UZH_2026.2")
            (data_dir / "POTENTIAL_UZH").symlink_to("POTENTIAL_UZH_2026.2")
            rel_ok = execute_tool(
                root,
                "cp2kkit_preview_input",
                {"structure_path": "water.xyz", "settings": {"periodic": "NONE", "basis": "uzh-pbe-dzvp"}},
                data_root=data_root,
            )
            self.assertTrue(rel_ok["ok"], rel_ok)
            self.assertEqual(rel_ok["data"]["data_validation"], "data_checked")
            self.assertNotIn(str(data_dir), json.dumps(rel_ok))

            # Escaping, chained, and absolute symlinks inside pinned data_dir are refused with path_denied
            outside = data_base / "outside_basis"
            outside.write_text("outside\n", encoding="utf-8")
            (data_dir / "BASIS_MOLOPT").unlink()
            (data_dir / "BASIS_MOLOPT").symlink_to(data_dir / "GTH_POTENTIALS")
            denied = execute_tool(
                root,
                "cp2kkit_preview_input",
                {"structure_path": "water.xyz", "settings": {"periodic": "NONE"}},
                data_root=data_root,
            )
            self.assertFalse(denied["ok"])
            self.assertEqual(denied["error"]["code"], "path_denied")
            self.assertNotIn(str(data_dir), json.dumps(denied))

            # Relative parent escape ../ is also refused
            (data_dir / "BASIS_MOLOPT").unlink()
            (data_dir / "BASIS_MOLOPT").symlink_to("../outside_basis")
            denied_escape = execute_tool(
                root,
                "cp2kkit_preview_input",
                {"structure_path": "water.xyz", "settings": {"periodic": "NONE"}},
                data_root=data_root,
            )
            self.assertFalse(denied_escape["ok"])
            self.assertEqual(denied_escape["error"]["code"], "path_denied")

            # Chained relative symlink is refused
            (data_dir / "BASIS_MOLOPT").unlink()
            (data_dir / "BASIS_MOLOPT").symlink_to("BASIS_MOLOPT_UZH")
            denied_chain = execute_tool(
                root,
                "cp2kkit_preview_input",
                {"structure_path": "water.xyz", "settings": {"periodic": "NONE"}},
                data_root=data_root,
            )
            self.assertFalse(denied_chain["ok"])
            self.assertEqual(denied_chain["error"]["code"], "path_denied")

    def test_publish_requires_allow_publish_refuses_existing_and_checks_source_sha(self):
        ws = self._setup_workspace()
        before = _tree_snapshot(ws)

        with WorkspaceRoot.open(ws) as root:
            # 1. Disabled by default
            disabled = execute_tool(
                root,
                "cp2kkit_publish_input",
                {
                    "structure_path": "water.xyz",
                    "output_path": "calc/water.inp",
                    "settings": {"periodic": "NONE"},
                },
                allow_publish=False,
            )
            self.assertFalse(disabled["ok"])
            self.assertEqual(disabled["error"]["code"], "write_disabled")
            self.assertEqual(_tree_snapshot(ws), before)

            # 2. Preview -> publish with expected_source_sha256
            prev = execute_tool(
                root,
                "cp2kkit_preview_input",
                {
                    "structure_path": "water.xyz",
                    "output_path": "calc/water.inp",
                    "settings": {"periodic": "NONE", "write_json": True},
                },
            )
            self.assertTrue(prev["ok"])
            src_sha = prev["data"]["source"]["sha256"]

            # Wrong expected_source_sha256 -> source_changed
            mismatch = execute_tool(
                root,
                "cp2kkit_publish_input",
                {
                    "structure_path": "water.xyz",
                    "output_path": "calc/water.inp",
                    "expected_source_sha256": "0" * 64,
                    "settings": {"periodic": "NONE"},
                },
                allow_publish=True,
            )
            self.assertFalse(mismatch["ok"])
            self.assertEqual(mismatch["error"]["code"], "source_changed")
            self.assertFalse((ws / "calc" / "water.inp").exists())

            # Publish succeeds
            pub = execute_tool(
                root,
                "cp2kkit_publish_input",
                {
                    "structure_path": "water.xyz",
                    "output_path": "calc/water.inp",
                    "expected_source_sha256": src_sha,
                    "settings": {"periodic": "NONE", "write_json": True},
                },
                allow_publish=True,
            )
            self.assertTrue(pub["ok"], pub)
            self.assertFalse(pub["data"]["atomic_multi_file_guarantee"])
            self.assertFalse(pub["data"]["runtime_validated"])
            self.assertEqual(len(pub["data"]["published_files"]), 2)
            self.assertEqual(pub["data"]["published_files"][0]["sha256"], prev["data"]["input_sha256"])
            written_bytes = (ws / "calc" / "water.inp").read_bytes()
            self.assertEqual(hashlib.sha256(written_bytes).hexdigest(), prev["data"]["input_sha256"])

            # 3. Repeated call MUST refuse existing .inp (no silent overwrite!)
            repeat = execute_tool(
                root,
                "cp2kkit_publish_input",
                {
                    "structure_path": "water.xyz",
                    "output_path": "calc/water.inp",
                    "settings": {"periodic": "NONE", "cutoff": 600.0},
                },
                allow_publish=True,
            )
            self.assertFalse(repeat["ok"])
            self.assertEqual(repeat["error"]["code"], "output_exists")
            self.assertEqual((ws / "calc" / "water.inp").read_bytes(), written_bytes)

            # 4. Missing parent directory refused (never creates directories)
            missing_dir = execute_tool(
                root,
                "cp2kkit_publish_input",
                {
                    "structure_path": "water.xyz",
                    "output_path": "missing_dir/water.inp",
                    "settings": {"periodic": "NONE"},
                },
                allow_publish=True,
            )
            self.assertFalse(missing_dir["ok"])
            self.assertEqual(missing_dir["error"]["code"], "not_found")
            self.assertFalse((ws / "missing_dir").exists())

            # 5. Non-.inp target, symlink, dangling symlink, and directory target refused
            bad_ext = execute_tool(
                root,
                "cp2kkit_publish_input",
                {
                    "structure_path": "water.xyz",
                    "output_path": "calc/water.out",
                    "settings": {"periodic": "NONE"},
                },
                allow_publish=True,
            )
            self.assertFalse(bad_ext["ok"])
            self.assertEqual(bad_ext["error"]["code"], "invalid_argument")

            (ws / "calc" / "dir_target.inp").mkdir()
            (ws / "calc" / "dangling.inp").symlink_to(ws / "calc" / "missing_target.inp")
            (ws / "calc" / "symlink.inp").symlink_to(ws / "water.xyz")
            for blocked in ("calc/dir_target.inp", "calc/dangling.inp", "calc/symlink.inp"):
                res = execute_tool(
                    root,
                    "cp2kkit_publish_input",
                    {
                        "structure_path": "water.xyz",
                        "output_path": blocked,
                        "settings": {"periodic": "NONE"},
                    },
                    allow_publish=True,
                )
                self.assertFalse(res["ok"])
                self.assertEqual(res["error"]["code"], "output_exists")

            # 6. xTB preview and publish parity
            xtb_prev = execute_tool(
                root,
                "cp2kkit_preview_input",
                {
                    "structure_path": "water.xyz",
                    "output_path": "calc/xtb.inp",
                    "settings": {"periodic": "NONE", "method": "GFN1-xTB"},
                },
            )
            self.assertTrue(xtb_prev["ok"], xtb_prev)
            self.assertEqual(xtb_prev["data"]["plan_kind"], "xtb")
            self.assertEqual(xtb_prev["data"]["method"], "GFN1-xTB")
            xtb_pub = execute_tool(
                root,
                "cp2kkit_publish_input",
                {
                    "structure_path": "water.xyz",
                    "output_path": "calc/xtb.inp",
                    "settings": {"periodic": "NONE", "method": "GFN1-xTB"},
                },
                allow_publish=True,
            )
            self.assertTrue(xtb_pub["ok"], xtb_pub)
            self.assertEqual(xtb_pub["data"]["input_sha256"], xtb_prev["data"]["input_sha256"])

            # 7. CDD bundle publishes all 5 files exclusively and refuses partial collision
            cdd = execute_tool(
                root,
                "cp2kkit_publish_input",
                {
                    "structure_path": "dimer.xyz",
                    "output_path": "calc/dimer.inp",
                    "settings": {
                        "periodic": "NONE",
                        "density_difference": True,
                        "fragment_a_indices": "1-3",
                        "fragment_a_charge": 0,
                        "fragment_a_multiplicity": 1,
                        "fragment_b_charge": 0,
                        "fragment_b_multiplicity": 1,
                        "write_json": True,
                    },
                },
                allow_publish=True,
            )
            self.assertTrue(cdd["ok"], cdd)
            self.assertEqual(len(cdd["data"]["published_files"]), 5)
            for item in cdd["data"]["published_files"]:
                self.assertTrue((ws / item["path"]).is_file())
            self.assertEqual(list((ws / "calc").glob(".cp2kkit.*.tmp")), [])

    def test_publish_source_change_race_and_ownership_aware_rollback(self):
        ws = self._setup_workspace()
        with WorkspaceRoot.open(ws) as root:
            # 1. Source mutation right before linking -> source_changed, zero files created
            snap, _ = root.read_structure_file("water.xyz")

            def mutate_source():
                (ws / "water.xyz").write_text(
                    "3\nmutated\nO 0.0 0.0 0.0\nH 0.8 0.586 0.0\nH -0.8 0.586 0.0\n",
                    encoding="utf-8",
                )

            with self.assertRaises(AgentToolError) as cm:
                root.publish_exclusive_files(
                    [("calc/race.inp", b"content\n")],
                    verify_sources=lambda: root.verify_snapshot_unchanged(snap),
                    _before_publish_hook=mutate_source,
                )
            self.assertEqual(cm.exception.code, "source_changed")
            self.assertFalse((ws / "calc" / "race.inp").exists())
            self.assertEqual(list((ws / "calc").glob(".cp2kkit.*.tmp")), [])

            # 2. Mid-bundle failure rolls back owned file and leaves zero temp files
            def fail_after_first(index, _rel, _dev, _ino):
                if index == 0:
                    (ws / "calc" / "b.inp").write_text("appeared concurrently\n", encoding="utf-8")

            with self.assertRaises(AgentToolError) as cm:
                root.publish_exclusive_files(
                    [("calc/a.inp", b"first\n"), ("calc/b.inp", b"second\n")],
                    _after_link_hook=fail_after_first,
                )
            self.assertEqual(cm.exception.code, "output_exists")
            self.assertFalse((ws / "calc" / "a.inp").exists())
            self.assertEqual((ws / "calc" / "b.inp").read_text(encoding="utf-8"), "appeared concurrently\n")
            self.assertEqual(list((ws / "calc").glob(".cp2kkit.*.tmp")), [])

            # 3. Ownership-aware rollback preserves another writer's replacement inode
            other_tmp = ws / "calc" / "other_writer.inp"
            other_tmp.write_text("OTHER WRITER INODE\n", encoding="utf-8")

            def replace_first_and_fail(index, _rel, _dev, _ino):
                if index == 0:
                    os.replace(other_tmp, ws / "calc" / "owned.inp")
                    raise AgentToolError("io_error", "simulated failure after replace", {})

            with self.assertRaises(AgentToolError) as cm:
                root.publish_exclusive_files(
                    [("calc/owned.inp", b"ours\n"), ("calc/next.inp", b"next\n")],
                    _after_link_hook=replace_first_and_fail,
                )
            self.assertEqual(cm.exception.code, "io_error")
            self.assertEqual((ws / "calc" / "owned.inp").read_text(encoding="utf-8"), "OTHER WRITER INODE\n")
            self.assertFalse((ws / "calc" / "next.inp").exists())
            self.assertEqual(list((ws / "calc").glob(".cp2kkit.*.tmp")), [])

            # 4. Unsupported hard-link errno -> unsupported_filesystem + cleanup
            with patch("cp2kkit.agent_workspace.os.link", side_effect=OSError(errno.EOPNOTSUPP, "no link")):
                with self.assertRaises(AgentToolError) as cm:
                    root.publish_exclusive_files([("calc/nolink.inp", b"abc\n")])
            self.assertEqual(cm.exception.code, "unsupported_filesystem")
            self.assertFalse((ws / "calc" / "nolink.inp").exists())
            self.assertEqual(list((ws / "calc").glob(".cp2kkit.*.tmp")), [])

    def test_worker_subprocess_allow_publish_and_data_fd(self):
        ws = self._setup_workspace()
        data_base = _real_tempdir(self)
        data_dir = _make_cp2k_data_dir(data_base)
        env = {
            "PATH": os.environ.get("PATH", ""),
            "PYTHONPATH": str(ROOT / "src"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONNOUSERSITE": "1",
        }
        with WorkspaceRoot.open(ws) as root, WorkspaceRoot.open(data_dir) as data_root:
            req = json.dumps({
                "tool": "cp2kkit_publish_input",
                "arguments": {
                    "structure_path": "water.xyz",
                    "output_path": "calc/w.inp",
                    "settings": {"periodic": "NONE", "functional": "PBE0", "admm": True},
                },
            }).encode("utf-8")

            # Without --allow-publish -> write_disabled
            p_ro = subprocess.run(
                [sys.executable, "-B", "-m", "cp2kkit._agent_worker",
                 "--root-fd", str(root.fd), "--data-fd", str(data_root.fd)],
                input=req,
                capture_output=True,
                pass_fds=(root.fd, data_root.fd),
                cwd="/",
                env=env,
                timeout=10,
            )
            self.assertEqual(p_ro.returncode, 0)
            self.assertEqual(json.loads(p_ro.stdout.decode("utf-8"))["error"]["code"], "write_disabled")
            self.assertFalse((ws / "calc" / "w.inp").exists())

            # With --allow-publish -> succeeds
            p_rw = subprocess.run(
                [sys.executable, "-B", "-m", "cp2kkit._agent_worker",
                 "--root-fd", str(root.fd), "--data-fd", str(data_root.fd), "--allow-publish"],
                input=req,
                capture_output=True,
                pass_fds=(root.fd, data_root.fd),
                cwd="/",
                env=env,
                timeout=10,
            )
            self.assertEqual(p_rw.returncode, 0, p_rw.stderr.decode("utf-8", errors="replace"))
            payload = json.loads(p_rw.stdout.decode("utf-8"))
            self.assertTrue(payload["ok"], payload)
            self.assertTrue((ws / "calc" / "w.inp").is_file())
            self.assertNotIn(str(data_dir), (ws / "calc" / "w.inp").read_text(encoding="utf-8"))

    def test_mcp_cli_flags_and_data_dir_validation(self):
        parser = build_parser()
        parsed = parser.parse_args(["--workspace", "/tmp", "--allow-publish", "--cp2k-data-dir", "/var/tmp"])
        self.assertTrue(parsed.allow_publish)
        self.assertEqual(parsed.cp2k_data_dir, "/var/tmp")

        ws = self._setup_workspace()
        out, err = io.StringIO(), io.StringIO()
        with patch("cp2kkit.mcp_server._load_mcp_sdk", return_value={"anyio": None}):
            with redirect_stdout(out), redirect_stderr(err):
                code = mcp_main(["--workspace", str(ws), "--cp2k-data-dir", "relative/data"])
        self.assertEqual(code, 2)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("cp2kkit-mcp:", err.getvalue())


if __name__ == "__main__":
    unittest.main()
