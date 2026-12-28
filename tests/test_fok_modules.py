"""Static tests for the FOK installer modules and manifest invariants.

Ничего не устанавливается и сеть не трогается: проверяется текст модулей
(загрузка идёт по archive-полям, установленный бинарник сверяется парой
size_bytes + sha256) и форма манифеста версий.
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULES = ROOT / "installer" / "fok" / "modules"
COMMON = ROOT / "installer" / "fok" / "common.psm1"
MANIFEST = ROOT / "releases" / "manifest.json"


def module_text(name: str) -> str:
    return (MODULES / name).read_text(encoding="utf-8-sig")


def manifest_entries() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))["entries"]


class TestArchiveDownloadAlignment(unittest.TestCase):
    def test_python_downloads_archive_not_source_url(self):
        t = module_text("02-python.ps1")
        self.assertIn("Invoke-PerplDownload -Url $e.archive_url", t)
        self.assertIn("$e.archive_size_bytes", t)
        self.assertIn("$e.archive_sha256", t)
        self.assertNotIn("$e.source_url", t)

    def test_python_uses_archive_assert(self):
        self.assertIn("Assert-PerplArchiveEntry -Entry $e -Name 'python'", module_text("02-python.ps1"))

    def test_python_verifies_installed_binary(self):
        t = module_text("02-python.ps1")
        self.assertIn("Get-PerplFileHash -Path $pyExe", t)
        self.assertIn("$e.sha256.ToUpper()", t)
        self.assertIn("(Get-Item $pyExe).Length -ne $e.size_bytes", t)

    def test_node_downloads_archive_not_source_url(self):
        t = module_text("03-node.ps1")
        self.assertIn("Invoke-PerplDownload -Url $e.archive_url", t)
        self.assertIn("$e.archive_size_bytes", t)
        self.assertIn("$e.archive_sha256", t)
        self.assertNotIn("$e.source_url", t)

    def test_node_uses_archive_assert(self):
        self.assertIn("Assert-PerplArchiveEntry -Entry $e -Name 'node'", module_text("03-node.ps1"))

    def test_node_verifies_installed_binary(self):
        t = module_text("03-node.ps1")
        self.assertIn("Get-PerplFileHash -Path $nodeExe", t)
        self.assertIn("$e.sha256.ToUpper()", t)
        self.assertIn("(Get-Item $nodeExe).Length -ne $e.size_bytes", t)

    def test_ngrok_has_no_source_url_fallback(self):
        t = module_text("05-ngrok.ps1")
        self.assertNotIn("$e.source_url", t)
        self.assertIn("$e.archive_url", t)

    def test_ngrok_unpacks_archive_and_verifies_binary(self):
        t = module_text("05-ngrok.ps1")
        self.assertIn("Expand-Archive -Path $zip -DestinationPath $unpack -Force", t)
        self.assertIn("ngrok.exe из архива не совпал с манифестом", t)
        self.assertIn("$e.archive_sha256", t)

    def test_common_defines_and_exports_archive_assert(self):
        t = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("function Assert-PerplArchiveEntry {", t)
        self.assertIn("Assert-PerplManifestEntry, Assert-PerplArchiveEntry", t)

    def test_archive_assert_requires_all_four_fields(self):
        t = COMMON.read_text(encoding="utf-8-sig")
        block = t.split("function Assert-PerplArchiveEntry {", 1)[1].split("\n}", 1)[0]
        for field in ("version", "archive_url", "archive_size_bytes", "archive_sha256"):
            self.assertIn("'" + field + "'", block)

class TestManifestArchiveShape(unittest.TestCase):
    def test_archive_triplet_complete(self):
        for name, e in manifest_entries().items():
            if not e.get("archive_url"):
                continue
            self.assertIsInstance(e.get("archive_size_bytes"), int, name)
            self.assertGreater(e["archive_size_bytes"], 0, name)
            sha = e.get("archive_sha256") or ""
            self.assertRegex(sha, re.compile(r"^[0-9A-F]{64}$"), name)

    def test_binary_pair_consistent(self):
        for name, e in manifest_entries().items():
            has_size = e.get("size_bytes") is not None
            has_sha = e.get("sha256") is not None
            self.assertEqual(has_size, has_sha, name)
            if has_sha:
                self.assertRegex(e["sha256"], re.compile(r"^[0-9A-F]{64}$"), name)
