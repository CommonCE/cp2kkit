"""Audit cp2kkit metadata and verify offline builds without touching the source tree."""

import argparse
import configparser
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from email.parser import Parser
from pathlib import Path, PurePosixPath


class PackagingAuditError(ValueError):
    """A packaging requirement was not met."""


ROOT = Path(__file__).resolve().parents[1]
NOTICES = [
    "THIRD_PARTY_NOTICES.md",
    "third_party/multiwfn/TERMS.md",
    "third_party/multiwfn/PROVENANCE.md",
]
EXTRAS = ("plot", "ui", "viewer", "mcp")
ENTRY_POINTS = {
    "cp2kkit": "cp2kkit.cli:main",
    "cp2kkit-mcp": "cp2kkit.mcp_server:main",
}
SMOKE_FIXTURES = (
    "tests/fixtures/normal.out",
    "tests/fixtures/truncated.out",
    "examples/vibration-contract/water.xyz",
)
STAGING_EXCLUDES = (
    ".git", ".venv", "build", "dist", "*.egg-info", "__pycache__",
    "local-notes", "test-workspace",
)
_VALUE_TOKEN = re.compile(r'''"(?:[^"\\]|\\.)*"|'[^']*'|#[^\n]*|true\b|false\b|\S''')


def _require(condition, message):
    if not condition:
        raise PackagingAuditError(message)


def _parse_toml_subset(text: str) -> dict:
    """Read bare keys/tables, basic and literal strings, booleans, and string arrays.

    Basic strings use the JSON-compatible escapes needed by this project. Reject
    unsupported syntax rather than guessing at values on Python 3.10.
    """
    document = table = {}
    pending = None
    array = []
    needs_item = True
    declared = set()
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        error = f"unsupported or malformed pyproject.toml syntax at line {number}"
        if pending is None:
            header = re.fullmatch(r"\[([\w-]+(?:\.[\w-]+)*)\]\s*(?:#.*)?", line, re.ASCII)
            if header:
                section = header[1]
                _require(section not in declared, error)
                declared.add(section)
                table = document
                for part in section.split("."):
                    table = table.setdefault(part, {})
                    _require(isinstance(table, dict), error)
                continue
            assignment = re.fullmatch(r"([\w-]+)\s*=\s*(.+)", line, re.ASCII)
            _require(assignment is not None, error)
            key, line = assignment.groups()
            _require(key not in table, error)
        tokens = [token for token in _VALUE_TOKEN.findall(line) if not token.startswith("#")]

        def string(token):
            if len(token) >= 2 and token[0] == token[-1] == "'":
                return token[1:-1]
            _require(len(token) >= 2 and token[0] == token[-1] == '"', error)
            try:
                return json.loads(token)
            except ValueError as exc:
                raise PackagingAuditError(error) from exc

        if pending is None:
            _require(tokens, error)
            if tokens[0] != "[":
                _require(len(tokens) == 1, error)
                token = tokens[0]
                table[key] = token == "true" if token in ("true", "false") else string(token)
                continue
            pending, array, needs_item = key, [], True
            tokens = tokens[1:]
        for index, token in enumerate(tokens):
            if token == "]":
                _require(index == len(tokens) - 1, error)
                table[pending] = array
                pending = None
            elif needs_item:
                array.append(string(token))
                needs_item = False
            else:
                _require(token == ",", error)
                needs_item = True
    _require(pending is None, "unterminated string array in pyproject.toml")
    return document


def load_pyproject(root: Path) -> dict:
    """Load project TOML, with a dependency-free fallback for Python 3.10."""
    try:
        text = (root / "pyproject.toml").read_text(encoding="utf-8")
        try:
            from tomllib import loads
        except ImportError:
            try:
                from tomli import loads
            except ImportError:
                loads = _parse_toml_subset
        return loads(text)
    except (OSError, ValueError) as exc:
        raise PackagingAuditError(f"cannot read pyproject.toml: {exc}") from exc


def _table(container, key):
    value = container.get(key)
    _require(isinstance(value, dict), f"missing or invalid [{key}] table")
    return value


def _strings(value):
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _audit_manifest(root):
    directives = [shlex.split(line, comments=True) for line in
                  (root / "MANIFEST.in").read_text(encoding="utf-8").splitlines()]
    for directory in ("local-notes", "test-workspace"):
        _require(["prune", directory] in directives, f"MANIFEST.in must explicitly prune {directory}")
    includes = set()
    for rule in directives:
        if rule[:1] in (["exclude"], ["global-exclude"]):
            _require("*.cube" not in rule[1:], "MANIFEST.in must not exclude *.cube")
        if rule[:1] == ["include"]:
            includes.update(rule[1:])
        elif rule[:1] == ["recursive-include"] and len(rule) >= 3:
            includes.add(rule[1])
    required = {"AGENTS.md", "CHANGELOG.md", ".gitignore", "docs", "examples", "tests",
                "tests/fixtures", "third_party", ".github", "scripts"}
    missing = required - includes
    _require(not missing, f"MANIFEST.in missing inclusions: {', '.join(sorted(missing))}")


