"""Protocol, framing, worker lifecycle, and optional-dependency tests for cp2kkit-mcp."""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from cp2kkit import __version__
from cp2kkit.agent import TOOL_CONTRACT_VERSION, TOOL_SPEC_BY_NAME
from cp2kkit.agent_workspace import WorkspaceRoot
from cp2kkit.errors import MissingDependency
from cp2kkit.mcp_server import (
    MAX_MCP_INPUT_BYTES,
    ToolWorkerRunner,
    create_mcp_server,
    main,
)

FIXTURES = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).resolve().parents[1]
HAS_MCP = importlib.util.find_spec("mcp") is not None


def _real_tempdir(testcase: unittest.TestCase) -> Path:
    temp = tempfile.TemporaryDirectory()
    testcase.addCleanup(temp.cleanup)
    return Path(temp.name).resolve()


def _clean_subprocess_env() -> dict[str, str]:
    return {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": str(ROOT / "src"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONNOUSERSITE": "1",
    }


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class McpMissingDependencyTests(unittest.TestCase):
    def test_version_works_without_mcp(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["--version"])
        self.assertEqual(code, 0)
        self.assertEqual(err.getvalue(), "")
        self.assertEqual(out.getvalue().strip(), f"cp2kkit-mcp {__version__} (tool-contract {TOOL_CONTRACT_VERSION})")

    def test_missing_workspace_flag_exits_2(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([])
        self.assertEqual(code, 2)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("--workspace", err.getvalue())

    def test_missing_mcp_dependency_exits_6_without_stdout(self):
        ws = _real_tempdir(self)
        out, err = io.StringIO(), io.StringIO()
        with patch("cp2kkit.mcp_server._load_mcp_sdk", side_effect=MissingDependency("cp2kkit[mcp] required")):
            with redirect_stdout(out), redirect_stderr(err):
                code = main(["--workspace", str(ws)])
        self.assertEqual(code, 6)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("cp2kkit[mcp]", err.getvalue())

    @unittest.skipIf(HAS_MCP, "Environment has optional mcp installed")
    def test_real_subprocess_without_mcp_exits_6(self):
        ws = _real_tempdir(self)
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "cp2kkit.mcp_server", "--workspace", str(ws)],
            capture_output=True,
            text=True,
            env=_clean_subprocess_env(),
            timeout=10,
        )
        self.assertEqual(proc.returncode, 6)
        self.assertEqual(proc.stdout, "")
        self.assertIn("cp2kkit[mcp]", proc.stderr)


