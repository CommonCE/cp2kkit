"""Core-only regression checks for packaging policy and CI configuration."""

import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/check_packaging.py"
SPEC = importlib.util.spec_from_file_location("check_packaging", SCRIPT)
packaging = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(packaging)

NOTICES = [
    "THIRD_PARTY_NOTICES.md",
    "third_party/multiwfn/TERMS.md",
    "third_party/multiwfn/PROVENANCE.md",
]


class PackagingMetadataTests(unittest.TestCase):
    def test_metadata_audit(self):
        from cp2kkit import __version__

        summary = packaging.audit_metadata(ROOT)
        self.assertEqual(summary["version"], __version__)
        self.assertEqual(summary["requires_python"], ">=3.10")
        self.assertEqual(summary["dependencies"], [])
        self.assertEqual(set(summary["extras"]), {"plot", "ui", "viewer", "mcp"})
        self.assertTrue(all(summary["extras"].values()))
        self.assertEqual(summary["license_files"], NOTICES)

    def test_artifact_core_metadata(self):
        headers = (b"Name: cp2kkit\nVersion: 0.5.0\nRequires-Python: >=3.10\n"
                   b"Classifier: Environment :: Console\n"
                   b'Requires-Dist: matplotlib>=3.7; extra == "plot"\n')
        packaging._audit_core_metadata(headers, "0.5.0", "artifact metadata")
        cases = (
            (b"Requires-Dist: rich>=13.7\n", "unconditional runtime dependency"),
            (b"License: MIT\n", "unexpected License header"),
            (b"License-Expression: MIT\n", "unexpected License-Expression header"),
            (b"Classifier: License :: OSI Approved :: MIT License\n", "unexpected License :: classifier"),
        )
        for header, error in cases:
            with self.subTest(header=header), self.assertRaisesRegex(packaging.PackagingAuditError, error):
                packaging._audit_core_metadata(headers + header, "0.5.0", "artifact metadata")

    def test_toml_fallback(self):
        text = '''# Header comment
[project] # Table comment
name = 'cp2kkit'
description = "Has a # and [brackets]" # Trailing comment
escaped = "a\\\"b"
keywords = ["cp2k", 'dft']
dependencies = []
classifiers = [
    "Environment :: Console", # One classifier
    'Topic :: Scientific/Engineering :: Chemistry',
]
[project.urls]
Repository = "https://example.org/#repository"
[tool.mypy]
ignore_missing_imports = true
'''
        self.assertEqual(packaging._parse_toml_subset(text), {
            "project": {
                "name": "cp2kkit",
                "description": "Has a # and [brackets]",
                "escaped": 'a"b',
                "keywords": ["cp2k", "dft"],
                "dependencies": [],
                "classifiers": ["Environment :: Console", "Topic :: Scientific/Engineering :: Chemistry"],
                "urls": {"Repository": "https://example.org/#repository"},
            },
            "tool": {"mypy": {"ignore_missing_imports": True}},
        })
        actual = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertEqual(packaging._parse_toml_subset(actual), packaging.load_pyproject(ROOT))

    def test_toml_fallback_rejects_malformed_arrays(self):
        for text in ('dependencies = ["one" "two"]', 'dependencies = ["one",', 'dependencies = [,]'):
            with self.subTest(text=text), self.assertRaises(packaging.PackagingAuditError):
                packaging._parse_toml_subset(text)

    def test_metadata_only_cli_json(self):
        with tempfile.TemporaryDirectory() as cwd:
            result = subprocess.run([sys.executable, "-I", str(SCRIPT), "--metadata-only", "--json"],
                                    cwd=cwd, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), packaging.audit_metadata(ROOT))

    def metadata_copy(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        for name in ("pyproject.toml", "MANIFEST.in", "src/cp2kkit/__init__.py", *NOTICES):
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        return root

    def test_rejects_invalid_metadata(self):
        cases = (
            ("dependencies = []", 'dependencies = ["unconditional"]', "empty list"),
            ("dependencies = []", 'dependencies = []\nlicense = "MIT"', "license field"),
            ("classifiers = [", 'classifiers = [\n    "License :: OSI Approved :: MIT License",', "License ::"),
        )
        for old, new, error in cases:
            with self.subTest(error=error):
                root = self.metadata_copy()
                path = root / "pyproject.toml"
                path.write_text(path.read_text(encoding="utf-8").replace(old, new, 1), encoding="utf-8")
                with self.assertRaisesRegex(packaging.PackagingAuditError, error):
                    packaging.audit_metadata(root)

    def test_rejects_missing_notice(self):
        root = self.metadata_copy()
        (root / NOTICES[1]).unlink()
        with self.assertRaisesRegex(packaging.PackagingAuditError, "missing or empty notice"):
            packaging.audit_metadata(root)

    def test_rejects_mismatched_version(self):
        root = self.metadata_copy()
        source = root / "src/cp2kkit/__init__.py"
        source.write_text('__version__ = "123.456.789"\n', encoding="utf-8")
        with self.assertRaisesRegex(packaging.PackagingAuditError, "does not match"):
            packaging.audit_metadata(root)

    def test_rejects_invalid_manifest(self):
        for replacement, error in (("# prune local-notes", "explicitly prune local-notes"),
                                   ("prune local-notes\nglobal-exclude *.cube", r"exclude \*\.cube"),
                                   ("prune local-notes\nexclude *.cube", r"exclude \*\.cube")):
            with self.subTest(replacement=replacement):
                root = self.metadata_copy()
                path = root / "MANIFEST.in"
                text = path.read_text(encoding="utf-8").replace("prune local-notes", replacement)
                path.write_text(text, encoding="utf-8")
                with self.assertRaisesRegex(packaging.PackagingAuditError, error):
                    packaging.audit_metadata(root)


class PackagingWorkflowTests(unittest.TestCase):
    def test_ci_jobs_without_publication(self):
        workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        jobs = dict(re.findall(r"^  ([\w-]+):\n((?:^    .*\n|^\n)*)", workflow, re.M))
        self.assertRegex(workflow, r"(?m)^  contents: read$")
        matrix = re.search(r"(?m)^\s+python-version: (\[.*\])$", jobs["core"])
        self.assertIsNotNone(matrix)
        self.assertEqual(json.loads(matrix[1]), [f"3.{minor}" for minor in range(10, 15)])
        for command in ("compileall -q src tests scripts", "scripts/check_packaging.py --metadata-only",
                        "unittest discover -s tests", "cp2kkit --version"):
            self.assertIn(command, jobs["core"])
        self.assertIn('".[plot,ui]"', jobs["extras"])
        self.assertIn("unittest discover -s tests", jobs["extras"])
        self.assertIn('".[mcp]"', jobs["mcp"])
        self.assertIn("tests.test_agent2", jobs["mcp"])
        self.assertIn("tests.test_mcp_server", jobs["mcp"])
        self.assertIn("cp2kkit-mcp --version", jobs["mcp"])
        self.assertIn("scripts/check_packaging.py --run-sdist-tests", jobs["packaging"])
        self.assertIn("ruff check src tests scripts", jobs["optional-lint"])
        self.assertNotRegex(workflow.lower(), r"\btwine\b|pypa/gh-action-pypi-publish")