def audit_metadata(root: Path) -> dict:
    """Check packaging policy without building or importing the runtime package."""
    config = load_pyproject(root)
    build = _table(config, "build-system")
    _require(build.get("build-backend") == "setuptools.build_meta", "unexpected build backend")
    requirements = build.get("requires")
    _require(_strings(requirements) and "setuptools>=77" in requirements,
             "build-system.requires must include setuptools>=77")
    project = _table(config, "project")
    _require(project.get("name") == "cp2kkit", "project.name must be cp2kkit")
    version = project.get("version")
    _require(isinstance(version, str) and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version),
             "project.version must have the form A.B.C")
    _require(project.get("requires-python") == ">=3.10", "requires-python must be >=3.10")
    _require(project.get("dependencies") == [], "project.dependencies must be an empty list")
    _require("license" not in project, "project must not declare a license field")
    classifiers = project.get("classifiers", [])
    _require(_strings(classifiers) and not any(c.startswith("License ::") for c in classifiers),
             "project classifiers must be strings with no License :: classifier")
    _require(project.get("license-files") == NOTICES, "unexpected project.license-files")
    extras = _table(project, "optional-dependencies")
    for name in EXTRAS:
        values = extras.get(name)
        _require(_strings(values) and values and all(v.strip() for v in values),
                 f"missing or empty optional extra: {name}")
    scripts = _table(project, "scripts")
    for name, target in ENTRY_POINTS.items():
        _require(scripts.get(name) == target, f"unexpected console entry point for {name}")
    urls = _table(project, "urls")
    for name in ("Repository", "Issues", "Changelog"):
        url = urls.get(name)
        _require(isinstance(url, str) and url.startswith("https://"), f"missing HTTPS URL: {name}")
    try:
        source = (root / "src/cp2kkit/__init__.py").read_text(encoding="utf-8")
        versions = re.findall(r'''^__version__\s*=\s*(["'])([^"'\r\n]+)\1[ \t]*$''', source, re.M)
        _require(len(versions) == 1 and versions[0][1] == version,
                 "project.version does not match cp2kkit.__version__")
        for name in NOTICES:
            path = root / name
            _require(path.is_file() and path.stat().st_size > 0, f"missing or empty notice: {name}")
        _audit_manifest(root)
    except PackagingAuditError:
        raise
    except (OSError, ValueError) as exc:
        raise PackagingAuditError(f"cannot audit source metadata: {exc}") from exc
    return {"name": "cp2kkit", "version": version, "requires_python": project["requires-python"],
            "dependencies": [], "extras": {name: extras[name] for name in EXTRAS},
            "license_files": list(NOTICES)}


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _audit_core_metadata(data, version, label):
    metadata = Parser().parsestr(data.decode("utf-8"))
    for key, value in (("Name", "cp2kkit"), ("Version", version), ("Requires-Python", ">=3.10")):
        _require(metadata.get_all(key) == [value], f"{label}: unexpected {key}")
    for key in ("License", "License-Expression"):
        _require(key not in metadata, f"{label}: unexpected {key} header")
    _require(not any(c.startswith("License ::") for c in metadata.get_all("Classifier", [])),
             f"{label}: unexpected License :: classifier")
    for requirement in metadata.get_all("Requires-Dist", []):
        _, separator, marker = requirement.partition(";")
        _require(separator and re.search(r"\bextra\s*==", marker),
                 f"{label}: unconditional runtime dependency: {requirement}")


def _member_path(name):
    path = PurePosixPath(name)
    _require(path.parts and not path.is_absolute() and ".." not in path.parts
             and "\\" not in name and ":" not in name, f"unsafe archive path: {name}")
    return path


