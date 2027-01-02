"""SDK-free tests for AGENT-1 tool contracts, parity, redaction, and worker."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cp2kkit import __version__
from cp2kkit.agent import (
    MAX_EVIDENCE_LINES,
    MAX_SEGMENTS,
    TOOL_CONTRACT_VERSION,
    TOOL_SPEC_BY_NAME,
    TOOL_SPECS,
    execute_tool,
)
from cp2kkit.agent_workspace import WorkspaceRoot
from cp2kkit.parser import parse_output
from cp2kkit.quality import quality_report

FIXTURES = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).resolve().parents[1]


def _real_tempdir(testcase: unittest.TestCase) -> Path:
    temp = tempfile.TemporaryDirectory()
    testcase.addCleanup(temp.cleanup)
    return Path(temp.name).resolve()


@unittest.skipUnless(sys.platform == "linux", "AGENT-1 targets Linux")
class AgentToolContractTests(unittest.TestCase):
    def test_tool_specs_and_unknown_tool_raises_key_error(self):
        self.assertEqual(
            [spec.name for spec in TOOL_SPECS],
            [
                "cp2kkit_discover",
                "cp2kkit_parse_output",
                "cp2kkit_assess_quality",
                "cp2kkit_inspect_structure",
                "cp2kkit_parse_vibration",
                "cp2kkit_check_cube",
                "cp2kkit_parse_populations",
                "cp2kkit_compute_thermochemistry",
                "cp2kkit_analyze_dos",
                "cp2kkit_analyze_band_structure",
                "cp2kkit_compute_work_function",
                "cp2kkit_preview_input",
                "cp2kkit_publish_input",
            ],
        )
        ws = _real_tempdir(self)
        with WorkspaceRoot.open(ws) as root:
            with self.assertRaises(KeyError):
                execute_tool(root, "cp2kkit_nonexistent", {})

    def test_fixture_parity_with_core_parser_and_quality(self):
        ws = _real_tempdir(self)
        for name in ("normal.out", "truncated.out", "unconverged.out", "restart.out"):
            shutil.copyfile(FIXTURES / name, ws / name)

        with WorkspaceRoot.open(ws) as root:
            for name in ("normal.out", "truncated.out", "unconverged.out", "restart.out"):
                with self.subTest(fixture=name):
                    core_run = parse_output(ws / name)
                    core_quality = quality_report(core_run)

                    parsed = execute_tool(root, "cp2kkit_parse_output", {"path": name})
                    assessed = execute_tool(root, "cp2kkit_assess_quality", {"path": name})

                    self.assertTrue(parsed["ok"])
                    self.assertTrue(assessed["ok"])
                    self.assertEqual(parsed["tool_contract_version"], TOOL_CONTRACT_VERSION)
                    self.assertEqual(parsed["toolkit_version"], __version__)
                    self.assertNotIn("schema_version", parsed["data"])

                    pdata = parsed["data"]
                    self.assertEqual(pdata["source"]["path"], name)
                    self.assertEqual(pdata["source"]["sha256"], core_run.source["sha256"])
                    self.assertEqual(pdata["source"]["size_bytes"], core_run.source["size_bytes"])
                    self.assertEqual(pdata["software"], "CP2K")
                    self.assertEqual(pdata["project"], core_run.project)
                    self.assertEqual(pdata["project_status"], "present")
                    self.assertIsNone(pdata["exit_status"])
                    self.assertEqual(pdata["parser_warning_count"], len(core_run.parser_warnings))
                    self.assertEqual(len(pdata["segments"]), len(core_run.segments))

                    if name == "normal.out":
                        self.assertEqual(pdata["software_version"], "CP2K version 2026.1")
                    else:
                        self.assertIsNone(pdata["software_version"])

                    for pseg, cseg in zip(pdata["segments"], core_run.segments):
                        self.assertEqual(pseg["id"], cseg.id)
                        self.assertEqual(pseg["run_type"], cseg.run_type)
                        self.assertEqual(pseg["started"], cseg.started)
                        self.assertEqual(pseg["completed"], cseg.completed)
                        self.assertEqual(pseg["scf_converged"], cseg.scf_converged)
                        self.assertEqual(pseg["geometry_converged"], cseg.geometry_converged)
                        self.assertEqual(pseg["energy_count"], len(cseg.energies))
                        self.assertEqual(pseg["scf_record_count"], len(cseg.scf_iterations))
                        self.assertEqual(pseg["optimization_step_count"], len(cseg.optimization_steps))
                        self.assertEqual(pseg["unparsed_energy_count"], len(cseg.unparsed_energy_records))
                        self.assertEqual(pseg["unparsed_optimization_count"], len(cseg.unparsed_optimization_records))
                        if cseg.last_observed_energy is None:
                            self.assertIsNone(pseg["last_observed_energy"])
                        else:
                            lo = pseg["last_observed_energy"]
                            clo = cseg.last_observed_energy
                            self.assertEqual(lo["index"], clo.index)
                            self.assertEqual(lo["step"], clo.step)
                            self.assertEqual(lo["scf_converged"], clo.scf_converged)
                            self.assertEqual(lo["scf_association"], clo.scf_association)
                            self.assertEqual(lo["quantity"]["value"], clo.quantity.value)
                            self.assertEqual(lo["quantity"]["unit"], clo.quantity.unit)
                            self.assertEqual(lo["quantity"]["source"], {"path": name, "line": clo.quantity.source.line})
                            self.assertNotIn("text", lo["quantity"]["source"])

                    qdata = assessed["data"]
                    self.assertEqual(qdata["source"], pdata["source"])
                    self.assertIsNone(qdata["exit_status"])
                    self.assertEqual(qdata["status"], core_quality["status"])
                    self.assertEqual(qdata["parser_warning_count"], len(core_quality["parser_warnings"]))
                    self.assertEqual(qdata["limitations"], core_quality["limitations"])
                    self.assertEqual(len(qdata["segments"]), len(core_quality["segments"]))
                    for qseg, cseg in zip(qdata["segments"], core_quality["segments"]):
                        for key in (
                            "segment", "run_type", "status", "completed",
                            "electronic_converged", "geometry_converged", "geometry_required",
                            "energy_usable", "reasons", "optimization_step_count",
                            "last_optimization_criteria",
                        ):
                            self.assertEqual(qseg[key], cseg[key])
                        self.assertNotIn("settings", qseg)
                        self.assertNotIn("evidence", qseg)
                        self.assertEqual(qseg["evidence_lines"], sorted(set(qseg["evidence_lines"])))

                    # Specifically verify unconverged 0.0 is preserved and not null
                    if name == "unconverged.out":
                        self.assertEqual(pdata["segments"][0]["last_observed_energy"]["quantity"]["value"], 0.0)
                        self.assertEqual(qdata["segments"][0]["final_energy"]["value"], 0.0)
                        self.assertFalse(qdata["segments"][0]["energy_usable"])
                    # Truncated returns ok=True with status=not_passed
                    if name == "truncated.out":
                        self.assertEqual(qdata["status"], "not_passed")
                        self.assertFalse(qdata["segments"][0]["completed"])

    def test_discover_grouping_empty_redaction_and_ambiguity(self):
        ws = _real_tempdir(self)
        empty = ws / "empty"
        empty.mkdir()
        (empty / "notes.txt").write_text("unrelated\n", encoding="utf-8")
        (empty / "wrapper.log").write_text("SLURM wrapper output\n", encoding="utf-8")
        (empty / "nested").mkdir()
        (empty / "nested" / "deep.out").write_bytes((FIXTURES / "normal.out").read_bytes())

        # Distinct redacted project names must not be merged together
        red = ws / "redacted"
        red.mkdir()
        base = (FIXTURES / "normal.out").read_text(encoding="utf-8")
        (red / "a.out").write_text(base.replace("Project name demo", "Project name bad/name1"), encoding="utf-8")
        (red / "b.out").write_text(base.replace("Project name demo", "Project name bad/name2"), encoding="utf-8")
        (red / "c.LOG").write_text(base.replace("GLOBAL| Project name demo\n", ""), encoding="utf-8")

        # Ambiguous project late in file
        amb = ws / "ambiguous"
        amb.mkdir()
        (amb / "multi.out").write_text(
            base + "\n" + ("# filler\n" * 50) + " GLOBAL| Project name second_proj\n",
            encoding="utf-8",
        )

        with WorkspaceRoot.open(ws) as root:
            res_empty = execute_tool(root, "cp2kkit_discover", {"directory": "empty"})
            self.assertTrue(res_empty["ok"])
            self.assertEqual(res_empty["data"], {"directory": "empty", "projects": []})

            res_red = execute_tool(root, "cp2kkit_discover", {"directory": "redacted"})
            self.assertTrue(res_red["ok"])
            projects = res_red["data"]["projects"]
            # Sorted by raw project name: bad/name1, bad/name2, c (stem fallback)
            self.assertEqual(len(projects), 3)
            self.assertEqual(projects[0]["name"], None)
            self.assertEqual(projects[0]["name_status"], "redacted")
            self.assertEqual([o["path"] for o in projects[0]["outputs"]], ["redacted/a.out"])
            self.assertEqual(projects[1]["name"], None)
            self.assertEqual(projects[1]["name_status"], "redacted")
            self.assertEqual([o["path"] for o in projects[1]["outputs"]], ["redacted/b.out"])
            self.assertEqual(projects[2]["name"], "c")
            self.assertEqual(projects[2]["name_status"], "present")
            self.assertEqual([o["path"] for o in projects[2]["outputs"]], ["redacted/c.LOG"])

            res_amb = execute_tool(root, "cp2kkit_discover", {"directory": "ambiguous"})
            self.assertFalse(res_amb["ok"])
            self.assertEqual(res_amb["error"]["code"], "ambiguous_project")
            self.assertEqual(res_amb["error"]["details"]["path"], "ambiguous/multi.out")
            self.assertEqual(res_amb["error"]["details"]["candidates"], ["demo", "second_proj"])
            self.assertEqual(res_amb["error"]["details"]["redacted_candidate_count"], 0)
            self.assertEqual(res_amb["error"]["details"]["omitted_candidate_count"], 0)

    def test_optimization_contradiction_bad_energy_non_finite_and_redaction(self):
        ws = _real_tempdir(self)
        # Optimization contradiction (0.5.3 rule)
        (ws / "contradict.out").write_text(
            " CP2K| version string: CP2K version 2026.2 (private-host:/home/secret)\n"
            " PROGRAM STARTED AT 2026-01-01 00:00:00\n"
            " GLOBAL| Project name proj/secret\n"
            " GLOBAL| Run type GEO_OPT\n"
            " OPTIMIZATION STEP: 1\n"
            " SCF run converged in 5 steps\n"
            " ENERGY| Total FORCE_EVAL ( QS ) energy [hartree] : -10.5\n"
            " OPT| Step number 1\n"
            " OPT| Maximum step size 0.010\n"
            " OPT| Convergence limit for Maximum step size 0.003\n"
            " OPT| Maximum step size is converged NO\n"
            " GEOMETRY OPTIMIZATION COMPLETED\n"
            " PROGRAM ENDED AT 2026-01-01 00:00:05\n",
            encoding="utf-8",
        )
        # Malformed NaN energy is parseable (ok=True, not_passed)
        (ws / "nan_energy.out").write_text(
            " CP2K| version string: CP2K version 2026.2\n"
            " GLOBAL| Run type ENERGY\n"
            " SCF run converged in 5 steps\n"
            " ENERGY| Total FORCE_EVAL ( QS ) energy [a.u.]: NaN\n"
            " PROGRAM ENDED AT 2026-01-01 00:00:05\n",
            encoding="utf-8",
        )
        # Overflow energy raises ParseError with line number -> parse_error
        (ws / "overflow.out").write_text(
            " CP2K| version string: CP2K version 2026.2\n"
            " ENERGY| Total FORCE_EVAL ( QS ) energy [a.u.]: 1e999\n",
            encoding="utf-8",
        )
        # Invalid UTF-8
        (ws / "bad_utf8.out").write_bytes(b"CP2K|\xff\n")
        # Not CP2K
        (ws / "other.out").write_text("hello world\n", encoding="utf-8")

        with WorkspaceRoot.open(ws) as root:
            p = execute_tool(root, "cp2kkit_parse_output", {"path": "contradict.out"})
            self.assertTrue(p["ok"])
            self.assertEqual(p["data"]["software_version"], "CP2K version 2026.2")
            self.assertIsNone(p["data"]["project"])
            self.assertEqual(p["data"]["project_status"], "redacted")
            self.assertNotIn("private-host", json.dumps(p))
            self.assertNotIn("proj/secret", json.dumps(p))

            q = execute_tool(root, "cp2kkit_assess_quality", {"path": "contradict.out"})
            self.assertTrue(q["ok"])
            self.assertEqual(q["data"]["status"], "not_passed")
            self.assertEqual(q["data"]["segments"][0]["status"], "failed")
            self.assertFalse(q["data"]["segments"][0]["energy_usable"])
            self.assertEqual(
                q["data"]["segments"][0]["last_optimization_criteria"]["criteria"]["max_step"]["unit"],
                "bohr",
            )

            q_nan = execute_tool(root, "cp2kkit_assess_quality", {"path": "nan_energy.out"})
            self.assertTrue(q_nan["ok"])
            self.assertEqual(q_nan["data"]["status"], "not_passed")

            p_nan = execute_tool(root, "cp2kkit_parse_output", {"path": "nan_energy.out"})
            self.assertTrue(p_nan["ok"])
            self.assertIsNone(p_nan["data"]["project"])
            self.assertEqual(p_nan["data"]["project_status"], "missing")

            p_over = execute_tool(root, "cp2kkit_parse_output", {"path": "overflow.out"})
            self.assertFalse(p_over["ok"])
            self.assertEqual(p_over["error"]["code"], "parse_error")
            self.assertEqual(p_over["error"]["details"], {"path": "overflow.out", "line": 2})

            p_utf8 = execute_tool(root, "cp2kkit_parse_output", {"path": "bad_utf8.out"})
            self.assertFalse(p_utf8["ok"])
            self.assertEqual(p_utf8["error"]["code"], "parse_error")
            self.assertEqual(p_utf8["error"]["details"], {"path": "bad_utf8.out"})

            p_other = execute_tool(root, "cp2kkit_parse_output", {"path": "other.out"})
            self.assertFalse(p_other["ok"])
            self.assertEqual(p_other["error"]["code"], "parse_error")

    def test_evidence_line_cap_and_segment_budget(self):
        ws = _real_tempdir(self)
        # > 24 evidence lines in one segment
        many_scf = [
            " CP2K| version string: CP2K version 2026.2",
            " PROGRAM STARTED AT 2026-01-01 00:00:00",
            " GLOBAL| Project name many",
            " GLOBAL| Run type ENERGY",
        ]
        for idx in range(1, 35):
            many_scf.append(f" SCF run converged in {idx} steps")
        many_scf.append(" ENERGY| Total FORCE_EVAL ( QS ) energy [a.u.]: -5.0")
        many_scf.append(" PROGRAM ENDED AT 2026-01-01 00:00:05")
        (ws / "many_ev.out").write_text("\n".join(many_scf) + "\n", encoding="utf-8")

        # > MAX_SEGMENTS segments -> limit_exceeded (never truncated)
        one_seg = (FIXTURES / "normal.out").read_text(encoding="utf-8") + "\n"
        (ws / "too_many_seg.out").write_text(one_seg * (MAX_SEGMENTS + 1), encoding="utf-8")
        (ws / "exact_seg.out").write_text(one_seg * MAX_SEGMENTS, encoding="utf-8")

        with WorkspaceRoot.open(ws) as root:
            q = execute_tool(root, "cp2kkit_assess_quality", {"path": "many_ev.out"})
            self.assertTrue(q["ok"])
            seg = q["data"]["segments"][0]
            self.assertEqual(len(seg["evidence_lines"]), MAX_EVIDENCE_LINES)
            self.assertGreater(seg["evidence_lines_omitted"], 0)

            p_ok = execute_tool(root, "cp2kkit_parse_output", {"path": "exact_seg.out"})
            self.assertTrue(p_ok["ok"])
            self.assertEqual(len(p_ok["data"]["segments"]), MAX_SEGMENTS)

            p_bad = execute_tool(root, "cp2kkit_parse_output", {"path": "too_many_seg.out"})
            self.assertFalse(p_bad["ok"])
            self.assertEqual(p_bad["error"]["code"], "limit_exceeded")
            self.assertEqual(p_bad["error"]["details"]["limit"], "max_segments")

    def test_argument_validation_rejects_unknown_keys_and_wrong_types(self):
        ws = _real_tempdir(self)
        with WorkspaceRoot.open(ws) as root:
            for tool, args in (
                ("cp2kkit_discover", {"directory": ".", "extra": 1}),
                ("cp2kkit_discover", {"directory": None}),
                ("cp2kkit_discover", ["."]),
                ("cp2kkit_parse_output", {}),
                ("cp2kkit_parse_output", {"path": "a.out", "strict": True}),
                ("cp2kkit_assess_quality", {"path": "a.out", "strict": True}),
                ("cp2kkit_assess_quality", {"path": 123}),
            ):
                with self.subTest(tool=tool, args=args):
                    res = execute_tool(root, tool, args)
                    self.assertFalse(res["ok"])
                    self.assertEqual(res["error"]["code"], "invalid_argument")
                    self.assertNotIn("extra", repr(res["error"]))
                    self.assertNotIn("strict", repr(res["error"]))

    def test_internal_worker_subprocess_with_pass_fds(self):
        ws = _real_tempdir(self)
        shutil.copyfile(FIXTURES / "normal.out", ws / "normal.out")
        env = {
            "PATH": os.environ.get("PATH", ""),
            "PYTHONPATH": str(ROOT / "src"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONNOUSERSITE": "1",
        }
        with WorkspaceRoot.open(ws) as root:
            proc = subprocess.run(
                [sys.executable, "-B", "-m", "cp2kkit._agent_worker", "--root-fd", str(root.fd)],
                input=json.dumps({"tool": "cp2kkit_parse_output", "arguments": {"path": "normal.out"}}).encode("utf-8"),
                capture_output=True,
                pass_fds=(root.fd,),
                cwd="/",
                env=env,
                timeout=10,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace"))
        self.assertEqual(proc.stderr, b"")
        payload = json.loads(proc.stdout.decode("utf-8"))
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["project"], "demo")
        self.assertIn("cp2kkit_parse_output", TOOL_SPEC_BY_NAME)
