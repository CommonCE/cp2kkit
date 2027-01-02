"""Linux workspace boundary, resource budgets, and exclusive publication for Agent tools."""

from __future__ import annotations

import errno
import hashlib
import io
import os
import re
import secrets
import stat
import sys
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Callable, Iterator

from .discovery import OUTPUT_SUFFIXES
from .errors import KitError, ParseError
from .io import _UNSUPPORTED_HARD_LINK_ERRNOS, decode_utf8_with_provenance
from .structure import structure_format

MAX_PATH_BYTES = 1024
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_FILE_LINES = 100_000
MAX_LINE_BYTES = 16 * 1024
MAX_DISCOVER_ENTRIES = 256
MAX_DISCOVER_CANDIDATES = 64
MAX_DISCOVER_TOTAL_BYTES = 32 * 1024 * 1024
MAX_CUBE_BYTES = 64 * 1024 * 1024
MAX_CUBE_VALUES = 2_000_000
MAX_PUBLISH_FILES = 5
MAX_PUBLISH_FILE_BYTES = 8 * 1024 * 1024
MAX_PUBLISH_TOTAL_BYTES = 16 * 1024 * 1024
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
    identity: tuple[int, int, int, int, int] | None = None


class _BoundedFdReader(io.RawIOBase):
    """Non-closing raw reader over a verified fd enforcing a strict total byte cap."""

    def __init__(self, fd: int, *, max_bytes: int, rel_path: str, field: str, limit_name: str):
        super().__init__()
        self._fd = fd
        self._max_bytes = max_bytes
        self._rel_path = rel_path
        self._field = field
        self._limit_name = limit_name
        self.bytes_read = 0

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        mv = memoryview(buffer).cast("B")
        remaining = self._max_bytes + 1 - self.bytes_read
        if remaining <= 0:
            raise AgentToolError(
                "limit_exceeded",
                "File size exceeds fixed byte budget",
                {"path": self._rel_path, "limit": self._limit_name, "budget": self._max_bytes},
            )
        to_read = min(len(mv), _READ_CHUNK_BYTES, remaining)
        if to_read <= 0:
            return 0
        try:
            chunk = os.read(self._fd, to_read)
        except BlockingIOError as exc:
            raise AgentToolError("io_error", "Non-blocking read could not complete", {"field": self._field}) from exc
        except OSError as exc:
            raise AgentToolError("io_error", "Cannot read file content", {"field": self._field}) from exc
        if not chunk:
            return 0
        self.bytes_read += len(chunk)
        if self.bytes_read > self._max_bytes:
            raise AgentToolError(
                "limit_exceeded",
                "File size exceeds fixed byte budget",
                {"path": self._rel_path, "limit": self._limit_name, "budget": self._max_bytes},
            )
        mv[: len(chunk)] = chunk
        return len(chunk)


