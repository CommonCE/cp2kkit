"""Internal one-shot isolated worker executed with pinned workspace/data descriptors."""

from __future__ import annotations

import argparse
import json
import sys
from contextlib import ExitStack

from .agent import error_envelope, execute_tool
from .agent_workspace import WorkspaceRoot

MAX_WORKER_INPUT_BYTES = 64 * 1024


def _read_request() -> dict:
    raw = sys.stdin.buffer.read(MAX_WORKER_INPUT_BYTES + 1)
    if len(raw) > MAX_WORKER_INPUT_BYTES:
        raise ValueError("worker request exceeds input budget")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("malformed worker request") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("tool"), str):
        raise ValueError("invalid worker request envelope")
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--root-fd", type=int, required=True)
    parser.add_argument("--data-fd", type=int, default=None)
    parser.add_argument("--allow-publish", action="store_true", default=False)
    args = parser.parse_args(argv)
    try:
        request = _read_request()
        with ExitStack() as stack:
            workspace = stack.enter_context(WorkspaceRoot.from_fd(args.root_fd, close_fd=True))
            data_root = (
                stack.enter_context(WorkspaceRoot.from_fd(args.data_fd, close_fd=True))
                if args.data_fd is not None
                else None
            )
            result = execute_tool(
                workspace,
                request["tool"],
                request.get("arguments"),
                allow_publish=args.allow_publish,
                data_root=data_root,
            )
    except KeyError:
        sys.stderr.write("cp2kkit._agent_worker: unknown tool\n")
        return 3
    except ValueError:
        result = error_envelope("invalid_argument", "Invalid worker request", {})
    except Exception:
        sys.stderr.write("cp2kkit._agent_worker: internal error\n")
        return 2
    encoded = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    sys.stdout.buffer.write(encoded + b"\n")
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
