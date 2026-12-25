"""Linux read-only workspace boundary, resource budget, and mutation tests."""

from __future__ import annotations

import hashlib
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cp2kkit.agent_workspace import (
    MAX_DISCOVER_CANDIDATES,
    MAX_DISCOVER_ENTRIES,
    MAX_DISCOVER_TOTAL_BYTES,
    MAX_FILE_BYTES,
    MAX_FILE_LINES,
    MAX_LINE_BYTES,
    MAX_PATH_BYTES,
    AgentToolError,
    WorkspaceConfigError,
    WorkspaceRoot,
    ensure_supported_platform,
    validate_relative_path,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _real_tempdir(testcase: unittest.TestCase) -> Path:
    temp = tempfile.TemporaryDirectory()
    testcase.addCleanup(temp.cleanup)
    return Path(temp.name).resolve()


def _tree_snapshot(root: Path) -> dict[str, bytes]:
    result = {}
    for path in sorted(root.rglob("*")):
        if path.is_file() and not path.is_symlink():
            result[path.relative_to(root).as_posix()] = path.read_bytes()
    return result


@unittest.skipUnless(sys.platform == "linux", "AGENT-1 workspace boundary targets Linux")
class AgentWorkspaceTests(unittest.TestCase):
    def test_platform_guard_refuses_non_linux_without_fallback(self):
        with patch("cp2kkit.agent_workspace.sys.platform", "darwin"):
            with self.assertRaises(WorkspaceConfigError):
                ensure_supported_platform()

    def test_root_validation_rejects_relative_root_and_symlinks(self):
        base = _real_tempdir(self)
        real_ws = base / "real"
        real_ws.mkdir()
        link_ws = base / "link"
        link_ws.symlink_to(real_ws)
        nested = link_ws / "sub"
        real_sub = real_ws / "sub"
        real_sub.mkdir()
        regular = base / "file.out"
        regular.write_text("x\n", encoding="utf-8")

        for bad in ("", "relative/path", "/", "//", f"{real_ws}//", "/tmp/../tmp", "/tmp/./a", str(link_ws), str(nested), str(regular)):
            with self.subTest(bad=bad):
                with self.assertRaises(WorkspaceConfigError):
                    WorkspaceRoot.open(bad)

    def test_relative_path_validation_errors(self):
        for denied in ("/etc/passwd", "../secret.out", "a/../b.out", "file:///etc/passwd", "C:/a.out"):
            with self.subTest(denied=denied):
                with self.assertRaises(AgentToolError) as cm:
                    validate_relative_path(denied, field="path", allow_dot=False)
                self.assertEqual(cm.exception.code, "path_denied")
                self.assertEqual(cm.exception.details, {"field": "path"})

        for invalid in ("", ".", "./a.out", "a//b.out", "a/b/", "a\\b.out", "a\x00b.out", "a\nb.out", 123, None, True):
            with self.subTest(invalid=invalid):
                with self.assertRaises(AgentToolError) as cm:
                    validate_relative_path(invalid, field="path", allow_dot=False)
                self.assertEqual(cm.exception.code, "invalid_argument")

        self.assertEqual(validate_relative_path(".", field="directory", allow_dot=True), (".", ()))

        at_limit = "a" * (MAX_PATH_BYTES - 4) + ".out"
        self.assertEqual(validate_relative_path(at_limit, field="path")[0], at_limit)
        over_limit = "a" * (MAX_PATH_BYTES - 3) + ".out"
        with self.assertRaises(AgentToolError) as cm:
            validate_relative_path(over_limit, field="path")
        self.assertEqual(cm.exception.code, "limit_exceeded")
        self.assertEqual(cm.exception.details["limit"], "max_path_bytes")

    def test_symlink_fifo_hardlink_and_sentinel_protection(self):
        outer = _real_tempdir(self)
        sentinel_secret = "OUTER_SENTINEL_DO_NOT_LEAK_9481"
        sentinel = outer / "sentinel.out"
        sentinel.write_text(f"CP2K| version string: {sentinel_secret}\n", encoding="utf-8")

        ws = outer / "workspace"
        ws.mkdir()
        normal_bytes = (FIXTURES / "normal.out").read_bytes()
        (ws / "ok.out").write_bytes(normal_bytes)
        (ws / "in_link.out").symlink_to(ws / "ok.out")
        (ws / "out_link.out").symlink_to(sentinel)
        (ws / "dangling.out").symlink_to(ws / "missing.out")
        sub = ws / "sub"
        sub.mkdir()
        (sub / "ok.out").write_bytes(normal_bytes)
        (ws / "dir_link").symlink_to(sub)
        (ws / "dir.out").mkdir()
        os.mkfifo(ws / "pipe.out")
        os.link(ws / "ok.out", ws / "hardlink.out")

        before = _tree_snapshot(ws)
        with WorkspaceRoot.open(ws) as root:
            for denied in ("in_link.out", "out_link.out", "dangling.out", "dir_link/ok.out",
                           "pipe.out", "hardlink.out", "ok.out", "../sentinel.out", str(sentinel)):
                with self.subTest(denied=denied):
                    with self.assertRaises(AgentToolError) as cm:
                        root.read_output_file(denied)
                    self.assertEqual(cm.exception.code, "path_denied")
                    self.assertNotIn(sentinel_secret, cm.exception.message)
                    self.assertNotIn(str(outer), cm.exception.message)
                    self.assertNotIn(str(outer), repr(cm.exception.details))

            # Directory passed to file reader -> invalid_argument
            with self.assertRaises(AgentToolError) as cm:
                root.read_output_file("dir.out")
            self.assertEqual(cm.exception.code, "invalid_argument")

            # File passed to directory scanner -> invalid_argument
            with self.assertRaises(AgentToolError) as cm:
                root.scan_output_directory("sub/ok.out")
            self.assertEqual(cm.exception.code, "invalid_argument")

            # Symlink directory passed to scanner -> path_denied
            with self.assertRaises(AgentToolError) as cm:
                root.scan_output_directory("dir_link")
            self.assertEqual(cm.exception.code, "path_denied")

            # Scanning a directory containing symlink/FIFO/hardlink .out fails closed
            with self.assertRaises(AgentToolError) as cm:
                root.scan_output_directory(".")
            self.assertEqual(cm.exception.code, "path_denied")

            # Clean subdirectory succeeds and hashes exact bytes
            rel_dir, snaps = root.scan_output_directory("sub")
            self.assertEqual(rel_dir, "sub")
            self.assertEqual(len(snaps), 1)
            self.assertEqual(snaps[0].path, "sub/ok.out")
            self.assertEqual(snaps[0].provenance["sha256"], hashlib.sha256(normal_bytes).hexdigest())
            self.assertEqual(snaps[0].provenance["size_bytes"], len(normal_bytes))

        self.assertEqual(_tree_snapshot(ws), before)

    def test_source_changed_on_append_and_replacement(self):
        ws = _real_tempdir(self)
        target = ws / "run.out"
        content = (FIXTURES / "normal.out").read_text(encoding="utf-8")
        target.write_text(content, encoding="utf-8")

        def append_hook(_dir_fd, _fd, _name):
            with target.open("a", encoding="utf-8") as handle:
                handle.write("# appended during read\n")

        def replace_hook(_dir_fd, _fd, _name):
            replacement = ws / "replacement.tmp"
            replacement.write_text(content, encoding="utf-8")
            os.replace(replacement, target)

        with WorkspaceRoot.open(ws) as root:
            with self.assertRaises(AgentToolError) as cm:
                root.read_output_file("run.out", _after_open_hook=append_hook)
            self.assertEqual(cm.exception.code, "source_changed")
            self.assertEqual(cm.exception.details, {"path": "run.out"})

            target.write_text(content, encoding="utf-8")
            with self.assertRaises(AgentToolError) as cm:
                root.read_output_file("run.out", _after_open_hook=replace_hook)
            self.assertEqual(cm.exception.code, "source_changed")
            self.assertEqual(cm.exception.details, {"path": "run.out"})

    def test_file_and_line_budgets_at_and_above_limit(self):
        ws = _real_tempdir(self)
        with WorkspaceRoot.open(ws) as root:
            # Line byte boundary
            ok_line = ws / "line_ok.out"
            ok_line.write_bytes(b"CP2K| " + b"a" * (MAX_LINE_BYTES - 6) + b"\n")
            snap = root.read_output_file("line_ok.out")
            self.assertEqual(snap.raw_size, MAX_LINE_BYTES + 1)

            bad_line = ws / "line_bad.out"
            bad_line.write_bytes(b"CP2K| " + b"a" * (MAX_LINE_BYTES - 5) + b"\n")
            with self.assertRaises(AgentToolError) as cm:
                root.read_output_file("line_bad.out")
            self.assertEqual(cm.exception.code, "limit_exceeded")
            self.assertEqual(cm.exception.details["limit"], "max_line_bytes")

            # Line count boundary (use patched smaller budget to test both sides quickly)
            with patch("cp2kkit.agent_workspace.MAX_FILE_LINES", 5):
                lines_ok = ws / "lines_ok.out"
                lines_ok.write_text("CP2K|\n" * 5, encoding="utf-8")
                self.assertEqual(len(root.read_output_file("lines_ok.out").text.splitlines()), 5)
                lines_bad = ws / "lines_bad.out"
                lines_bad.write_text("CP2K|\n" * 6, encoding="utf-8")
                with self.assertRaises(AgentToolError) as cm:
                    root.read_output_file("lines_bad.out")
                self.assertEqual(cm.exception.code, "limit_exceeded")
                self.assertEqual(cm.exception.details["limit"], "max_file_lines")

            # File byte boundary (patched for fast exact boundary test; real constant checked too)
            self.assertEqual(MAX_FILE_BYTES, 8 * 1024 * 1024)
            self.assertEqual(MAX_FILE_LINES, 100_000)
            with patch("cp2kkit.agent_workspace.MAX_FILE_BYTES", 64):
                exact = ws / "bytes_ok.out"
                exact.write_bytes(b"CP2K|" + b" " * 59)
                self.assertEqual(root.read_output_file("bytes_ok.out").raw_size, 64)
                over = ws / "bytes_bad.out"
                over.write_bytes(b"CP2K|" + b" " * 60)
                with self.assertRaises(AgentToolError) as cm:
                    root.read_output_file("bytes_bad.out")
                self.assertEqual(cm.exception.code, "limit_exceeded")
                self.assertEqual(cm.exception.details["limit"], "max_file_bytes")

    def test_discovery_entry_candidate_and_total_byte_budgets(self):
        ws = _real_tempdir(self)
        with WorkspaceRoot.open(ws) as root:
            # Entry limit
            d_entries = ws / "entries"
            d_entries.mkdir()
            for i in range(MAX_DISCOVER_ENTRIES + 1):
                (d_entries / f"f{i:03d}.txt").write_text("x", encoding="utf-8")
            with self.assertRaises(AgentToolError) as cm:
                root.scan_output_directory("entries")
            self.assertEqual(cm.exception.code, "limit_exceeded")
            self.assertEqual(cm.exception.details["limit"], "max_discover_entries")

            # Candidate limit
            d_cands = ws / "cands"
            d_cands.mkdir()
            for i in range(MAX_DISCOVER_CANDIDATES + 1):
                (d_cands / f"c{i:03d}.out").write_text("not cp2k\n", encoding="utf-8")
            with self.assertRaises(AgentToolError) as cm:
                root.scan_output_directory("cands")
            self.assertEqual(cm.exception.code, "limit_exceeded")
            self.assertEqual(cm.exception.details["limit"], "max_discover_candidates")

            # Cumulative bytes limit
            self.assertEqual(MAX_DISCOVER_TOTAL_BYTES, 32 * 1024 * 1024)
            d_bytes = ws / "totbytes"
            d_bytes.mkdir()
            (d_bytes / "a.out").write_bytes(b"CP2K|\n" + b"a" * 54)
            (d_bytes / "b.out").write_bytes(b"CP2K|\n" + b"b" * 54)
            with patch("cp2kkit.agent_workspace.MAX_DISCOVER_TOTAL_BYTES", 100):
                with self.assertRaises(AgentToolError) as cm:
                    root.scan_output_directory("totbytes")
                self.assertEqual(cm.exception.code, "limit_exceeded")
                self.assertEqual(cm.exception.details["limit"], "max_discover_total_bytes")

    def test_cross_device_mount_is_denied(self):
        ws = _real_tempdir(self)
        (ws / "run.out").write_bytes((FIXTURES / "normal.out").read_bytes())
        with WorkspaceRoot.open(ws) as root:
            real_lstat = os.lstat

            def fake_lstat(path, *, dir_fd=None):
                st = real_lstat(path, dir_fd=dir_fd)
                return os.stat_result((
                    st.st_mode, st.st_ino, st.st_dev + 1, st.st_nlink,
                    st.st_uid, st.st_gid, st.st_size, st.st_atime, st.st_mtime, st.st_ctime,
                ))

            with patch("cp2kkit.agent_workspace.os.lstat", side_effect=fake_lstat):
                with self.assertRaises(AgentToolError) as cm:
                    root.read_output_file("run.out")
                self.assertEqual(cm.exception.code, "path_denied")

    def test_permission_error_maps_to_io_error_without_os_path_leak(self):
        if os.geteuid() == 0:
            self.skipTest("Root bypasses chmod 000 permission checks")
        ws = _real_tempdir(self)
        secret_file = ws / "unreadable.out"
        secret_file.write_text("CP2K|\n", encoding="utf-8")
        secret_file.chmod(0)
        self.addCleanup(lambda: secret_file.chmod(stat.S_IRUSR | stat.S_IWUSR))
        with WorkspaceRoot.open(ws) as root:
            with self.assertRaises(AgentToolError) as cm:
                root.read_output_file("unreadable.out")
            self.assertEqual(cm.exception.code, "io_error")
            self.assertNotIn(str(ws), cm.exception.message)