def ensure_supported_platform() -> None:
    """Require Linux local dir_fd + O_NOFOLLOW primitives; refuse unsafe fallbacks."""
    if sys.platform != "linux":
        raise WorkspaceConfigError("cp2kkit-mcp requires Linux dir_fd and O_NOFOLLOW support")
    required_flags = ("O_NOFOLLOW", "O_DIRECTORY", "O_NONBLOCK", "O_CLOEXEC")
    if any(not hasattr(os, flag) for flag in required_flags):
        raise WorkspaceConfigError("Required POSIX open flags are unavailable on this platform")
    if (
        os.open not in os.supports_dir_fd
        or os.stat not in os.supports_dir_fd
        or os.scandir not in os.supports_fd
        or os.link not in os.supports_dir_fd
        or os.unlink not in os.supports_dir_fd
    ):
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

    def read_population_file(
        self,
        raw_path: Any,
        *,
        field: str = "path",
        _after_open_hook: Callable[[int, int, str], None] | None = None,
    ) -> FileSnapshot:
        """Read one explicit workspace-relative .out/.log/.voronoi file with strict safety checks."""
        rel_path, parts = validate_relative_path(raw_path, field=field, allow_dot=False)
        suffix = PurePosixPath(rel_path).suffix.lower()
        if suffix not in (OUTPUT_SUFFIXES | {".voronoi"}):
            raise AgentToolError(
                "invalid_argument",
                "Expected an explicit .out, .log, or .voronoi file path",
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

    def read_dos_file(
        self,
        raw_path: Any,
        *,
        field: str = "paths",
        remaining_total_bytes: int | None = None,
        _after_open_hook: Callable[[int, int, str], None] | None = None,
    ) -> FileSnapshot:
        """Read one explicit workspace-relative .pdos, .dos, or .bs file with strict safety checks."""
        rel_path, parts = validate_relative_path(raw_path, field=field, allow_dot=False)
        suffix = PurePosixPath(rel_path).suffix.lower()
        if suffix not in {".pdos", ".dos", ".bs"}:
            raise AgentToolError(
                "invalid_argument",
                "Expected an explicit .pdos, .dos, or .bs file path",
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
                remaining_total_bytes=remaining_total_bytes,
                _after_open_hook=_after_open_hook,
            )
        finally:
            if owns_parent:
                with suppress(OSError):
                    os.close(parent_fd)

    def read_band_file(
        self,
        raw_path: Any,
        *,
        field: str = "path",
        _after_open_hook: Callable[[int, int, str], None] | None = None,
    ) -> FileSnapshot:
        """Read one explicit workspace-relative .bs band-structure file with strict safety checks."""
        rel_path, parts = validate_relative_path(raw_path, field=field, allow_dot=False)
        suffix = PurePosixPath(rel_path).suffix.lower()
        if suffix != ".bs":
            raise AgentToolError(
                "invalid_argument",
                "Expected an explicit .bs band-structure file path",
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

    def read_fermi_file(
        self,
        raw_path: Any,
        *,
        field: str = "output_path",
        _after_open_hook: Callable[[int, int, str], None] | None = None,
    ) -> FileSnapshot:
        """Read one explicit workspace-relative .out, .log, .pdos, or .dos file for Fermi energy."""
        rel_path, parts = validate_relative_path(raw_path, field=field, allow_dot=False)
        suffix = PurePosixPath(rel_path).suffix.lower()
        if suffix not in (OUTPUT_SUFFIXES | {".pdos", ".dos"}):
            raise AgentToolError(
                "invalid_argument",
                "Expected an explicit .out, .log, .pdos, or .dos file path",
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
        return FileSnapshot(path=rel_path, text=text, provenance=provenance, raw_size=len(raw), identity=before_id)

    def read_structure_file(
        self,
        raw_path: Any,
        *,
        field: str = "path",
        _after_open_hook: Callable[[int, int, str], None] | None = None,
    ) -> tuple[FileSnapshot, str]:
        """Read one explicit workspace-relative supported structure file with strict safety checks."""
        rel_path, parts = validate_relative_path(raw_path, field=field, allow_dot=False)
        fmt = structure_format(PurePosixPath(rel_path).name)
        if fmt is None:
            raise AgentToolError(
                "invalid_argument",
                "Unsupported structure file format",
                {"field": field},
            )
        parent_parts, filename = parts[:-1], parts[-1]
        parent_fd, owns_parent = self._open_dir_chain(parent_parts, field=field)
        try:
            snapshot = self._read_regular_file_in_dir(
                parent_fd,
                filename,
                rel_path=rel_path,
                field=field,
                remaining_total_bytes=None,
                _after_open_hook=_after_open_hook,
            )
            return snapshot, fmt
        finally:
            if owns_parent:
                with suppress(OSError):
                    os.close(parent_fd)

    @contextmanager
    def open_regular_stream(
        self,
        raw_path: Any,
        *,
        field: str = "path",
        allowed_suffixes: frozenset[str],
        max_bytes: int,
        limit_name: str = "max_file_bytes",
        _after_open_hook: Callable[[int, int, str], None] | None = None,
    ) -> Iterator[tuple[str, io.BufferedReader]]:
        """Stream one verified regular file via dir_fd + O_NOFOLLOW with post-read identity verification."""
        rel_path, parts = validate_relative_path(raw_path, field=field, allow_dot=False)
        suffix = PurePosixPath(rel_path).suffix.lower()
        if suffix not in allowed_suffixes:
            raise AgentToolError(
                "invalid_argument",
                "Disallowed file suffix for this tool",
                {"field": field},
            )
        parent_parts, filename = parts[:-1], parts[-1]
        parent_fd, owns_parent = self._open_dir_chain(parent_parts, field=field)
        fd = -1
        try:
            try:
                lstat_before = os.lstat(filename, dir_fd=parent_fd)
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
                fd = os.open(filename, open_flags, dir_fd=parent_fd)
            except OSError as exc:
                if exc.errno == errno.ELOOP:
                    raise AgentToolError("path_denied", "Symbolic links are not allowed", {"field": field}) from exc
                if exc.errno == errno.ENOENT:
                    raise AgentToolError("source_changed", "File disappeared during open", {"path": rel_path}) from exc
                raise AgentToolError("io_error", "Cannot open requested file", {"field": field}) from exc

            st_open = os.fstat(fd)
            if not stat.S_ISREG(st_open.st_mode):
                raise AgentToolError("path_denied", "Only regular files are allowed", {"field": field})
            if st_open.st_dev != self.dev or st_open.st_nlink > 1:
                raise AgentToolError("path_denied", "File violates workspace device or hard-link policy", {"field": field})
            if (st_open.st_dev, st_open.st_ino) != (lstat_before.st_dev, lstat_before.st_ino):
                raise AgentToolError("source_changed", "File changed during open", {"path": rel_path})

            if _after_open_hook is not None:
                _after_open_hook(parent_fd, fd, filename)

            before_id = (st_open.st_dev, st_open.st_ino, st_open.st_size, st_open.st_mtime_ns, st_open.st_ctime_ns)
            raw_reader = _BoundedFdReader(
                fd,
                max_bytes=max_bytes,
                rel_path=rel_path,
                field=field,
                limit_name=limit_name,
            )
            buffered = io.BufferedReader(raw_reader, buffer_size=_READ_CHUNK_BYTES)
            yield rel_path, buffered

            st_after = os.fstat(fd)
            try:
                lstat_after = os.lstat(filename, dir_fd=parent_fd)
            except FileNotFoundError as exc:
                raise AgentToolError("source_changed", "File was removed during read", {"path": rel_path}) from exc
            except OSError as exc:
                raise AgentToolError("io_error", "Cannot re-verify file after read", {"field": field}) from exc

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
                or st_after.st_size != raw_reader.bytes_read
            ):
                raise AgentToolError("source_changed", "File changed while reading", {"path": rel_path})
        finally:
            if fd >= 0:
                with suppress(OSError):
                    os.close(fd)
            if owns_parent:
                with suppress(OSError):
                    os.close(parent_fd)

    def verify_snapshot_unchanged(
        self,
        snapshot: FileSnapshot,
        *,
        field: str = "structure_path",
    ) -> None:
        """Re-open and verify that a previously read snapshot still has the same identity and bytes."""
        rel_path, parts = validate_relative_path(snapshot.path, field=field, allow_dot=False)
        parent_parts, filename = parts[:-1], parts[-1]
        try:
            parent_fd, owns_parent = self._open_dir_chain(parent_parts, field=field)
        except AgentToolError as exc:
            if exc.code == "not_found":
                raise AgentToolError("source_changed", "Source directory changed before publication", {"path": rel_path}) from exc
            raise
        try:
            try:
                current = self._read_regular_file_in_dir(
                    parent_fd,
                    filename,
                    rel_path=rel_path,
                    field=field,
                    remaining_total_bytes=None,
                    _after_open_hook=None,
                )
            except AgentToolError as exc:
                if exc.code == "not_found":
                    raise AgentToolError("source_changed", "Source file disappeared before publication", {"path": rel_path}) from exc
                raise
            if (
                snapshot.identity is not None
                and current.identity != snapshot.identity
            ) or current.provenance["sha256"] != snapshot.provenance["sha256"]:
                raise AgentToolError("source_changed", "Source file changed before publication", {"path": rel_path})
        finally:
            if owns_parent:
                with suppress(OSError):
                    os.close(parent_fd)

    def resolved_proc_path(self) -> str:
        """Return the host path currently pinned by this Linux directory descriptor (internal use only)."""
        try:
            resolved = os.readlink(f"/proc/self/fd/{self.fd}")
        except OSError as exc:
            raise WorkspaceConfigError("Cannot resolve pinned directory descriptor via /proc/self/fd") from exc
        if not resolved.startswith("/") or resolved.endswith(" (deleted)"):
            raise WorkspaceConfigError("Pinned directory descriptor is no longer valid")
        return resolved

    def _resolve_safe_data_entry(
        self,
        filename: str,
        *,
        field: str = "settings",
        allow_missing: bool = False,
    ) -> tuple[str, os.stat_result | None, os.stat_result] | None:
        """Resolve an immediate regular file or single-hop same-directory relative alias inside data_root."""
        if not filename or "/" in filename or filename in {".", ".."} or _has_control_or_surrogate(filename):
            raise AgentToolError("path_denied", "Invalid data filename", {"field": field})
        try:
            st = os.lstat(filename, dir_fd=self.fd)
        except FileNotFoundError as exc:
            if allow_missing:
                return None
            raise AgentToolError("source_changed", "Pinned CP2K data file disappeared", {"path": filename}) from exc
        except OSError as exc:
            raise AgentToolError("io_error", "Cannot inspect pinned CP2K data file", {"field": field}) from exc
        if st.st_dev != self.dev:
            raise AgentToolError(
                "path_denied",
                "Pinned CP2K data file violates symlink or device policy",
                {"field": field},
            )
        if stat.S_ISLNK(st.st_mode):
            try:
                link_target = os.readlink(filename, dir_fd=self.fd)
            except OSError as exc:
                raise AgentToolError("io_error", "Cannot inspect pinned CP2K data symlink", {"field": field}) from exc
            # Allow only official CP2K-style single-hop same-directory relative aliases
            # (e.g. BASIS_MOLOPT_UZH -> BASIS_MOLOPT_UZH_2026.2); reject absolute, escaping,
            # chained, dangling, non-regular, or cross-device symlinks.
            if (
                not link_target
                or "/" in link_target
                or link_target in {".", ".."}
                or _has_control_or_surrogate(link_target)
            ):
                raise AgentToolError(
                    "path_denied",
                    "Pinned CP2K data file violates symlink or device policy",
                    {"field": field},
                )
            try:
                target_st = os.lstat(link_target, dir_fd=self.fd)
            except FileNotFoundError as exc:
                raise AgentToolError(
                    "path_denied",
                    "Pinned CP2K data symlink target is missing",
                    {"field": field},
                ) from exc
            except OSError as exc:
                raise AgentToolError("io_error", "Cannot inspect pinned CP2K data target", {"field": field}) from exc
            if stat.S_ISLNK(target_st.st_mode) or not stat.S_ISREG(target_st.st_mode) or target_st.st_dev != self.dev:
                raise AgentToolError(
                    "path_denied",
                    "Pinned CP2K data file violates symlink or device policy",
                    {"field": field},
                )
            return link_target, st, target_st
        if not stat.S_ISREG(st.st_mode):
            raise AgentToolError(
                "path_denied",
                "Pinned CP2K data file violates symlink or device policy",
                {"field": field},
            )
        return filename, None, st

    def preflight_data_files(self, filenames: tuple[str, ...], *, field: str = "settings") -> None:
        """Reject unsafe symlinks, non-regular entries, or cross-device files among known data filenames."""
        for name in filenames:
            self._resolve_safe_data_entry(name, field=field, allow_missing=True)

    def verify_data_file(
        self,
        filename: str,
        *,
        expected_sha256: str,
        field: str = "settings",
    ) -> tuple[int, int, int, int, int]:
        """Verify one immediate regular file (or safe same-directory relative alias) in a pinned CP2K data directory."""
        resolved = self._resolve_safe_data_entry(filename, field=field, allow_missing=False)
        assert resolved is not None
        target_name, link_before, lstat_before = resolved
        open_flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
        try:
            fd = os.open(target_name, open_flags, dir_fd=self.fd)
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise AgentToolError("path_denied", "Symbolic links are not allowed in CP2K data directory", {"field": field}) from exc
            if exc.errno == errno.ENOENT:
                raise AgentToolError("source_changed", "Pinned CP2K data file disappeared", {"path": filename}) from exc
            raise AgentToolError("io_error", "Cannot open pinned CP2K data file", {"field": field}) from exc
        try:
            st_open = os.fstat(fd)
            if not stat.S_ISREG(st_open.st_mode) or st_open.st_dev != self.dev:
                raise AgentToolError("path_denied", "Pinned CP2K data file violates device policy", {"field": field})
            if (st_open.st_dev, st_open.st_ino) != (lstat_before.st_dev, lstat_before.st_ino):
                raise AgentToolError("source_changed", "Pinned CP2K data file changed during open", {"path": filename})
            digest = hashlib.sha256()
            total = 0
            while True:
                try:
                    chunk = os.read(fd, _READ_CHUNK_BYTES)
                except OSError as exc:
                    raise AgentToolError("io_error", "Cannot read pinned CP2K data file", {"field": field}) from exc
                if not chunk:
                    break
                digest.update(chunk)
                total += len(chunk)
            st_after = os.fstat(fd)
            lstat_after = os.lstat(target_name, dir_fd=self.fd)
            before_id = (st_open.st_dev, st_open.st_ino, st_open.st_size, st_open.st_mtime_ns, st_open.st_ctime_ns)
            after_id = (st_after.st_dev, st_after.st_ino, st_after.st_size, st_after.st_mtime_ns, st_after.st_ctime_ns)
            entry_id = (
                lstat_after.st_dev,
                lstat_after.st_ino,
                lstat_after.st_size,
                lstat_after.st_mtime_ns,
                lstat_after.st_ctime_ns,
            )
            if link_before is not None:
                try:
                    link_after = os.lstat(filename, dir_fd=self.fd)
                    link_target_after = os.readlink(filename, dir_fd=self.fd)
                except OSError as exc:
                    raise AgentToolError("source_changed", "Pinned CP2K data symlink changed during validation", {"path": filename}) from exc
                if (
                    not stat.S_ISLNK(link_after.st_mode)
                    or (link_after.st_dev, link_after.st_ino) != (link_before.st_dev, link_before.st_ino)
                    or link_target_after != target_name
                ):
                    raise AgentToolError("source_changed", "Pinned CP2K data symlink changed during validation", {"path": filename})
            if (
                after_id != before_id
                or entry_id != before_id
                or not stat.S_ISREG(lstat_after.st_mode)
                or st_after.st_size != total
                or digest.hexdigest() != expected_sha256
            ):
                raise AgentToolError("source_changed", "Pinned CP2K data file changed during validation", {"path": filename})
            return before_id
        finally:
            with suppress(OSError):
                os.close(fd)

    def check_target_availability(
        self,
        rel_paths: tuple[str, ...],
        *,
        field: str = "output_path",
    ) -> dict[str, tuple[bool, bool]]:
        """Read-only target check returning {rel_path: (parent_exists, target_exists)}."""
        status: dict[str, tuple[bool, bool]] = {}
        for raw_path in rel_paths:
            rel_path, parts = validate_relative_path(raw_path, field=field, allow_dot=False)
            parent_parts, filename = parts[:-1], parts[-1]
            try:
                parent_fd, owns_parent = self._open_dir_chain(parent_parts, field=field)
            except AgentToolError as exc:
                if exc.code == "not_found":
                    status[rel_path] = (False, False)
                    continue
                raise
            try:
                try:
                    os.lstat(filename, dir_fd=parent_fd)
                    status[rel_path] = (True, True)
                except FileNotFoundError:
                    status[rel_path] = (True, False)
                except OSError as exc:
                    raise AgentToolError("io_error", "Cannot inspect output target", {"field": field}) from exc
            finally:
                if owns_parent:
                    with suppress(OSError):
                        os.close(parent_fd)
        return status

    def publish_exclusive_files(
        self,
        targets: list[tuple[str, bytes]],
        *,
        verify_sources: Callable[[], None] | None = None,
        protected_rel_paths: frozenset[str] = frozenset(),
        protected_identities: frozenset[tuple[int, int]] = frozenset(),
        field: str = "output_path",
        _before_publish_hook: Callable[[], None] | None = None,
        _after_link_hook: Callable[[int, str, int, int], None] | None = None,
    ) -> list[dict[str, Any]]:
        """Exclusively stage and publish new files via dir_fd + O_NOFOLLOW with ownership-aware rollback.

        Never overwrites any existing file, symlink, or directory. Does not promise
        crash-atomic multi-file publication.
        """
        if not targets or len(targets) > MAX_PUBLISH_FILES:
            raise AgentToolError(
                "limit_exceeded",
                "Planned output file count exceeds fixed publication budget",
                {"field": field, "limit": "max_publish_files", "budget": MAX_PUBLISH_FILES},
            )
        normalized: list[tuple[str, tuple[str, ...], str, bytes]] = []
        seen_paths: set[str] = set()
        total_bytes = 0
        for raw_path, payload in targets:
            rel_path, parts = validate_relative_path(raw_path, field=field, allow_dot=False)
            if rel_path in seen_paths:
                raise AgentToolError("invalid_argument", "Duplicate output target path", {"field": field})
            if rel_path in protected_rel_paths:
                raise AgentToolError("path_denied", "Refusing to target protected source file", {"path": rel_path})
            if len(payload) > MAX_PUBLISH_FILE_BYTES:
                raise AgentToolError(
                    "limit_exceeded",
                    "Generated file exceeds fixed single-file publication byte budget",
                    {"path": rel_path, "limit": "max_publish_file_bytes", "budget": MAX_PUBLISH_FILE_BYTES},
                )
            total_bytes += len(payload)
            if total_bytes > MAX_PUBLISH_TOTAL_BYTES:
                raise AgentToolError(
                    "limit_exceeded",
                    "Generated bundle exceeds fixed total publication byte budget",
                    {"path": rel_path, "limit": "max_publish_total_bytes", "budget": MAX_PUBLISH_TOTAL_BYTES},
                )
            seen_paths.add(rel_path)
            normalized.append((rel_path, parts[:-1], parts[-1], payload))

        parent_fds: dict[tuple[str, ...], tuple[int, bool]] = {}
        staged: list[tuple[int, str, int, int, str, str, bytes]] = []
        published: list[tuple[int, str, int, int]] = []
        try:
            for _rel_path, parent_parts, _filename, _payload in normalized:
                if parent_parts not in parent_fds:
                    parent_fds[parent_parts] = self._open_dir_chain(parent_parts, field=field)

            # Preflight all targets strictly before staging any temporary files.
            for rel_path, parent_parts, filename, _payload in normalized:
                parent_fd, _ = parent_fds[parent_parts]
                try:
                    existing = os.lstat(filename, dir_fd=parent_fd)
                except FileNotFoundError:
                    continue
                except OSError as exc:
                    raise AgentToolError("io_error", "Cannot inspect output target", {"field": field}) from exc
                if (existing.st_dev, existing.st_ino) in protected_identities:
                    raise AgentToolError(
                        "path_denied",
                        "Refusing to overwrite protected source or data file",
                        {"path": rel_path},
                    )
                raise AgentToolError(
                    "output_exists",
                    "Refusing to overwrite existing target file",
                    {"path": rel_path},
                )

            # Stage temporary files exclusively inside each verified target parent directory.
            for rel_path, parent_parts, filename, payload in normalized:
                parent_fd, _ = parent_fds[parent_parts]
                tmp_fd = -1
                tmp_name = ""
                for _attempt in range(16):
                    candidate = f".cp2kkit.{secrets.token_hex(8)}.tmp"
                    try:
                        tmp_fd = os.open(
                            candidate,
                            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                            0o600,
                            dir_fd=parent_fd,
                        )
                        tmp_name = candidate
                        break
                    except FileExistsError:
                        continue
                    except OSError as exc:
                        raise AgentToolError("io_error", "Cannot stage temporary output file", {"path": rel_path}) from exc
                if tmp_fd < 0:
                    raise AgentToolError("io_error", "Cannot allocate unique temporary output file", {"path": rel_path})
                try:
                    view = memoryview(payload)
                    written = 0
                    while written < len(view):
                        count = os.write(tmp_fd, view[written:])
                        if count <= 0:
                            raise OSError("short write while staging output")
                        written += count
                    os.fsync(tmp_fd)
                    st_tmp = os.fstat(tmp_fd)
                    if st_tmp.st_dev != self.dev:
                        raise AgentToolError("path_denied", "Staged file crossed workspace device boundary", {"path": rel_path})
                except AgentToolError:
                    with suppress(OSError):
                        os.close(tmp_fd)
                    with suppress(OSError):
                        os.unlink(tmp_name, dir_fd=parent_fd)
                    raise
                except OSError as exc:
                    with suppress(OSError):
                        os.close(tmp_fd)
                    with suppress(OSError):
                        os.unlink(tmp_name, dir_fd=parent_fd)
                    raise AgentToolError("io_error", "Failed writing staged output file", {"path": rel_path}) from exc
                os.close(tmp_fd)
                staged.append((parent_fd, tmp_name, st_tmp.st_dev, st_tmp.st_ino, filename, rel_path, payload))

            if _before_publish_hook is not None:
                _before_publish_hook()
            if verify_sources is not None:
                verify_sources()

            results: list[dict[str, Any]] = []
            for index, (parent_fd, tmp_name, dev, ino, filename, rel_path, payload) in enumerate(staged):
                try:
                    os.link(tmp_name, filename, src_dir_fd=parent_fd, dst_dir_fd=parent_fd)
                except FileExistsError as exc:
                    raise AgentToolError(
                        "output_exists",
                        "Target appeared during publication",
                        {"path": rel_path},
                    ) from exc
                except OSError as exc:
                    if exc.errno in _UNSUPPORTED_HARD_LINK_ERRNOS:
                        raise AgentToolError(
                            "unsupported_filesystem",
                            "Filesystem does not support exclusive hard-link publication",
                            {"path": rel_path},
                        ) from exc
                    raise AgentToolError("io_error", "Cannot publish staged output file", {"path": rel_path}) from exc
                published.append((parent_fd, filename, dev, ino))
                if _after_link_hook is not None:
                    _after_link_hook(index, rel_path, dev, ino)
                results.append({
                    "path": rel_path,
                    "sha256": hashlib.sha256(payload).hexdigest(),
                    "size_bytes": len(payload),
                })
            return results
        except BaseException:
            # Ownership-aware rollback: only unlink targets whose inode still matches ours.
            for parent_fd, filename, dev, ino in reversed(published):
                with suppress(OSError):
                    st_now = os.lstat(filename, dir_fd=parent_fd)
                    if (st_now.st_dev, st_now.st_ino) == (dev, ino):
                        os.unlink(filename, dir_fd=parent_fd)
            raise
        finally:
            for parent_fd, tmp_name, dev, ino, _filename, _rel_path, _payload in staged:
                with suppress(OSError):
                    st_tmp = os.lstat(tmp_name, dir_fd=parent_fd)
                    if (st_tmp.st_dev, st_tmp.st_ino) == (dev, ino):
                        os.unlink(tmp_name, dir_fd=parent_fd)
            for parent_fd, owns in parent_fds.values():
                if owns:
                    with suppress(OSError):
                        os.close(parent_fd)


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
