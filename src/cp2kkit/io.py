"""Deterministic serialization and exclusive, non-destructive output."""
import codecs
import errno
import hashlib
import json
import os
import tempfile
from contextlib import contextmanager, suppress
from pathlib import Path

from .errors import KitError, OutputExists, ParseError

_LINE_BREAK_CHARS = frozenset("\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029")
_STREAM_CHUNK_BYTES = 64 * 1024
_UNSUPPORTED_HARD_LINK_ERRNOS = frozenset(
    code for code in (
        getattr(errno, "EOPNOTSUPP", None),
        getattr(errno, "ENOTSUP", None),
        getattr(errno, "ENOSYS", None),
        getattr(errno, "EPERM", None),
        getattr(errno, "EXDEV", None),
        getattr(errno, "EMLINK", None),
    )
    if code is not None
)


def decode_utf8_with_provenance(raw, *, path, error_path=None):
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ParseError(f"Not UTF-8 text: {error_path or path}") from exc
    return text, {
        "path": path,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "size_bytes": len(raw),
    }


def read_text(path):
    path = Path(path)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise KitError(f"Cannot read {path}: {exc}") from exc
    return decode_utf8_with_provenance(raw, path=str(path.resolve()), error_path=str(path))


class TextLineStream:
    """Stream strict UTF-8 lines with exact full-byte SHA-256 and str.splitlines() parity.

    Consume the stream to EOF before reading ``provenance``.
    """

    def __init__(self, path, *, chunk_bytes=_STREAM_CHUNK_BYTES, compute_hash=True):
        self.path = Path(path)
        self.resolved_path = str(self.path.resolve())
        self.chunk_bytes = chunk_bytes
        self.compute_hash = compute_hash
        self.provenance = None
        self._consumed = False

    def iter_blocks(self):
        """Yield decoded UTF-8 text blocks cut only at complete line boundaries."""
        if self._consumed:
            raise KitError(f"TextLineStream already consumed: {self.path}")
        self._consumed = True
        digest = hashlib.sha256() if self.compute_hash else None
        size_bytes = 0
        decoder = codecs.getincrementaldecoder("utf-8")(errors="strict")
        carry = ""
        try:
            with self.path.open("rb") as raw_stream:
                while True:
                    chunk = raw_stream.read(self.chunk_bytes)
                    if not chunk:
                        break
                    if digest is not None:
                        digest.update(chunk)
                    size_bytes += len(chunk)
                    try:
                        decoded = decoder.decode(chunk, final=False)
                    except UnicodeDecodeError as exc:
                        raise ParseError(f"Not UTF-8 text: {self.path}") from exc
                    if not decoded:
                        continue
                    buf = carry + decoded
                    pos = buf.rfind("\n")
                    if pos != -1:
                        yield buf[:pos + 1]
                        carry = buf[pos + 1:]
                    else:
                        parts = buf.splitlines(keepends=True)
                        last = parts[-1]
                        if last[-1] == "\r" or last[-1] not in _LINE_BREAK_CHARS:
                            carry = last
                            complete = parts[:-1]
                        else:
                            carry = ""
                            complete = parts
                        if complete:
                            yield "".join(complete)
                try:
                    tail = decoder.decode(b"", final=True)
                except UnicodeDecodeError as exc:
                    raise ParseError(f"Not UTF-8 text: {self.path}") from exc
                if carry or tail:
                    yield carry + tail
        except OSError as exc:
            raise KitError(f"Cannot read {self.path}: {exc}") from exc
        self.provenance = {
            "path": self.resolved_path,
            "sha256": digest.hexdigest() if digest is not None else None,
            "size_bytes": size_bytes,
        }

    def __iter__(self):
        for block in self.iter_blocks():
            yield from block.splitlines()


def stream_text_lines(path, *, chunk_bytes=_STREAM_CHUNK_BYTES, compute_hash=True):
    """Return a one-shot TextLineStream for bounded-memory UTF-8 line reading."""
    return TextLineStream(path, chunk_bytes=chunk_bytes, compute_hash=compute_hash)


def json_text(data):
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"


def _unlink_owned(path, dev, ino):
    with suppress(FileNotFoundError):
        stat = path.lstat()  # Do not follow a replacement symlink.
        if (stat.st_dev, stat.st_ino) == (dev, ino):
            path.unlink()


@contextmanager
def new_file(path, binary=False):
    """Never truncate an existing file; clean up our own partial output on error."""
    path = Path(path)
    try:
        stream = path.open("xb" if binary else "x", **({} if binary else {"encoding": "utf-8", "newline": ""}))
    except FileExistsError as exc:
        raise OutputExists(f"Refusing to overwrite: {path}") from exc
    except OSError as exc:
        raise KitError(f"Cannot create {path}: {exc}") from exc
    identity = guard = None
    try:
        identity = os.fstat(stream.fileno())
        # Keep the inode alive even if the caller closes the stream before
        # a later publication step fails (e.g. the generated-input sidecar).
        guard = os.dup(stream.fileno())
        yield stream
        stream.close()
    except BaseException:
        with suppress(OSError):
            stream.close()
        if identity is not None:
            with suppress(OSError):
                _unlink_owned(path, identity.st_dev, identity.st_ino)
        raise
    finally:
        if guard is not None:
            with suppress(OSError):
                os.close(guard)


def unsupported_hard_link_error(path, exc):
    """Return a clear KitError when os.link fails due to filesystem hard-link limits."""
    if exc.errno in _UNSUPPORTED_HARD_LINK_ERRNOS:
        return KitError(
            f"Cannot publish {path}: filesystem does not support exclusive hard links "
            f"({exc}); cp2kkit does not fall back to copy/overwrite—use a filesystem "
            f"supporting hard links"
        )
    return None


@contextmanager
def staged_files(paths):
    """Stage new text files, then publish via exclusive hard links (no replace).

    All targets are preflighted, including dangling symlinks. A publication race
    is still checked atomically. Rollback only removes our own published inodes.
    Requires same-directory temporary files and a filesystem supporting hard links.
    This is not a crash-atomic multi-file transaction.
    """
    paths = [Path(p) for p in paths]
    if len({str(p.absolute()) for p in paths}) != len(paths):
        raise KitError("Duplicate output targets")
    for path in paths:
        if os.path.lexists(path):
            raise OutputExists(f"Refusing to overwrite: {path}")
    temporary, streams, published = [], [], []
    try:
        for path in paths:
            stream = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="",
                                                 dir=path.parent, prefix=f".{path.name}.",
                                                 suffix=".tmp", delete=False)
            temporary.append(Path(stream.name))
            streams.append(stream)
        yield streams
        for stream in streams:
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
        for tmp, path in zip(temporary, paths):
            identity = tmp.stat()
            try:
                os.link(tmp, path)
            except FileExistsError as exc:
                raise OutputExists(f"Refusing to overwrite: {path}") from exc
            except OSError as exc:
                translated = unsupported_hard_link_error(path, exc)
                if translated is not None:
                    raise translated from exc
                raise
            published.append((path, identity.st_dev, identity.st_ino))
    except BaseException:
        for path, dev, ino in reversed(published):
            _unlink_owned(path, dev, ino)
        raise
    finally:
        for stream in streams:
            stream.close()
        for tmp in temporary:
            tmp.unlink(missing_ok=True)


def write_json(path, data):
    with new_file(path) as stream:
        stream.write(json_text(data))