@unittest.skipUnless(sys.platform == "linux" and HAS_MCP, "Requires Linux and optional cp2kkit[mcp]")
class McpProtocolAndLifecycleTests(unittest.TestCase):
    def _setup_workspace(self) -> tuple[Path, dict[str, str]]:
        ws = _real_tempdir(self)
        hashes = {}
        for name in ("normal.out", "truncated.out", "unconverged.out", "restart.out"):
            dst = ws / name
            shutil.copyfile(FIXTURES / name, dst)
            hashes[name] = hashlib.sha256(dst.read_bytes()).hexdigest()
        return ws, hashes

    def test_sdk_client_end_to_end_smoke_and_schema_validation(self):
        import anyio
        import jsonschema
        from mcp.client.session import ClientSession
        from mcp.client.stdio import StdioServerParameters, stdio_client
        from mcp.shared.exceptions import MCPError

        ws, before_hashes = self._setup_workspace()
        stderr_capture = tempfile.TemporaryFile(mode="w+", encoding="utf-8")
        self.addCleanup(stderr_capture.close)

        async def scenario():
            params = StdioServerParameters(
                command=sys.executable,
                args=["-B", "-m", "cp2kkit.mcp_server", "--workspace", str(ws)],
                env=_clean_subprocess_env(),
            )
            async with stdio_client(params, errlog=stderr_capture) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    init = await session.initialize()
                    self.assertEqual(init.protocol_version, "2025-11-25")
                    self.assertEqual(init.server_info.name, "cp2kkit")
                    self.assertEqual(init.server_info.version, __version__)

                    listed = await session.list_tools()
                    names = [t.name for t in listed.tools]
                    self.assertEqual(
                        names,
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
                        ],
                    )
                    schemas = {t.name: t.output_schema for t in listed.tools}
                    for tool in listed.tools:
                        self.assertIsNotNone(tool.input_schema)
                        self.assertIsNotNone(tool.output_schema)
                        self.assertIsNotNone(tool.annotations)
                        self.assertTrue(tool.annotations.read_only_hint)
                        self.assertFalse(tool.annotations.destructive_hint)

                    # 1. Discover
                    disc = await session.call_tool("cp2kkit_discover", {})
                    self.assertFalse(disc.is_error)
                    self.assertEqual(json.loads(disc.content[0].text), disc.structured_content)
                    jsonschema.validate(disc.structured_content, schemas["cp2kkit_discover"])
                    self.assertTrue(disc.structured_content["ok"])
                    self.assertEqual(
                        [p["name"] for p in disc.structured_content["data"]["projects"]],
                        ["demo", "failed", "optimization", "partial"],
                    )

                    # 2. Parse normal.out
                    parsed = await session.call_tool("cp2kkit_parse_output", {"path": "normal.out"})
                    self.assertFalse(parsed.is_error)
                    self.assertEqual(json.loads(parsed.content[0].text), parsed.structured_content)
                    jsonschema.validate(parsed.structured_content, schemas["cp2kkit_parse_output"])
                    self.assertEqual(parsed.structured_content["data"]["source"]["sha256"], before_hashes["normal.out"])

                    # 3. Assess truncated.out -> tool succeeds (is_error=False), status=not_passed
                    trunc = await session.call_tool("cp2kkit_assess_quality", {"path": "truncated.out"})
                    self.assertFalse(trunc.is_error)
                    self.assertEqual(json.loads(trunc.content[0].text), trunc.structured_content)
                    jsonschema.validate(trunc.structured_content, schemas["cp2kkit_assess_quality"])
                    self.assertEqual(trunc.structured_content["data"]["status"], "not_passed")

                    # 4. Assess normal.out -> passed
                    ok_q = await session.call_tool("cp2kkit_assess_quality", {"path": "normal.out"})
                    self.assertFalse(ok_q.is_error)
                    self.assertEqual(ok_q.structured_content["data"]["status"], "passed")

                    # 5. Tool execution error (path_denied) -> is_error=True + valid error schema
                    denied = await session.call_tool("cp2kkit_parse_output", {"path": "../outside.out"})
                    self.assertTrue(denied.is_error)
                    self.assertEqual(json.loads(denied.content[0].text), denied.structured_content)
                    jsonschema.validate(denied.structured_content, schemas["cp2kkit_parse_output"])
                    self.assertFalse(denied.structured_content["ok"])
                    self.assertEqual(denied.structured_content["error"]["code"], "path_denied")

                    # 6. Unknown tool -> JSON-RPC protocol error, not CallToolResult
                    with self.assertRaises(MCPError) as cm:
                        await session.call_tool("no_such_tool", {})
                    self.assertEqual(cm.exception.code, -32602)

        anyio.run(scenario)
        stderr_capture.seek(0)
        self.assertEqual(stderr_capture.read(), "")
        for name, digest in before_hashes.items():
            self.assertEqual(hashlib.sha256((ws / name).read_bytes()).hexdigest(), digest)
        self.assertEqual(list(ws.rglob("*.pyc")), [])

    def test_raw_pipe_wire_protocol_and_error_layers(self):
        ws, _ = self._setup_workspace()
        proc = subprocess.Popen(
            [sys.executable, "-B", "-m", "cp2kkit.mcp_server", "--workspace", str(ws)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=_clean_subprocess_env(),
        )
        assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None

        def send_msg(obj):
            proc.stdin.write((json.dumps(obj) + "\n").encode("utf-8"))
            proc.stdin.flush()

        def recv_msg():
            raw_line = proc.stdout.readline()
            self.assertTrue(raw_line, "Server closed stdout unexpectedly")
            obj = json.loads(raw_line.decode("utf-8"))
            self.assertEqual(obj.get("jsonrpc"), "2.0")
            return obj

        try:
            send_msg({
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "raw-pipe-test", "version": "0.0.1"},
                },
            })
            r1 = recv_msg()
            self.assertEqual(r1["id"], 1)
            self.assertEqual(r1["result"]["protocolVersion"], "2025-11-25")

            send_msg({"jsonrpc": "2.0", "method": "notifications/initialized"})

            send_msg({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
            r2 = recv_msg()
            self.assertEqual(r2["id"], 2)
            self.assertEqual(len(r2["result"]["tools"]), 12)

            send_msg({
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "cp2kkit_assess_quality", "arguments": {"path": "unconverged.out"}},
            })
            r3 = recv_msg()["result"]
            self.assertFalse(r3["isError"])
            self.assertEqual(r3["structuredContent"]["data"]["segments"][0]["status"], "failed")
            self.assertEqual(r3["structuredContent"]["data"]["segments"][0]["final_energy"]["value"], 0.0)

            send_msg({
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "cp2kkit_parse_output", "arguments": {"path": "missing.out"}},
            })
            r4 = recv_msg()["result"]
            self.assertTrue(r4["isError"])
            self.assertEqual(r4["structuredContent"]["error"]["code"], "not_found")

            # Unknown tool and bad outer params are JSON-RPC protocol errors
            send_msg({
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "unknown_tool", "arguments": {}},
            })
            r5 = recv_msg()
            self.assertIn("error", r5)
            self.assertEqual(r5["error"]["code"], -32602)

            send_msg({"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"wrong_key": 123}})
            r6 = recv_msg()
            self.assertIn("error", r6)
            self.assertEqual(r6["error"]["code"], -32602)
        finally:
            proc.stdin.close()

        remaining_out = proc.stdout.read()
        err_bytes = proc.stderr.read()
        proc.stdout.close()
        proc.stderr.close()
        proc.wait(timeout=10)
        self.assertEqual(proc.returncode, 0, err_bytes.decode("utf-8", errors="replace"))
        self.assertEqual(remaining_out, b"")
        self.assertNotIn(str(ws), err_bytes.decode("utf-8", errors="replace"))

    def test_oversized_and_non_utf8_incoming_frames_close_cleanly(self):
        ws, _ = self._setup_workspace()
        oversized = (b'{"jsonrpc":"2.0","id":1,"method":"ping","params":{"x":"'
                     + b"a" * (MAX_MCP_INPUT_BYTES + 128) + b'"}}\n')
        for label, payload, expected_stderr in (
            ("oversized", oversized, "incoming frame exceeded byte limit"),
            ("bad_utf8", b'{"jsonrpc":"2.0"}\xff\n', "incoming frame is not valid UTF-8"),
        ):
            with self.subTest(case=label):
                proc = subprocess.Popen(
                    [sys.executable, "-B", "-m", "cp2kkit.mcp_server", "--workspace", str(ws)],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=_clean_subprocess_env(),
                )
                out_bytes, err_bytes = proc.communicate(payload, timeout=10)
                self.assertEqual(proc.returncode, 0)
                self.assertEqual(out_bytes, b"")
                self.assertIn(expected_stderr, err_bytes.decode("utf-8"))
                self.assertNotIn(str(ws), err_bytes.decode("utf-8"))

    def test_worker_timeout_busy_cancel_fault_and_reap(self):
        import anyio

        ws, _ = self._setup_workspace()
        helper_dir = _real_tempdir(self)
        pid_file = helper_dir / "worker.pid"
        slow_script = helper_dir / "slow_worker.py"
        slow_script.write_text(
            "import os, sys, time\n"
            f"open({str(pid_file)!r}, 'w', encoding='utf-8').write(str(os.getpid()))\n"
            "sys.stdin.buffer.read()\n"
            "time.sleep(30)\n",
            encoding="utf-8",
        )
        big_script = helper_dir / "big_worker.py"
        big_script.write_text(
            "import sys\n"
            "sys.stdin.buffer.read()\n"
            "sys.stdout.buffer.write(b'x' * 5000)\n"
            "sys.stdout.buffer.flush()\n",
            encoding="utf-8",
        )
        crash_script = helper_dir / "crash_worker.py"
        crash_script.write_text(
            "import sys\n"
            "sys.stderr.write('PRIVATE_CRASH_DETAIL\\n' * 8000)\n"
            "sys.stderr.flush()\n"
            "sys.exit(1)\n",
            encoding="utf-8",
        )

        async def scenario():
            with WorkspaceRoot.open(ws) as root:
                # 1. Timeout + concurrent busy + reap + recovery
                slow_runner = ToolWorkerRunner(
                    root,
                    anyio_mod=anyio,
                    timeout_seconds=0.35,
                    worker_command=[sys.executable, "-B", str(slow_script)],
                )
                results: dict[str, dict] = {}

                async def run_first():
                    results["first"] = await slow_runner.call("cp2kkit_discover", {})

                async def run_second():
                    await anyio.sleep(0.08)
                    results["second"] = await slow_runner.call("cp2kkit_discover", {})

                async with anyio.create_task_group() as tg:
                    tg.start_soon(run_first)
                    tg.start_soon(run_second)

                self.assertFalse(results["second"]["ok"])
                self.assertEqual(results["second"]["error"]["code"], "busy")
                self.assertFalse(results["first"]["ok"])
                self.assertEqual(results["first"]["error"]["code"], "timeout")
                timed_out_pid = int(pid_file.read_text(encoding="utf-8"))
                self.assertFalse(_pid_alive(timed_out_pid))

                # 2. Cancellation reaps worker and leaves runner unblocked
                pid_file.unlink()
                cancel_runner = ToolWorkerRunner(
                    root,
                    anyio_mod=anyio,
                    timeout_seconds=10.0,
                    worker_command=[sys.executable, "-B", str(slow_script)],
                )

                async def run_and_cancel():
                    with anyio.move_on_after(0.2):
                        await cancel_runner.call("cp2kkit_discover", {})

                await run_and_cancel()
                if pid_file.exists():
                    cancelled_pid = int(pid_file.read_text(encoding="utf-8"))
                    self.assertFalse(_pid_alive(cancelled_pid))

                # 3. Output byte budget enforcement
                big_runner = ToolWorkerRunner(
                    root,
                    anyio_mod=anyio,
                    timeout_seconds=5.0,
                    max_output_bytes=1024,
                    worker_command=[sys.executable, "-B", str(big_script)],
                )
                over = await big_runner.call("cp2kkit_discover", {})
                self.assertFalse(over["ok"])
                self.assertEqual(over["error"]["code"], "limit_exceeded")
                self.assertEqual(over["error"]["details"]["limit"], "max_mcp_output_bytes")

                # 4. Worker crash raises RuntimeError (mapped to protocol INTERNAL_ERROR by Server)
                crash_runner = ToolWorkerRunner(
                    root,
                    anyio_mod=anyio,
                    timeout_seconds=5.0,
                    worker_command=[sys.executable, "-B", str(crash_script)],
                )
                with self.assertRaises(RuntimeError):
                    await crash_runner.call("cp2kkit_discover", {})

                # 5. Real worker succeeds cleanly afterward
                real_runner = ToolWorkerRunner(root, anyio_mod=anyio, timeout_seconds=5.0)
                ok = await real_runner.call("cp2kkit_parse_output", {"path": "normal.out"})
                self.assertTrue(ok["ok"])
                self.assertEqual(ok["data"]["project"], "demo")

                # 6. Server factory builds cleanly (read-only vs allow_publish)
                server, _ = create_mcp_server(root)
                self.assertEqual(server.name, "cp2kkit")
                self.assertEqual(len(TOOL_SPEC_BY_NAME), 13)

        anyio.run(scenario)

    def test_sdk_client_agent2_readonly_and_allow_publish_end_to_end(self):
        import anyio
        import jsonschema
        from mcp.client.session import ClientSession
        from mcp.client.stdio import StdioServerParameters, stdio_client
        from tests.test_agent2 import _make_cp2k_data_dir, _sample_cp2k_cube, _sample_vibration_output

        ws = _real_tempdir(self)
        data_parent = _real_tempdir(self)
        data_dir = _make_cp2k_data_dir(data_parent)
        shutil.copyfile(ROOT / "examples/vibration-contract/water.xyz", ws / "water.xyz")
        water_sha = hashlib.sha256((ws / "water.xyz").read_bytes()).hexdigest()
        (ws / "vib.out").write_text(_sample_vibration_output(), encoding="utf-8")
        (ws / "density.cube").write_text(_sample_cp2k_cube(), encoding="utf-8")
        real_dir = FIXTURES / "cp2k-2026.2-real"
        for name in (
            "water_pop_rks.out",
            "water_vib_ir.out",
            "water_sp_passed.out",
            "h2o_sccs-k1-1.pdos",
            "h2o_sccs-k2-1.pdos",
            "si2_eb.bs",
            "slab_wf_dip-v_hartree.cube",
            "slab_wf_dip.out",
        ):
            shutil.copyfile(real_dir / name, ws / name)
        out_dir = ws / "runs"
        out_dir.mkdir()

        ro_stderr = tempfile.TemporaryFile(mode="w+", encoding="utf-8")
        rw_stderr = tempfile.TemporaryFile(mode="w+", encoding="utf-8")
        self.addCleanup(ro_stderr.close)
        self.addCleanup(rw_stderr.close)

        async def scenario():
            # 1. Default read-only mode: AGENT-2 read tools succeed and publish returns write_disabled
            ro_params = StdioServerParameters(
                command=sys.executable,
                args=["-B", "-m", "cp2kkit.mcp_server", "--workspace", str(ws)],
                env=_clean_subprocess_env(),
            )
            async with stdio_client(ro_params, errlog=ro_stderr) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    listed = await session.list_tools()
                    schemas = {t.name: t.output_schema for t in listed.tools}
                    self.assertNotIn("cp2kkit_publish_input", schemas)

                    struct_res = await session.call_tool("cp2kkit_inspect_structure", {"path": "water.xyz"})
                    self.assertFalse(struct_res.is_error)
                    jsonschema.validate(struct_res.structured_content, schemas["cp2kkit_inspect_structure"])
                    self.assertEqual(struct_res.structured_content["data"]["atom_count"], 3)

                    vib_res = await session.call_tool("cp2kkit_parse_vibration", {"path": "vib.out"})
                    self.assertFalse(vib_res.is_error)
                    jsonschema.validate(vib_res.structured_content, schemas["cp2kkit_parse_vibration"])
                    self.assertEqual(vib_res.structured_content["data"]["counts"]["observed"], 3)

                    cube_res = await session.call_tool("cp2kkit_check_cube", {"path": "density.cube"})
                    self.assertFalse(cube_res.is_error)
                    jsonschema.validate(cube_res.structured_content, schemas["cp2kkit_check_cube"])
                    self.assertEqual(cube_res.structured_content["data"]["shape"], [2, 2, 2])

                    pop_res = await session.call_tool("cp2kkit_parse_populations", {"path": "water_pop_rks.out"})
                    self.assertFalse(pop_res.is_error)
                    jsonschema.validate(pop_res.structured_content, schemas["cp2kkit_parse_populations"])
                    self.assertTrue(pop_res.structured_content["data"]["all_complete"])

                    thermo_res = await session.call_tool(
                        "cp2kkit_compute_thermochemistry",
                        {
                            "vibration_path": "water_vib_ir.out",
                            "geometry_path": "water.xyz",
                            "energy_path": "water_sp_passed.out",
                            "frame": 0,
                            "multiplicity": 1,
                            "confirm_reference": True,
                            "element_masses": {"O": 15.994915, "H": 1.007825},
                            "symmetry_number": 2,
                            "low_frequency": "grimme",
                        },
                    )
                    self.assertFalse(thermo_res.is_error)
                    jsonschema.validate(thermo_res.structured_content, schemas["cp2kkit_compute_thermochemistry"])
                    self.assertEqual(thermo_res.structured_content["data"]["backend"], "builtin")

                    dos_res = await session.call_tool(
                        "cp2kkit_analyze_dos",
                        {"paths": ["h2o_sccs-k1-1.pdos", "h2o_sccs-k2-1.pdos"]},
                    )
                    self.assertFalse(dos_res.is_error)
                    jsonschema.validate(dos_res.structured_content, schemas["cp2kkit_analyze_dos"])
                    self.assertEqual(dos_res.structured_content["data"]["source_mode"], "pdos_discrete")

                    band_res = await session.call_tool(
                        "cp2kkit_analyze_band_structure",
                        {"path": "si2_eb.bs"},
                    )
                    self.assertFalse(band_res.is_error)
                    jsonschema.validate(band_res.structured_content, schemas["cp2kkit_analyze_band_structure"])
                    self.assertEqual(band_res.structured_content["data"]["gap_type"], "indirect")

                    wf_res = await session.call_tool(
                        "cp2kkit_compute_work_function",
                        {
                            "cube_path": "slab_wf_dip-v_hartree.cube",
                            "output_path": "slab_wf_dip.out",
                            "dipole_correction": True,
                        },
                    )
                    self.assertFalse(wf_res.is_error)
                    jsonschema.validate(wf_res.structured_content, schemas["cp2kkit_compute_work_function"])
                    self.assertEqual(wf_res.structured_content["data"]["mode"], "dipole_corrected_dual_plateau")

                    preview_res = await session.call_tool(
                        "cp2kkit_preview_input",
                        {
                            "structure_path": "water.xyz",
                            "output_path": "runs/water.inp",
                            "settings": {"periodic": "NONE", "run_type": "ENERGY"},
                        },
                    )
                    self.assertFalse(preview_res.is_error)
                    jsonschema.validate(preview_res.structured_content, schemas["cp2kkit_preview_input"])
                    self.assertFalse(preview_res.structured_content["data"]["data_dir_configured"])
                    self.assertFalse((ws / "runs/water.inp").exists())

                    blocked = await session.call_tool(
                        "cp2kkit_publish_input",
                        {
                            "structure_path": "water.xyz",
                            "output_path": "runs/water.inp",
                            "settings": {"periodic": "NONE", "run_type": "ENERGY"},
                        },
                    )
                    self.assertTrue(blocked.is_error)
                    self.assertEqual(blocked.structured_content["error"]["code"], "write_disabled")
                    self.assertFalse((ws / "runs/water.inp").exists())

            # 2. Opt-in --allow-publish with pinned --cp2k-data-dir
            rw_params = StdioServerParameters(
                command=sys.executable,
                args=[
                    "-B",
                    "-m",
                    "cp2kkit.mcp_server",
                    "--workspace",
                    str(ws),
                    "--cp2k-data-dir",
                    str(data_dir),
                    "--allow-publish",
                ],
                env=_clean_subprocess_env(),
            )
            async with stdio_client(rw_params, errlog=rw_stderr) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    listed = await session.list_tools()
                    schemas = {t.name: t.output_schema for t in listed.tools}
                    self.assertEqual(len(listed.tools), 13)
                    pub_tool = next(t for t in listed.tools if t.name == "cp2kkit_publish_input")
                    self.assertFalse(pub_tool.annotations.read_only_hint)
                    self.assertFalse(pub_tool.annotations.destructive_hint)

                    preview = await session.call_tool(
                        "cp2kkit_preview_input",
                        {
                            "structure_path": "water.xyz",
                            "output_path": "runs/water.inp",
                            "settings": {"periodic": "NONE", "run_type": "ENERGY", "write_json": True},
                        },
                    )
                    self.assertFalse(preview.is_error)
                    jsonschema.validate(preview.structured_content, schemas["cp2kkit_preview_input"])
                    self.assertTrue(preview.structured_content["data"]["data_dir_configured"])
                    self.assertNotIn(str(data_dir), preview.content[0].text)

                    published = await session.call_tool(
                        "cp2kkit_publish_input",
                        {
                            "structure_path": "water.xyz",
                            "output_path": "runs/water.inp",
                            "expected_source_sha256": water_sha,
                            "settings": {"periodic": "NONE", "run_type": "ENERGY", "write_json": True},
                        },
                    )
                    self.assertFalse(published.is_error)
                    jsonschema.validate(published.structured_content, schemas["cp2kkit_publish_input"])
                    self.assertEqual(
                        [item["path"] for item in published.structured_content["data"]["published_files"]],
                        ["runs/water.inp", "runs/water.inp.json"],
                    )
                    self.assertNotIn(str(data_dir), published.content[0].text)
                    self.assertNotIn(str(ws), published.content[0].text)
                    self.assertTrue((ws / "runs/water.inp").is_file())
                    sidecar_text = (ws / "runs/water.inp.json").read_text(encoding="utf-8")
                    self.assertNotIn(str(data_dir), sidecar_text)
                    self.assertNotIn(str(ws), sidecar_text)

                    # Exclusive target refusal on duplicate call
                    dup = await session.call_tool(
                        "cp2kkit_publish_input",
                        {
                            "structure_path": "water.xyz",
                            "output_path": "runs/water.inp",
                            "settings": {"periodic": "NONE", "run_type": "ENERGY"},
                        },
                    )
                    self.assertTrue(dup.is_error)
                    jsonschema.validate(dup.structured_content, schemas["cp2kkit_publish_input"])
                    self.assertEqual(dup.structured_content["error"]["code"], "output_exists")

        anyio.run(scenario)
        ro_stderr.seek(0)
        rw_stderr.seek(0)
        self.assertEqual(ro_stderr.read(), "")
        self.assertEqual(rw_stderr.read(), "")
