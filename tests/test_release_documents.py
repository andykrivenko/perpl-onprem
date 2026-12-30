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

    def test_install_sources_mirror_the_manifest(self):
        # The install source layer repeats what the installer verifies before a
        # program is placed: vendor archive, PyPI wheel or npm tarball. A value
        # invented here would be a second source of truth, so every field must
        # come from the matching manifest entry.
        sources = self.passport["install_sources"]
        names = [s["name"] for s in sources]
        self.assertEqual(len(names), len(set(names)), "duplicate install source")
        for source in sources:
            entry = self.entries[source["name"]]
            with self.subTest(source=source["name"], kind=source["kind"]):
                if source["kind"] == "archive":
                    self.assertEqual(source["source_url"], entry["archive_url"])
                    self.assertEqual(source["size_bytes"], entry["archive_size_bytes"])
                    self.assertEqual(source["sha256"], entry["archive_sha256"])
                    self.assertIsNone(source["integrity"])
                elif source["kind"] == "wheel":
                    self.assertEqual(source["source_url"], entry["pypi_wheel_url"])
                    self.assertEqual(source["size_bytes"], entry["pypi_wheel_size_bytes"])
                    self.assertEqual(source["sha256"], entry["pypi_wheel_sha256"])
                    self.assertIsNone(source["integrity"])
                else:
                    self.assertEqual(source["kind"], "npm")
                    self.assertEqual(source["source_url"], entry["npm_tarball"])
                    self.assertEqual(source["integrity"], entry["npm_integrity"])
                    self.assertIsNone(source["size_bytes"])
                    self.assertIsNone(source["sha256"])

    def test_install_source_layer_stays_out_of_artifact_fields(self):
        # prefect and agentsecrets-cli install conditions are a wheel and an npm
        # integrity. Their artifact fields must be empty instead of carrying a
        # fingerprint of something else.
        by_name = {s["name"]: s for s in self.passport["install_sources"]}
        for artifact in self.passport["artifacts"]:
            if artifact["name"] in ("prefect", "agentsecrets-cli"):
                with self.subTest(artifact=artifact["name"]):
                    self.assertIsNone(artifact["size_bytes"])
                    self.assertIsNone(artifact["sha256"])
                    self.assertIn(artifact["name"], by_name)

    def test_keychain_auth_pair_comes_from_the_owner_build_lock(self):
        # The keychain-auth condition is the only pair that comes from an owner
        # build record instead of a vendor archive. It must stay equal to that
        # record, and the note must say that the mandatory rebuild is compared
        # against it rather than silently rewritten.
        lock = json.loads((ROOT / "dist" / "bundle.lock.json").read_text(encoding="utf-8-sig"))
        record = {f["name"]: f for f in lock["agentsecrets_svc_files"]}["keychain-auth.exe"]
        entry = self.entries["keychain-auth"]
        artifact = {a["name"]: a for a in self.passport["artifacts"]}["keychain-auth"]
        for doc in (entry, artifact):
            with self.subTest(doc=doc.get("note", "")[:20]):
                self.assertEqual(doc["size_bytes"], record["size"])
                self.assertEqual(doc["sha256"], record["sha256"])
        self.assertEqual(artifact["size_bytes"], 8821760)
        self.assertEqual(
            artifact["sha256"], "21CAC753787DE9FED5A442E2D8EDE3C9B9EBB7D5FE426A3F1F047BD2518725AE"
        )
        self.assertIn("20261229224009", artifact["note"])
        self.assertIn("laptop_2", artifact["note"])

    def test_passport_carries_no_node_values(self):
        # Node values (roles, SIDs, paths, ports) belong to the node profile.
        text = PASSPORT.read_text(encoding="utf-8")
        for marker in ("S-1-5-", "\\\\Users\\\\", "\\\\Perpl_onprem\\\\"):
            with self.subTest(marker=marker):
                self.assertNotIn(marker, text)
        self.assertIn("no_node_values", self.passport["policy"])


if __name__ == "__main__":
    unittest.main()