def _audit_sdist(sdist, extracted, version, hashes):
    forbidden = {"local-notes", "test-workspace", ".venv", "__pycache__", "build", "dist",
                 "private-sentinel.txt", "scratch-sentinel.txt", "WAVECAR", "CHGCAR"}
    required = {"pyproject.toml", "README.md", "MANIFEST.in", "CHANGELOG.md", "AGENTS.md",
                ".gitignore", "tests/fixtures/cp2kkit-diff-angstrom.cube", ".github/workflows/ci.yml",
                "scripts/check_packaging.py", "PKG-INFO", *SMOKE_FIXTURES, *hashes}
    with tarfile.open(sdist, "r:gz") as archive:
        members = archive.getmembers()
        files, seen, roots = {}, set(), set()
        for member in members:
            path = _member_path(member.name)
            _require(member.isdir() or member.isfile(), f"unsupported sdist member: {path}")
            _require(path not in seen, f"duplicate sdist member: {path}")
            seen.add(path)
            roots.add(path.parts[0])
            _require(not forbidden.intersection(path.parts) and not any(
                Path(part).suffix in {".pyc", ".pyo", ".wfn", ".chk"} for part in path.parts),
                f"forbidden sdist member: {path}")
            if member.isfile():
                _require(len(path.parts) > 1, f"sdist file has no package directory: {path}")
                files[PurePosixPath(*path.parts[1:]).as_posix()] = member
        _require(len(roots) == 1, "sdist must have one top-level package directory")
        missing = required - files.keys()
        _require(not missing, f"missing sdist files: {', '.join(sorted(missing))}")

        def read(name):
            with archive.extractfile(files[name]) as handle:
                return handle.read()

        for name, digest in hashes.items():
            _require(_sha(read(name)) == digest, f"sdist content differs from source: {name}")
        _audit_core_metadata(read("PKG-INFO"), version, "sdist PKG-INFO")
        # Paths and member types are checked above even on Python without data filters.
        options = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
        archive.extractall(extracted, **options)
    return extracted / next(iter(roots)), len(members)


def _audit_wheel(wheel, version, hashes):
    forbidden = {"tests", "docs", "examples", "scripts", ".github", "local-notes",
                 "test-workspace", "__pycache__"}
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        _require(len(set(names)) == len(names), "duplicate wheel members")
        for name in names:
            _require(not forbidden.intersection(_member_path(name).parts), f"forbidden wheel member: {name}")
        metadata = [name for name in names if re.fullmatch(r"[^/]+\.dist-info/METADATA", name)]
        _require(len(metadata) == 1, "wheel must have one dist-info/METADATA file")
        dist_info = metadata[0].rsplit("/", 1)[0]
        _audit_core_metadata(archive.read(metadata[0]), version, "wheel METADATA")
        for name, digest in hashes.items():
            member = f"{dist_info}/licenses/{name}" if name in NOTICES else name.removeprefix("src/")
            _require(_sha(archive.read(member)) == digest, f"wheel content differs from source: {member}")
        entries = configparser.ConfigParser(interpolation=None)
        entries.read_string(archive.read(f"{dist_info}/entry_points.txt").decode("utf-8"))
        for name, target in ENTRY_POINTS.items():
            _require(entries.get("console_scripts", name, fallback=None) == target,
                     f"wheel console entry point {name} is missing or incorrect")
        return len(names)


def _run(argv, *, cwd, env, label, expected=0):
    result = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True,
                            encoding="utf-8", errors="replace")
    if expected is not None and result.returncode != expected:
        output = result.stderr.strip() or result.stdout.strip()
        lines = [line.strip()[:160] for line in output.splitlines() if line.strip()]
        detail = " | ".join(lines[-6:])
        message = f"{label}: expected exit {expected}, got {result.returncode}"
        raise PackagingAuditError(f"{message}: {detail}" if detail else message)
    return result


def _artifact(directory, pattern):
    artifacts = sorted(directory.glob(pattern))
    _require(len(artifacts) == 1, f"expected exactly one build artifact matching {pattern}")
    return artifacts[0]


def _install_wheel(py, wheel, venv, installer, env):
    scripts = venv / ("Scripts" if os.name == "nt" else "bin")
    venv_py = scripts / ("python.exe" if os.name == "nt" else "python")
    args = {"cwd": venv.parent, "env": env}
    if installer == "auto":
        created = _run([py, "-m", "venv", str(venv)], label="venv creation", expected=None, **args)
        if created.returncode == 0 and venv_py.is_file():
            pip = _run([str(venv_py), "-m", "pip", "--version"], label="pip check", expected=None, **args)
            if pip.returncode == 0:
                installer = "pip"
        if installer == "auto":
            if venv.exists():
                shutil.rmtree(venv)
            installer = "uv"
    elif installer == "pip":
        _run([py, "-m", "venv", str(venv)], label="venv creation with pip", **args)
    if installer == "uv":
        uv = shutil.which("uv")
        _require(uv is not None, "uv is not available; install uv or use Python with working venv/ensurepip")
        _run([py, "-m", "venv", "--without-pip", str(venv)], label="venv creation without pip", **args)
        command = [uv, "pip", "install", "--offline", "--no-deps", "--python", str(venv_py), str(wheel)]
    else:
        command = [str(venv_py), "-m", "pip", "install", "--no-index", "--no-deps", str(wheel)]
    _run(command, label=f"offline wheel installation with {installer}", **args)
    console = scripts / ("cp2kkit.exe" if os.name == "nt" else "cp2kkit")
    mcp_console = scripts / ("cp2kkit-mcp.exe" if os.name == "nt" else "cp2kkit-mcp")
    return str(venv_py), str(console), str(mcp_console), installer


