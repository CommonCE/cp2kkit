"""Read-only Linux workspace boundary and resource budgets for Agent tools."""

from __future__ import annotations

import errno
import os
import re
import stat
import sys
from contextlib import suppress
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Callable

from .discovery import OUTPUT_SUFFIXES
from .errors import KitError, ParseError
from .io import decode_utf8_with_provenance

MAX_PATH_BYTES = 1024
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_FILE_LINES = 100_000
MAX_LINE_BYTES = 16 * 1024
MAX_DISCOVER_ENTRIES = 256
MAX_DISCOVER_CANDIDATES = 64
MAX_DISCOVER_TOTAL_BYTES = 32 * 1024 * 1024
_READ_CHUNK_BYTES = 64 * 1024

_URI_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:")


class WorkspaceConfigError(KitError):
    """Startup configuration or platform precondition error (never falls back)."""


class AgentToolError(Exception):
    """Structured, redacted tool-layer error mapped to MCP CallToolResult(isError=True)."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = {} if details is None else dict(details)


@dataclass(frozen=True)
class FileSnapshot:
    path: str
    text: str
    provenance: dict[str, Any]
    raw_size: int


def ensure_supported_platform() -> None:
    """Require Linux local dir_fd + O_NOFOLLOW primitives; refuse unsafe fallbacks."""
    if sys.platform != "linux":
        raise WorkspaceConfigError("cp2kkit-mcp requires Linux dir_fd and O_NOFOLLOW support")
    required_flags = ("O_NOFOLLOW", "O_DIRECTORY", "O_NONBLOCK", "O_CLOEXEC")
    if any(not hasattr(os, flag) for flag in required_flags):
        raise WorkspaceConfigError("Required POSIX open flags are unavailable on this platform")
    if os.open not in os.supports_dir_fd or os.stat not in os.supports_dir_fd or os.scandir not in os.supports_fd:
        raise WorkspaceConfigError("Required dir_fd filesystem primitives are unavailable on this platform")


def _has_control_or_surrogate(value: str) -> bool:
    for ch in value:
        code = ord(ch)
        if code < 0x20 or code == 0x7F or 0xD800 <= code <= 0xDFFF:
            return True
    return False


def _validate_workspace_root_path(raw: str | os.PathLike[str]) -> tuple[str, ...]:
    if not isinstance(raw, (str, os.PathLike)):
        raise WorkspaceConfigError("Workspace root must be an absolute filesystem path")
    text = os.fspath(raw)
    if not isinstance(text, str) or not text:
        raise WorkspaceConfigError("Workspace root must be a non-empty absolute path")
    if _has_control_or_surrogate(text) or "\\" in text:
        raise WorkspaceConfigError("Workspace root contains disallowed characters")
    if not text.startswith("/"):
        raise WorkspaceConfigError("Workspace root must be an absolute POSIX path")
    stripped = text[:-1] if len(text) > 1 and text.endswith("/") else text
    if stripped == "/":
        raise WorkspaceConfigError("Refusing filesystem root '/' as workspace")
    parts = tuple(stripped[1:].split("/"))
    if any(part in {"", ".", ".."} for part in parts):
        raise WorkspaceConfigError("Workspace root must be a canonical path without '.', '..', or empty segments")
    return parts


class WorkspaceRoot:
    """Pinned read-only workspace directory descriptor (same-device, no symlinks)."""

    def __init__(self, fd: int, *, dev: int, ino: int, close_fd: bool = True):
        self._fd: int | None = fd
        self.dev = dev
        self.ino = ino
        self._close_fd = close_fd

    @classmethod
    def open(cls, path: str | os.PathLike[str]) -> "WorkspaceRoot":
        ensure_supported_platform()
        parts = _validate_workspace_root_path(path)
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
        try:
            current_fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        except OSError as exc:
            raise WorkspaceConfigError("Cannot open filesystem root to validate workspace") from exc
        try:
            for part in parts:
                try:
                    next_fd = os.open(part, flags, dir_fd=current_fd)
                except OSError as exc:
                    if exc.errno == errno.ELOOP:
                        raise WorkspaceConfigError("Workspace root and ancestor paths must not contain symlinks") from exc
                    if exc.errno == errno.ENOTDIR:
                        raise WorkspaceConfigError("Workspace root path component is not a directory") from exc
                    if exc.errno == errno.ENOENT:
                        raise WorkspaceConfigError("Workspace root directory does not exist") from exc
                    raise WorkspaceConfigError("Cannot open workspace root directory") from exc
                os.close(current_fd)
                current_fd = next_fd
            st = os.fstat(current_fd)
            if not stat.S_ISDIR(st.st_mode):
                raise WorkspaceConfigError("Workspace root must be a directory")
            return cls(current_fd, dev=st.st_dev, ino=st.st_ino, close_fd=True)
        except BaseException:
            with suppress(OSError):
                os.close(current_fd)
            raise

    @classmethod
    def from_fd(cls, fd: int, *, close_fd: bool = True) -> "WorkspaceRoot":
        ensure_supported_platform()
        if not isinstance(fd, int) or isinstance(fd, bool) or fd < 0:
            raise WorkspaceConfigError("Invalid workspace directory descriptor")
        try:
            st = os.fstat(fd)
        except OSError as exc:
            raise WorkspaceConfigError("Cannot inspect workspace directory descriptor") from exc
        if not stat.S_ISDIR(st.st_mode):
            raise WorkspaceConfigError("Workspace descriptor is not a directory")
        return cls(fd, dev=st.st_dev, ino=st.st_ino, close_fd=close_fd)

    @property
    def fd(self) -> int:
        if self._fd is None:
            raise WorkspaceConfigError("Workspace root descriptor is closed")
        return self._fd

    def close(self) -> None:
        if self._fd is not None and self._close_fd:
            with suppress(OSError):
                os.close(self._fd)
        self._fd = None

    def __enter__(self) -> "WorkspaceRoot":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _open_dir_chain(self, parts: tuple[str, ...], *, field: str) -> tuple[int, bool]:
        """Walk relative components from root fd without following symlinks or crossing devices."""
        if not parts:
            return self.fd, False
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
        current_fd = self.fd
        owns_current = False
        try:
            for part in parts:
                try:
                    next_fd = os.open(part, flags, dir_fd=current_fd)
                except OSError as exc:
                    raise _classify_dir_open_error(exc, current_fd, part, field=field) from exc
                if owns_current:
                    os.close(current_fd)
                current_fd = next_fd
                owns_current = True
                st = os.fstat(current_fd)
                if not stat.S_ISDIR(st.st_mode) or st.st_dev != self.dev:
                    raise AgentToolError("path_denied", "Path crosses a disallowed filesystem boundary", {"field": field})
            return current_fd, owns_current
        except BaseException:
            if owns_current:
                with suppress(OSError):
                    os.close(current_fd)
            raise

    def read_output_file(
        self,
        raw_path: Any,
        *,
        field: str = "path",
        _after_open_hook: Callable[[int, int, str], None] | None = None,
    ) -> FileSnapshot:
        """Read one explicit workspace-relative .out/.log file with strict safety and budget checks."""
        rel_path, parts = validate_relative_path(raw_path, field=field, allow_dot=False)
        suffix = PurePosixPath(rel_path).suffix.lower()
        if suffix not in OUTPUT_SUFFIXES:
            raise AgentToolError(
                "invalid_argument",
                "Expected an explicit .out or .log file path",
                {"field": field},
            )
        parent_parts, filename = parts[:-1], parts[-1]
        parent_fd, owns_parent = self._open_dir_chain(parent_parts, field=field)
        try:
            return self._read_regular_file_in_dir(
                parent_fd,
                filename,
                rel_path=rel_path,
                field=field,
                remaining_total_bytes=None,
                _after_open_hook=_after_open_hook,
            )
        finally:
            if owns_parent:
                with suppress(OSError):
                    os.close(parent_fd)

    def scan_output_directory(
        self,
        raw_directory: Any = ".",
        *,
        field: str = "directory",
        _after_open_hook: Callable[[int, int, str], None] | None = None,
    ) -> tuple[str, list[FileSnapshot]]:
        """Scan one immediate directory level for readable .out/.log regular files."""
        rel_dir, parts = validate_relative_path(raw_directory, field=field, allow_dot=True)
        dir_fd, owns_dir = self._open_dir_chain(parts, field=field)
        try:
            try:
                raw_names: list[str] = []
                with os.scandir(dir_fd) as iterator:
                    for dir_entry in iterator:
                        raw_names.append(dir_entry.name)
                        if len(raw_names) > MAX_DISCOVER_ENTRIES:
                            raise AgentToolError(
                                "limit_exceeded",
                                "Directory entry count exceeds fixed discovery budget",
                                {"field": field, "limit": "max_discover_entries", "budget": MAX_DISCOVER_ENTRIES},
                            )
                entries = sorted(raw_names)
            except AgentToolError:
                raise
            except OSError as exc:
                raise AgentToolError("io_error", "Cannot list directory", {"field": field}) from exc
            snapshots: list[FileSnapshot] = []
            candidates_seen = 0
            total_bytes_read = 0
            for entry in entries:
                if PurePosixPath(entry).suffix.lower() not in OUTPUT_SUFFIXES:
                    continue
                if _has_control_or_surrogate(entry):
                    raise AgentToolError(
                        "path_denied",
                        "Output candidate filename contains disallowed characters",
                        {"field": field},
                    )
                try:
                    entry_stat = os.lstat(entry, dir_fd=dir_fd)
                except FileNotFoundError as exc:
                    raise AgentToolError("source_changed", "Directory entry changed during scan", {"field": field}) from exc
                except OSError as exc:
                    raise AgentToolError("io_error", "Cannot inspect directory entry", {"field": field}) from exc
                if stat.S_ISDIR(entry_stat.st_mode):
                    if entry_stat.st_dev != self.dev:
                        raise AgentToolError("path_denied", "Disallowed directory entry in scan", {"field": field})
                    continue
                if stat.S_ISLNK(entry_stat.st_mode) or not stat.S_ISREG(entry_stat.st_mode):
                    raise AgentToolError(
                        "path_denied",
                        "Output candidate is a symlink or non-regular file",
                        {"field": field},
                    )
                if entry_stat.st_dev != self.dev or entry_stat.st_nlink > 1:
                    raise AgentToolError(
                        "path_denied",
                        "Output candidate violates filesystem or hard-link policy",
                        {"field": field},
                    )
                candidates_seen += 1
                if candidates_seen > MAX_DISCOVER_CANDIDATES:
                    raise AgentToolError(
                        "limit_exceeded",
                        "Output candidate count exceeds fixed discovery budget",
                        {"field": field, "limit": "max_discover_candidates", "budget": MAX_DISCOVER_CANDIDATES},
                    )
                rel_file = entry if rel_dir == "." else f"{rel_dir}/{entry}"
                if len(rel_file.encode("utf-8", errors="surrogatepass")) > MAX_PATH_BYTES:
                    raise AgentToolError(
                        "limit_exceeded",
                        "Discovered relative file path exceeds byte budget",
                        {"field": field, "limit": "max_path_bytes", "budget": MAX_PATH_BYTES},
                    )
                remaining = MAX_DISCOVER_TOTAL_BYTES - total_bytes_read
                snapshot = self._read_regular_file_in_dir(
                    dir_fd,
                    entry,
                    rel_path=rel_file,
                    field=field,
                    remaining_total_bytes=remaining,
                    _after_open_hook=_after_open_hook,
                )
                total_bytes_read += snapshot.raw_size
                snapshots.append(snapshot)
            return rel_dir, snapshots
        finally:
            if owns_dir:
                with suppress(OSError):
                    os.close(dir_fd)

    def _read_regular_file_in_dir(
        self,
        dir_fd: int,
        filename: str,
        *,
        rel_path: str,
        field: str,
        remaining_total_bytes: int | None,
        _after_open_hook: Callable[[int, int, str], None] | None,
    ) -> FileSnapshot:
        try:
            lstat_before = os.lstat(filename, dir_fd=dir_fd)
        except FileNotFoundError as exc:
            raise AgentToolError("not_found", "Requested path was not found", {"field": field}) from exc
        except OSError as exc:
            raise AgentToolError("io_error", "Cannot inspect requested file", {"field": field}) from exc

        if stat.S_ISLNK(lstat_before.st_mode):
            raise AgentToolError("path_denied", "Symbolic links are not allowed", {"field": field})
        if stat.S_ISDIR(lstat_before.st_mode):
            raise AgentToolError("invalid_argument", "Expected a regular file, got a directory", {"field": field})
        if not stat.S_ISREG(lstat_before.st_mode):
            raise AgentToolError("path_denied", "Only regular files are allowed", {"field": field})
        if lstat_before.st_dev != self.dev:
            raise AgentToolError("path_denied", "File crosses workspace device boundary", {"field": field})
        if lstat_before.st_nlink > 1:
            raise AgentToolError("path_denied", "Files with multiple hard links are not allowed", {"field": field})

        open_flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
        try:
            fd = os.open(filename, open_flags, dir_fd=dir_fd)
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise AgentToolError("path_denied", "Symbolic links are not allowed", {"field": field}) from exc
            if exc.errno == errno.ENOENT:
                raise AgentToolError("source_changed", "File disappeared during open", {"path": rel_path}) from exc
            raise AgentToolError("io_error", "Cannot open requested file", {"field": field}) from exc

        try:
            st_open = os.fstat(fd)
            if not stat.S_ISREG(st_open.st_mode):
                raise AgentToolError("path_denied", "Only regular files are allowed", {"field": field})
            if st_open.st_dev != self.dev or st_open.st_nlink > 1:
                raise AgentToolError("path_denied", "File violates workspace device or hard-link policy", {"field": field})
            if (st_open.st_dev, st_open.st_ino) != (lstat_before.st_dev, lstat_before.st_ino):
                raise AgentToolError("source_changed", "File changed during open", {"path": rel_path})

            if _after_open_hook is not None:
                _after_open_hook(dir_fd, fd, filename)

            cap = MAX_FILE_BYTES if remaining_total_bytes is None else min(MAX_FILE_BYTES, remaining_total_bytes)
            chunks: list[bytes] = []
            total = 0
            while True:
                to_read = min(_READ_CHUNK_BYTES, cap + 1 - total)
                if to_read <= 0:
                    break
                try:
                    chunk = os.read(fd, to_read)
                except BlockingIOError as exc:
                    raise AgentToolError("io_error", "Non-blocking read could not complete", {"field": field}) from exc
                except OSError as exc:
                    raise AgentToolError("io_error", "Cannot read file content", {"field": field}) from exc
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
                if total > MAX_FILE_BYTES:
                    raise AgentToolError(
                        "limit_exceeded",
                        "File size exceeds fixed single-file byte budget",
                        {"path": rel_path, "limit": "max_file_bytes", "budget": MAX_FILE_BYTES},
                    )
                if remaining_total_bytes is not None and total > remaining_total_bytes:
                    raise AgentToolError(
                        "limit_exceeded",
                        "Cumulative discovered bytes exceed fixed discovery budget",
                        {"path": rel_path, "limit": "max_discover_total_bytes", "budget": MAX_DISCOVER_TOTAL_BYTES},
                    )
            raw = b"".join(chunks)

            st_after = os.fstat(fd)
            try:
                lstat_after = os.lstat(filename, dir_fd=dir_fd)
            except FileNotFoundError as exc:
                raise AgentToolError("source_changed", "File was removed during read", {"path": rel_path}) from exc
            except OSError as exc:
                raise AgentToolError("io_error", "Cannot re-verify file after read", {"field": field}) from exc

            before_id = (st_open.st_dev, st_open.st_ino, st_open.st_size, st_open.st_mtime_ns, st_open.st_ctime_ns)
            after_id = (st_after.st_dev, st_after.st_ino, st_after.st_size, st_after.st_mtime_ns, st_after.st_ctime_ns)
            entry_id = (
                lstat_after.st_dev,
                lstat_after.st_ino,
                lstat_after.st_size,
                lstat_after.st_mtime_ns,
                lstat_after.st_ctime_ns,
            )
            if (
                after_id != before_id
                or entry_id != before_id
                or not stat.S_ISREG(lstat_after.st_mode)
                or st_after.st_nlink != 1
                or st_after.st_size != len(raw)
            ):
                raise AgentToolError("source_changed", "File changed while reading", {"path": rel_path})
        finally:
            with suppress(OSError):
                os.close(fd)

        try:
            text, provenance = decode_utf8_with_provenance(raw, path=rel_path, error_path=rel_path)
        except ParseError as exc:
            raise AgentToolError("parse_error", "File is not valid UTF-8 text", {"path": rel_path}) from exc

        lines = text.splitlines()
        if len(lines) > MAX_FILE_LINES:
            raise AgentToolError(
                "limit_exceeded",
                "File line count exceeds fixed budget",
                {"path": rel_path, "limit": "max_file_lines", "budget": MAX_FILE_LINES},
            )
        for line in lines:
            if len(line.encode("utf-8")) > MAX_LINE_BYTES:
                raise AgentToolError(
                    "limit_exceeded",
                    "File line length exceeds fixed byte budget",
                    {"path": rel_path, "limit": "max_line_bytes", "budget": MAX_LINE_BYTES},
                )
        return FileSnapshot(path=rel_path, text=text, provenance=provenance, raw_size=len(raw))


def _classify_dir_open_error(exc: OSError, parent_fd: int, part: str, *, field: str) -> AgentToolError:
    if exc.errno == errno.ELOOP:
        return AgentToolError("path_denied", "Symbolic links are not allowed", {"field": field})
    if exc.errno == errno.ENOENT:
        return AgentToolError("not_found", "Requested path was not found", {"field": field})
    if exc.errno == errno.ENOTDIR:
        try:
            st = os.lstat(part, dir_fd=parent_fd)
        except OSError:
            return AgentToolError("io_error", "Cannot inspect path component", {"field": field})
        if stat.S_ISLNK(st.st_mode):
            return AgentToolError("path_denied", "Symbolic links are not allowed", {"field": field})
        if stat.S_ISREG(st.st_mode):
            return AgentToolError("invalid_argument", "Expected a directory, got a regular file", {"field": field})
        return AgentToolError("path_denied", "Disallowed filesystem object in path", {"field": field})
    return AgentToolError("io_error", "Cannot open directory", {"field": field})


def validate_relative_path(raw: Any, *, field: str, allow_dot: bool = False) -> tuple[str, tuple[str, ...]]:
    """Validate and normalize a workspace-relative POSIX path without resolving symlinks."""
    if type(raw) is not str:
        raise AgentToolError("invalid_argument", "Path must be a string", {"field": field})
    if not raw:
        raise AgentToolError("invalid_argument", "Path must not be empty", {"field": field})
    if _has_control_or_surrogate(raw):
        raise AgentToolError("invalid_argument", "Path contains disallowed control characters", {"field": field})
    if len(raw.encode("utf-8")) > MAX_PATH_BYTES:
        raise AgentToolError(
            "limit_exceeded",
            "Path exceeds fixed UTF-8 byte budget",
            {"field": field, "limit": "max_path_bytes", "budget": MAX_PATH_BYTES},
        )
    if _URI_SCHEME_RE.match(raw) or _DRIVE_PREFIX_RE.match(raw) or raw.startswith("/"):
        raise AgentToolError("path_denied", "Absolute paths, URIs, and drive prefixes are not allowed", {"field": field})
    if "\\" in raw:
        raise AgentToolError("invalid_argument", "Backslashes are not allowed in POSIX relative paths", {"field": field})
    if raw == ".":
        if allow_dot:
            return ".", ()
        raise AgentToolError("invalid_argument", "Expected a file path, not '.'", {"field": field})
    parts = tuple(raw.split("/"))
    if any(part == ".." for part in parts):
        raise AgentToolError("path_denied", "Parent directory traversal ('..') is not allowed", {"field": field})
    if any(part in {"", "."} for part in parts):
        raise AgentToolError("invalid_argument", "Path must not contain empty or '.' components", {"field": field})
    return "/".join(parts), parts
