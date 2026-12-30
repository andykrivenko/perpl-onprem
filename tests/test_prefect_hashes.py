"""Tests for the hashed Prefect requirements tree and module 08 install rules.

Nothing is installed and the network is not touched: the requirements file is
checked for the shape pip --require-hashes demands, and the module text is
checked for the command and for the pre-pip hash check that gives a node-side
refusal a clear message before a venv is created.
"""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULES = ROOT / "installer" / "fok" / "modules"
REQUIREMENTS = ROOT / "requirements" / "prefect.txt"
GENERATOR = ROOT / "tools" / "gen-prefect-hashes.py"


def module_text(name: str) -> str:
    return (MODULES / name).read_text(encoding="utf-8-sig")


class TestPrefectRequirementsLock(unittest.TestCase):
    def test_requirements_lock_the_whole_tree(self):
        # pip --require-hashes refuses a tree where any requirement lacks a
        # hash, so every package line must carry at least one sha256 and no
        # range may stay open.
        raw = REQUIREMENTS.read_bytes()
        self.assertTrue(all(byte < 128 for byte in raw), "requirements file is not ASCII")
        text = raw.decode("ascii")
        packages = []
        hashes = 0
        for line in text.split("\n"):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.startswith("--hash=sha256:"):
                digest = stripped[len("--hash=sha256:"):].rstrip(" \\")
                self.assertRegex(digest, r"^[0-9a-f]{64}$")
                hashes += 1
                continue
            self.assertTrue(line.endswith(" \\"), f"requirement without continuation: {line}")
            name, _, version = stripped.rstrip(" \\").partition("==")
            self.assertRegex(name, r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
            self.assertRegex(version, r"^[0-9][^\s]*$")
            packages.append(name)
        self.assertEqual(len(packages), len(set(packages)), "duplicate pin in the tree")
        self.assertGreaterEqual(len(packages), 100, "tree looks truncated")
        self.assertGreaterEqual(hashes, len(packages), "a package carries no hash")
        self.assertEqual(packages.count("prefect"), 1)
        self.assertIn("prefect==3.9.8", text)
        self.assertNotIn(">=", text)
        self.assertNotIn("~=", text)


class TestPrefectModuleHashes(unittest.TestCase):
    def test_module_installs_the_venv_with_require_hashes(self):
        t = module_text("08-prefect.ps1")
        self.assertIn("--require-hashes", t)
        self.assertIn("--require-hashes", t)
        self.assertIn("pip install --no-input --disable-pip-version-check --requirement", t)

    def test_module_refuses_a_tree_without_hashes_before_pip_runs(self):
        t = module_text("08-prefect.ps1")
        self.assertIn("pin lines without hashes", t)
        self.assertIn("carries no --hash=sha256 lines", t)
        self.assertIn("tools/gen-prefect-hashes.py", t)
        self.assertLess(t.index("carries no --hash=sha256 lines"), t.index("-m pip install"))

    def test_generator_is_ascii_and_deterministic(self):
        raw = GENERATOR.read_bytes()
        self.assertTrue(all(byte < 128 for byte in raw), "generator is not ASCII")
        text = raw.decode("ascii")
        self.assertIn("pypi.org/pypi/", text)
        self.assertIn("--check", text)
        self.assertIn("win_amd64", text)
        self.assertIn("no silent lock is allowed", text)


if __name__ == "__main__":
    unittest.main()