def _smoke(root, work, venv, py, console, mcp_console, version, env):
    work.mkdir()
    hashes = {}
    for name in SMOKE_FIXTURES:
        copied = Path(shutil.copyfile(root / name, work / Path(name).name))
        hashes[copied] = _sha(copied.read_bytes())
    args = {"cwd": work, "env": env}
    _run([py, "-I", "-c", """
import importlib.metadata
import importlib.util
from pathlib import Path
import sys
import cp2kkit

assert Path(cp2kkit.__file__).resolve().is_relative_to(Path(sys.argv[1]).resolve()), cp2kkit.__file__
assert importlib.metadata.version('cp2kkit') == sys.argv[2], 'incorrect installed metadata version'
for name in ('matplotlib', 'rich', 'mcp'):
    assert importlib.util.find_spec(name) is None, f'unexpected optional dependency: {name}'
""", str(venv), version], label="isolated wheel import", **args)
    for label, command in (("console version", [console]), ("module version", [py, "-m", "cp2kkit"])):
        result = _run([*command, "--version"], label=label, **args)
        _require(result.stdout.strip() == f"cp2kkit {version}", f"{label}: unexpected output")
    mcp_ver = _run([mcp_console, "--version"], label="mcp console version", **args)
    _require(mcp_ver.stdout.strip().startswith(f"cp2kkit-mcp {version} "),
             "mcp console version: unexpected output")
    mcp_missing = _run([mcp_console, "--workspace", str(work.resolve())],
                       label="mcp without extra", expected=6, **args)
    _require(mcp_missing.stdout == "" and "cp2kkit[mcp]" in mcp_missing.stderr,
             "mcp without extra: expected clean stdout and stderr diagnostic")
    parsed = json.loads(_run([console, "parse", "normal.out"], label="parse smoke", **args).stdout)
    _require(isinstance(parsed, dict) and parsed.get("schema_version") == "0.1.0",
             "parse smoke: unexpected exchange schema")
    _run([console, "report", "normal.out", "--strict"], label="strict normal report", **args)
    _run([console, "report", "truncated.out", "--strict"], label="strict truncated report", expected=7, **args)
    _run([console, "plot", "normal.out", "-o", "plot.png"], label="plot without extras", expected=6, **args)
    _require(not (work / "plot.png").exists(), "plot without extras created plot.png")
    _run([console, "generate-input", "water.xyz", "-o", "water.inp", "--periodic", "NONE"],
         label="input generation smoke", **args)
    output = work / "water.inp"
    _require(output.is_file() and output.stat().st_size > 0, "input generation did not create water.inp")
    for path, digest in hashes.items():
        _require(_sha(path.read_bytes()) == digest, f"smoke input changed: {path.name}")
    return ["isolated_import", "console_version", "module_version", "mcp_console_version",
            "mcp_missing_extra", "parse_schema", "strict_normal",
            "strict_truncated", "plot_missing_extra", "generate_input", "inputs_unchanged"]


