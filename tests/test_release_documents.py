"""Repository-only tests for the release documents (NO install, NO network).

The release passport repeats versions and fingerprints of the shipped artifacts.
Every value must come from the artifact manifest, so the passport can only be
trusted while it still mirrors `releases/manifest.json`. Drift here is the same
defect class as a stale mirror of the component manifest: a document that looks
authoritative while it carries values nobody rechecked.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PASSPORT = ROOT / "docs" / "perpl-pasport-reliza.json"
MANIFEST = ROOT / "releases" / "manifest.json"
ACQUISITION = ("archive_url", "npm_tarball", "pypi_wheel_url")


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class TestReleasePassport(unittest.TestCase):
    def setUp(self) -> None:
        self.assertTrue(MANIFEST.exists(), f"artifact manifest is absent: {MANIFEST}")
        self.assertTrue(PASSPORT.exists(), f"release passport is absent: {PASSPORT}")
        self.entries = load_json(MANIFEST)["entries"]
        self.passport = load_json(PASSPORT)

    def test_every_manifest_entry_is_in_the_passport(self):
        names = [a["name"] for a in self.passport["artifacts"]]
        self.assertEqual(names, list(self.entries))

    def test_versions_and_fingerprints_mirror_the_manifest(self):
        for artifact in self.passport["artifacts"]:
            entry = self.entries[artifact["name"]]
            with self.subTest(artifact=artifact["name"]):
                self.assertEqual(artifact["version"], entry.get("version"))
                self.assertEqual(artifact["version_status"], entry.get("version_status"))
                self.assertEqual(artifact["size_bytes"], entry.get("size_bytes"))
                self.assertEqual(artifact["sha256"], entry.get("sha256"))

    def test_source_url_points_at_the_declared_source(self):
        for artifact in self.passport["artifacts"]:
            entry = self.entries[artifact["name"]]
            expected = entry.get("source_url")
            if not expected:
                for key in ACQUISITION:
                    if entry.get(key):
                        expected = entry[key]
                        break
            with self.subTest(artifact=artifact["name"]):
                self.assertEqual(artifact["source_url"], expected)

    def test_unsigned_release_is_honest(self):
        # No tag is issued yet, so an identifier or a RELEASED status would be a
        # claim the repository cannot support.
        if self.passport["release_id"] is None:
            self.assertIn(self.passport["release_status"], ("UNKNOWN", "DRAFT"))
        else:
            self.assertEqual(self.passport["release_status"], "RELEASED")

    def test_passport_carries_no_node_values(self):
        # Node values (roles, SIDs, paths, ports) belong to the node profile.
        text = PASSPORT.read_text(encoding="utf-8")
        for marker in ("S-1-5-", "\\\\Users\\\\", "\\\\Perpl_onprem\\\\"):
            with self.subTest(marker=marker):
                self.assertNotIn(marker, text)
        self.assertIn("no_node_values", self.passport["policy"])


if __name__ == "__main__":
    unittest.main()
