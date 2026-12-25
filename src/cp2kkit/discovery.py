"""Identify immediate-directory outputs, never silently select newest/largest."""
import logging
from dataclasses import dataclass
from pathlib import Path

from .errors import AmbiguousProject, KitError
from .io import read_text
from .output_records import CP2K_MARKER, PROJECT

_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Project:
    name: str
    outputs: tuple[Path, ...]
    structures: tuple[Path, ...]

    def to_dict(self):
        return {"name": self.name, "outputs": [str(p.resolve()) for p in self.outputs],
                "structures": [str(p.resolve()) for p in self.structures]}


def _output_groups(directory, *, skip_unreadable=False):
    if not directory.is_dir():
        raise KitError(f"Not a directory: {directory}")
    groups = {}
    for path in sorted(directory.iterdir()):
        if path.suffix.lower() not in {".out", ".log"} or not path.is_file():
            continue
        try:
            text, _ = read_text(path)
        except KitError as exc:
            if not skip_unreadable:
                raise
            _LOG.warning("Skipping directory candidate during explicit project selection: %s", exc)
            continue
        if not CP2K_MARKER.search(text):
            continue
        names = set(PROJECT.findall(text))
        if len(names) > 1:
            raise AmbiguousProject(f"Multiple project names inside {path}; split the output first")
        name = next(iter(names), path.stem)
        groups.setdefault(name, []).append(path)
    return groups


def discover(directory):
    """List readable CP2K outputs; raise on candidate read/decode errors."""
    directory = Path(directory)
    groups = _output_groups(directory)
    return [
        Project(name, tuple(outputs), tuple(
            p for p in sorted(directory.iterdir())
            if p.is_file() and p.suffix.lower() in {".xyz", ".restart"}
            and (p.stem == name or p.name.startswith(name + "-") or p.name.startswith(name + "."))
        ))
        for name, outputs in sorted(groups.items())
    ]


def resolve_output(path, project=None):
    path = Path(path)
    if path.is_file():
        if project:
            raise KitError("--project is only valid for a directory")
        return path
    groups = _output_groups(path, skip_unreadable=bool(project))
    if project:
        groups = {project: groups[project]} if project in groups else {}
    if not groups:
        raise KitError(f"No matching CP2K output found: {path}")
    if len(groups) != 1 or len(next(iter(groups.values()))) != 1:
        choices = "; ".join(f"{name}: {', '.join(map(str, outputs))}" for name, outputs in sorted(groups.items()))
        raise AmbiguousProject(f"Ambiguous output; use --project or an explicit file path. Candidates: {choices}")
    return next(iter(groups.values()))[0]