def build_and_verify(root: Path, *, run_sdist_tests: bool = False, installer: str = "auto",
                     python_executable: str | None = None) -> dict:
    """Build both artifacts offline and smoke-test an isolated wheel installation."""
    summary = audit_metadata(root)
    _require(installer in {"auto", "pip", "uv"}, f"unknown installer: {installer}")
    py = python_executable or sys.executable
    # Resolve relative executable paths before changing cwd, but do not resolve
    # symlinks: the interpreter path can determine which virtualenv is used.
    if os.path.dirname(py):
        py = os.path.abspath(py)
    version = summary["version"]
    root = root.resolve()
    try:
        temp_parent = Path(tempfile.gettempdir()).resolve()
        _require(not temp_parent.is_relative_to(root), "choose a temporary directory outside the source tree")
        with tempfile.TemporaryDirectory(prefix="cp2kkit-pkg-check-", dir=temp_parent) as temporary:
            work = Path(temporary).resolve()
            stage, extracted = work / "src-stage", work / "sdist-extracted"
            shutil.copytree(root, stage, ignore=shutil.ignore_patterns(*STAGING_EXCLUDES))
            for name in ("local-notes/private-sentinel.txt", "test-workspace/scratch-sentinel.txt"):
                sentinel = stage / name
                sentinel.parent.mkdir()
                sentinel.write_text("Packaging exclusion sentinel.\n", encoding="utf-8")
            sources = sorted(path.relative_to(root).as_posix()
                             for path in (root / "src/cp2kkit").rglob("*.py")
                             if "__pycache__" not in path.relative_to(root).parts and path.is_file())
            hashes = {name: _sha((root / name).read_bytes()) for name in [*NOTICES, *sources]}
            # Ignore installer overrides such as PIP_TARGET and isolate caches.
            env = {key: value for key, value in os.environ.items() if not key.startswith(("PIP_", "UV_"))}
            for variable in ("PYTHONPATH", "PYTHONHOME", "PYTHONPYCACHEPREFIX", "PYTHONOPTIMIZE"):
                env.pop(variable, None)
            env.update(PYTHONNOUSERSITE="1", NO_COLOR="1", PIP_CONFIG_FILE=os.devnull,
                       PIP_NO_CACHE_DIR="1", PIP_DISABLE_PIP_VERSION_CHECK="1", UV_NO_CONFIG="1",
                       UV_CACHE_DIR=str(work / "uv-cache"))
            # Leave the caller's temp paths intact for tests that check wrapped TUI text.
            artifact_env = dict(env, TMPDIR=str(work), TMP=str(work), TEMP=str(work))

            def build(method, cwd, directory):
                directory.mkdir()
                command = f"import sys, setuptools.build_meta as bm; print(bm.{method}(sys.argv[1]))"
                _run([py, "-c", command, str(directory)], cwd=cwd, env=artifact_env,
                     label=f"{method} (requires setuptools>=77 in the selected Python)")

            sdist_dir, wheel_dir = work / "sdist", work / "wheel"
            build("build_sdist", stage, sdist_dir)
            sdist = _artifact(sdist_dir, "*.tar.gz")
            package, sdist_count = _audit_sdist(sdist, extracted, version, hashes)
            if run_sdist_tests:
                _run([py, "-m", "unittest", "discover", "-s", "tests"], cwd=package,
                     env={**env, "PYTHONPATH": str(package / "src")}, label="extracted sdist tests")
            build("build_wheel", package, wheel_dir)
            wheel = _artifact(wheel_dir, "*.whl")
            wheel_count = _audit_wheel(wheel, version, hashes)
            venv = work / "clean-venv"
            venv_py, console, mcp_console, used = _install_wheel(py, wheel, venv, installer, artifact_env)
            smoke = _smoke(root, work / "smoke-work", venv, venv_py, console, mcp_console, version, artifact_env)
            return {**summary, "sdist": {"filename": sdist.name, "member_count": sdist_count},
                    "wheel": {"filename": wheel.name, "member_count": wheel_count},
                    "sdist_tests_run": run_sdist_tests, "installer": used, "smoke_checks": smoke}
    except PackagingAuditError:
        raise
    except (OSError, ValueError, KeyError, EOFError, configparser.Error, tarfile.TarError, zipfile.BadZipFile) as exc:
        raise PackagingAuditError(f"packaging verification failed: {exc}") from exc


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="source repository or extracted sdist")
    parser.add_argument("--metadata-only", action="store_true", help="skip builds and installation")
    parser.add_argument("--run-sdist-tests", action="store_true", help="test the extracted source distribution")
    parser.add_argument("--installer", choices=("auto", "pip", "uv"), default="auto")
    parser.add_argument("--python", metavar="PATH", help="Python for builds, tests, and venv creation")
    parser.add_argument("--json", action="store_true", help="emit a JSON summary")
    args = parser.parse_args(argv)
    try:
        if args.metadata_only:
            summary = audit_metadata(args.root)
        else:
            summary = build_and_verify(args.root, run_sdist_tests=args.run_sdist_tests,
                                       installer=args.installer, python_executable=args.python)
    except PackagingAuditError as exc:
        print(f"Packaging audit failed: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(summary, indent=2, sort_keys=True))
    else:
        print(f"cp2kkit {summary['version']}: metadata audit passed")
        if not args.metadata_only:
            print(f"Verified {summary['sdist']['filename']} and {summary['wheel']['filename']}; "
                  f"clean-venv smoke checks passed using {summary['installer']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
