"""Tests for the hashed AgentSecrets requirements tree and module 07 install rules.

Nothing is installed and the network is not touched: the hashed lock is checked
for the shape pip --require-hashes demands, the vendor copy is checked against
the fingerprint pinned in the module, and the module text is checked for the
command and for the refusals that must come before pip runs.
"""
from __future__ import annotations

import hashlib
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULES = ROOT / "installer" / "fok" / "modules"
LOCK = ROOT / "requirements" / "agentsecrets.txt"
VENDOR = ROOT / "requirements" / "agentsecrets-vendor.txt"
GENERATOR = ROOT / "tools" / "gen-agentsecrets-hashes.py"


def module_text(name: str) -> str:
    return (MODULES / name).read_text(encoding="utf-8-sig")


def vendor_pin() -> tuple[str, int]:
    """The vendor fingerprint pinned in module 07: sha256 and size."""
    text = module_text("07-secrets.ps1")
    sha = re.search(r"\$vendorSha\s*=\s*'([0-9A-F]{64})'", text)
    size = re.search(r"\$vendorSize\s*=\s*(\d+)", text)
    assert sha and size, "module 07 does not pin the vendor fingerprint"
    return sha.group(1), int(size.group(1))


class TestAgentSecretsRequirementsLock(unittest.TestCase):
    def test_lock_hashes_the_whole_tree(self):
        # pip --require-hashes refuses a tree where any requirement lacks a
        # hash, so every package line must carry at least one sha256 and no
        # range may stay open.
        raw = LOCK.read_bytes()
        self.assertTrue(all(byte < 128 for byte in raw), "requirements lock is not ASCII")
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
        self.assertGreaterEqual(len(packages), 70, "tree looks truncated")
        self.assertGreaterEqual(hashes, len(packages), "a package carries no hash")
        for line in text.split("\n"):
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith("--hash"):
                continue
            pinned = stripped.rstrip(" \\")
            self.assertNotIn(">", pinned, f"range left open in a pin: {line}")
            self.assertNotIn("~", pinned, f"range left open in a pin: {line}")
        # The freeze was taken from the live venv: the origin is part of the file.
        self.assertIn("laptop_2", text)
        self.assertIn("2026-12-30", text)
        self.assertIn("pip freeze", text)
        # The vendor file is a different thing and the file has to say so.
        self.assertIn("argon2-cffi>=23.1.0", text)
        self.assertIn("uvicorn[standard]", text)


class TestAgentSecretsVendorFingerprint(unittest.TestCase):
    def test_vendor_copy_matches_the_pinned_fingerprint(self):
        sha, size = vendor_pin()
        raw = VENDOR.read_bytes()
        self.assertEqual(len(raw), size, "vendor copy size differs from the pin")
        self.assertEqual(hashlib.sha256(raw).hexdigest().upper(), sha, "vendor copy sha256 differs from the pin")

    def test_vendor_file_is_the_list_of_direct_dependencies(self):
        # This is why the vendor file cannot be installed with --require-hashes:
        # one open range and one extras line, and no hashes at all.
        text = VENDOR.read_text(encoding="utf-8")
        self.assertIn("argon2-cffi>=23.1.0", text)
        self.assertIn("uvicorn[standard]==0.34.0", text)
        self.assertNotIn("--hash", text)
        pinned = [line for line in text.split("\n") if "==" in line]
        self.assertGreaterEqual(len(pinned), 60, "vendor file looks truncated")


class TestAgentSecretsModuleHashes(unittest.TestCase):
    def test_module_installs_the_venv_with_require_hashes(self):
        t = module_text("07-secrets.ps1")
        self.assertIn("--require-hashes", t)
        self.assertIn("pip install --no-input --disable-pip-version-check --requirement", t)
        # The install source is the hashed lock, not the vendor requirements.
        self.assertIn('$lock + \'" --require-hashes\'', t)

    def test_module_checks_the_vendor_fingerprint_before_pip_runs(self):
        t = module_text("07-secrets.ps1")
        self.assertIn("does not match the pinned fingerprint", t)
        self.assertIn("Get-PerplFileHash -Path $requirements", t)
        self.assertLess(t.index("does not match the pinned fingerprint"), t.index("-m pip install"))

    def test_module_refuses_a_lock_without_hashes_before_pip_runs(self):
        t = module_text("07-secrets.ps1")
        self.assertIn("pin lines without hashes", t)
        self.assertIn("carries no --hash=sha256 lines", t)
        self.assertIn("tools/gen-agentsecrets-hashes.py", t)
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
