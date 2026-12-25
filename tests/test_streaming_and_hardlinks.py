"""Regression tests for PERF-1 streaming I/O, AGENT-1 parity, and ROB-1 hard-link diagnostics."""
import errno
import hashlib
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from cp2kkit.agent import execute_tool
from cp2kkit.agent_workspace import WorkspaceRoot
from cp2kkit.cli import main
from cp2kkit.cube import diff_cubes
from cp2kkit.cube_profile import write_planar_profile
from cp2kkit.discovery import classify_output_text, discover, resolve_output
from cp2kkit.errors import AmbiguousProject, KitError, ParseError
from cp2kkit.inputgen import InputSettings, write_input
from cp2kkit.io import read_text, staged_files, stream_text_lines
from cp2kkit.parser import parse_output, parse_output_text
from cp2kkit.quality import quality_report
from cp2kkit.structure import Structure
from cp2kkit.trajectory import match_trajectory
from tests.test_cube import synthetic_cube

FIXTURES = Path(__file__).parent / "fixtures"


class StreamingIOTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_stream_text_lines_matches_splitlines_and_sha256_across_chunk_sizes(self):
        samples = [
            b"",
            b"single line without newline",
            b"line1\nline2\n",
            b"crlf1\r\ncrlf2\r\n\r\n",
            b"cr1\rcr2\r",
            b"mixed\r\n\r\nbare\rend\n\n",
            "alpha \u03b1\u03b2\u03b3 \u2014 caf\u00e9\r\nsep\u2028next\n".encode("utf-8"),
            b"a\rb\r\nc\n\nd\r",
        ]
        for idx, raw in enumerate(samples):
            path = self.root / f"sample-{idx}.txt"
            path.write_bytes(raw)
            expected_text, expected_prov = read_text(path)
            expected_lines = expected_text.splitlines()
            for chunk_bytes in (1, 2, 3, 5, 7, 13, 64):
                with self.subTest(sample=idx, chunk_bytes=chunk_bytes):
                    stream = stream_text_lines(path, chunk_bytes=chunk_bytes)
                    lines = list(stream)
                    self.assertEqual(lines, expected_lines)
                    self.assertEqual(stream.provenance, expected_prov)
                    with self.assertRaises(KitError):
                        list(stream)

    def test_stream_text_lines_enforces_strict_utf8_and_os_errors(self):
        for idx, raw in enumerate((b"\xff\n", b"valid\n" + b"a" * 100 + b"\xfe\n", b"truncated\xe2\x94")):
            path = self.root / f"bad-{idx}.txt"
            path.write_bytes(raw)
            with self.subTest(sample=idx), self.assertRaises(ParseError):
                list(stream_text_lines(path, chunk_bytes=16))
        with self.assertRaises(KitError):
            list(stream_text_lines(self.root / "missing.txt"))

    def test_discovery_scans_past_multiple_chunks_for_projects_and_invalid_utf8(self):
        filler = ("    10 OT DIIS  0.15E+00  0.3  0.0001  -17.1234  -1.0E-06\n") * 2000  # >110 KiB
        multi = self.root / "multi.out"
        multi.write_text(
            "CP2K| version string: CP2K version 2026.2\n"
            "GLOBAL| Project name alpha\n"
            + filler
            + "GLOBAL| Project name beta\n",
            encoding="utf-8",
        )
        with self.assertRaises(AmbiguousProject) as ctx:
            discover(self.root)
        self.assertEqual(ctx.exception.candidates, ("alpha", "beta"))
        multi.unlink()

        valid = self.root / "good.out"
        valid.write_text(
            "CP2K| version string: CP2K version 2026.2\nGLOBAL| Project name good\n",
            encoding="utf-8",
        )
        corrupt = self.root / "late-bad.log"
        corrupt.write_bytes(
            b"CP2K| version string: CP2K version 2026.2\n"
            + filler.encode("utf-8")
            + b"\xffinvalid\n"
        )
        with self.assertRaises(ParseError):
            discover(self.root)
        # Explicit project selection still skips unreadable candidate with warning.
        self.assertEqual(resolve_output(self.root, project="good"), valid)

    def test_streaming_parser_and_text_parser_parity_including_agent(self):
        cases = {
            "normal.out": (FIXTURES / "normal.out").read_text(encoding="utf-8"),
            "restart.out": (FIXTURES / "restart.out").read_text(encoding="utf-8"),
            "truncated.out": (FIXTURES / "truncated.out").read_text(encoding="utf-8"),
            "unconverged.out": (FIXTURES / "unconverged.out").read_text(encoding="utf-8"),
            "complex.out": (
                "PROGRAM STARTED AT 2026-01-01 00:00:00.000\n"
                "CP2K| version string: CP2K version 2026.2\n"
                "GLOBAL| Project name complex_run\n"
                "GLOBAL| Run type GEO_OPT\n"
                "  - Atoms: 3\n"
                + ("    12 OT DIIS 0.15E+00 0.3 0.0001 -17.1 -1.0E-06\n" * 2000)
                + "OPTIMIZATION STEP: 1\n"
                "SCF run converged in 8 steps\n"
                "ENERGY| Total FORCE_EVAL ( QS ) energy [hartree] -17.25\n"
                "OPT| Step number 1\n"
                "OPT| Maximum gradient is converged YES\n"
                "OPT| RMS gradient is converged YES\n"
                "OPT| Maximum step size is converged YES\n"
                "OPT| RMS step size is converged YES\n"
                "GEOMETRY OPTIMIZATION COMPLETED\n"
                "Total wall time [s] 12.5\n"
                "PROGRAM ENDED AT 2026-01-01 00:00:12.500\n"
                "*** [WARNING] post-end note\n"
            ),
        }
        ws_dir = self.root / "ws"
        ws_dir.mkdir()
        for name, content in cases.items():
            path = ws_dir / name
            path.write_text(content, encoding="utf-8")
            with self.subTest(case=name):
                text, prov = read_text(path)
                streamed = parse_output(path)
                from_text = parse_output_text(text, prov)
                self.assertEqual(streamed.to_dict(), from_text.to_dict())
                self.assertEqual(quality_report(streamed), quality_report(from_text))
                self.assertEqual(
                    classify_output_text(text, fallback_stem=path.stem).project,
                    streamed.project or path.stem,
                )

        if sys.platform == "linux":
            with WorkspaceRoot.open(ws_dir) as ws:
                disc = execute_tool(ws, "cp2kkit_discover", {"directory": "."})
                self.assertTrue(disc["ok"])
                agent_names = sorted(p["name"] for p in disc["data"]["projects"])
                core_names = sorted(p.name for p in discover(ws_dir))
                self.assertEqual(agent_names, core_names)

                parsed_env = execute_tool(ws, "cp2kkit_parse_output", {"path": "complex.out"})
                qual_env = execute_tool(ws, "cp2kkit_assess_quality", {"path": "complex.out"})
                self.assertTrue(parsed_env["ok"])
                self.assertTrue(qual_env["ok"])
                core_run = parse_output(ws_dir / "complex.out")
                core_qual = quality_report(core_run)
                self.assertEqual(parsed_env["data"]["source"]["sha256"], core_run.source["sha256"])
                self.assertEqual(qual_env["data"]["status"], core_qual["status"])
                self.assertEqual(
                    qual_env["data"]["segments"][0]["final_energy"]["value"],
                    core_qual["segments"][0]["final_energy"]["value"],
                )

    def test_streaming_match_trajectory_atom_count_check(self):
        out = self.root / "geo.out"
        xyz = self.root / "geo-pos-1.xyz"
        out.write_text(
            "PROGRAM STARTED AT synthetic\n"
            "CP2K| version string: synthetic\n"
            "GLOBAL| Project name geo\n"
            "GLOBAL| Run type GEO_OPT\n"
            "  - Atoms: 3\n"
            "OPTIMIZATION STEP: 1\n"
            "SCF run converged in 5 steps\n"
            "ENERGY| Total FORCE_EVAL ( QS ) energy [hartree] -17.25\n"
            "GEOMETRY OPTIMIZATION COMPLETED\n"
            "PROGRAM ENDED AT synthetic\n",
            encoding="utf-8",
        )
        xyz.write_text(
            "3\n i = 1, time = 0.0, E = -17.25\n"
            "O 0 0 0\nH 0.7 0.5 0\nH -0.7 0.5 0\n",
            encoding="utf-8",
        )
        report = match_trajectory(out, xyz)
        self.assertEqual(report.output_atom_count, 3)
        self.assertEqual(len(report.matches), 1)
        self.assertEqual(report.matches[0]["status"], "matched")


class UnsupportedHardLinkTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_staged_files_unsupported_hard_link_diagnoses_and_rolls_back(self):
        errnos = [errno.EOPNOTSUPP, errno.EPERM, errno.ENOSYS, errno.EXDEV, errno.EMLINK]
        for code in errnos:
            with self.subTest(errno=code):
                first = self.root / f"first-{code}.out"
                second = self.root / f"second-{code}.json"
                real_link = os.link

                def fail_second(src, dst):
                    if Path(dst) == second:
                        raise OSError(code, os.strerror(code), str(src), None, str(dst))
                    real_link(src, dst)

                with patch("cp2kkit.io.os.link", side_effect=fail_second):
                    with self.assertRaises(KitError) as caught:
                        with staged_files([first, second]) as streams:
                            streams[0].write("one")
                            streams[1].write("two")
                self.assertEqual(caught.exception.code, 2)
                self.assertIn("hard links", str(caught.exception))
                self.assertIn("does not fall back", str(caught.exception))
                self.assertIsInstance(caught.exception.__cause__, OSError)
                self.assertEqual(caught.exception.__cause__.errno, code)
                self.assertFalse(first.exists())
                self.assertFalse(second.exists())
                self.assertFalse(list(self.root.glob(".*.tmp")))

    def test_staged_files_unsupported_hard_link_preserves_replaced_foreign_inode(self):
        first = self.root / "first.out"
        second = self.root / "second.json"
        real_link = os.link

        def replace_then_fail(src, dst):
            if Path(dst) == second:
                first.rename(self.root / "moved-away")
                first.write_text("user file", encoding="utf-8")
                raise OSError(errno.EOPNOTSUPP, "Operation not supported")
            real_link(src, dst)

        with patch("cp2kkit.io.os.link", side_effect=replace_then_fail):
            with self.assertRaises(KitError):
                with staged_files([first, second]) as streams:
                    streams[0].write("ours")
                    streams[1].write("ours")
        self.assertEqual(first.read_text(encoding="utf-8"), "user file")
        self.assertFalse(second.exists())
        self.assertFalse(list(self.root.glob(".*.tmp")))

    def test_write_input_unsupported_hard_link_rolls_back_sidecar_and_temp(self):
        structure = Structure(["He"], [[0.0, 0.0, 0.0]], None, [False] * 3, {"path": "synthetic.xyz"})
        output = self.root / "calc.inp"
        sidecar = Path(str(output) + ".json")
        with patch("cp2kkit.inputgen.os.link", side_effect=OSError(errno.EPERM, "Operation not permitted")):
            with self.assertRaises(KitError) as caught:
                write_input(structure, InputSettings(write_json=True), output)
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("hard links", str(caught.exception))
        self.assertFalse(output.exists())
        self.assertFalse(sidecar.exists())
        self.assertFalse(list(self.root.glob(".*.tmp")))

    def test_cli_unsupported_hard_link_exits_2_without_copy_fallback(self):
        a = self.root / "a.cube"
        b = self.root / "b.cube"
        a.write_text(synthetic_cube([2, 2, 2, 2]), encoding="utf-8")
        b.write_text(synthetic_cube([1, 1, 1, 1]), encoding="utf-8")
        diff_out = self.root / "delta.cube"
        planar_out = self.root / "planar.csv"
        with patch("cp2kkit.io.os.link", side_effect=OSError(errno.EOPNOTSUPP, "Operation not supported")):
            err = io.StringIO()
            with redirect_stderr(err), redirect_stdout(io.StringIO()):
                code_diff = main(["cube-diff", str(a), str(b), "-o", str(diff_out)])
            self.assertEqual(code_diff, 2)
            self.assertIn("hard links", err.getvalue())
            self.assertFalse(diff_out.exists())
            self.assertFalse(Path(str(diff_out) + ".json").exists())

            err2 = io.StringIO()
            with redirect_stderr(err2), redirect_stdout(io.StringIO()):
                code_planar = main(["cube-planar", str(a), "-o", str(planar_out)])
            self.assertEqual(code_planar, 2)
            self.assertIn("hard links", err2.getvalue())
            self.assertFalse(planar_out.exists())
            self.assertFalse(Path(str(planar_out) + ".json").exists())

        # Direct API calls also leave no outputs.
        with patch("cp2kkit.io.os.link", side_effect=OSError(errno.EOPNOTSUPP, "Operation not supported")):
            with self.assertRaises(KitError):
                diff_cubes([a, b], diff_out)
            with self.assertRaises(KitError):
                write_planar_profile(a, planar_out)
        self.assertFalse(diff_out.exists())
        self.assertFalse(planar_out.exists())
        self.assertFalse(list(self.root.glob(".*.tmp")))


if __name__ == "__main__":
    unittest.main()
