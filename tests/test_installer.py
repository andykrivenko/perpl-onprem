"""Synthetic-data tests for the Perpl_onprem installer (NO install, NO network).

These are the NEW tests. They run against in-memory stores and a fake runner,
so nothing is installed and no network is touched. Downloaded artifacts are
verified against the manifest's trusted checksums.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from unittest import mock
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from installer import layout as layout_mod  # noqa: E402
from installer import verify  # noqa: E402
from installer.manifest import (  # noqa: E402
    PYTHON_BUILD_SHA256,
    Component,
    component_by_name,
    load_manifest,
    python_asset_name,
    python_download_url,
    python_sha256_matches,
    unverified_components,
)
from installer.ngrok import (  # noqa: E402
    config_restricts_tools,
    ngrok_enabled,
    policy_template_has_no_secret,
    render_ngrok_policy,
)
from installer.runner import FakeRunner  # noqa: E402
from installer.secrets import MemorySecretStore, make_store, redact  # noqa: E402
from installer.state import (  # noqa: E402
    is_done,
    load_journal,
    record,
    reset_releases,
    rollback_order,
    save_journal,
)
from installer.steps import (  # noqa: E402
    STEPS,
    load_env,
    opencode_loopback_config,
    prefect_run_wrapper,
    run_steps,
)

FAKE = b"FAKE"
FAKE_SHA = verify.sha256_of_bytes(FAKE)


def synthetic_manifest():
    """Real manifest, but node/opencode integrity matches the FakeRunner content."""
    out = []
    for c in load_manifest():
        if c.name in ("node", "opencode"):
            c = replace(c, integrity={"method": "sha256", "value": FAKE_SHA})
        out.append(c)
    return out


class TempLayout(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.layout = layout_mod.Layout(Path(self.tmp.name) / "perpl_onprem")

    def tearDown(self):
        self.tmp.cleanup()


class TestLayoutSeparation(TempLayout):
    def test_four_trees_separate(self):
        self.assertEqual(self.layout.releases, self.layout.root / "releases")
        self.assertEqual(self.layout.config, self.layout.root / "config")
        self.assertEqual(self.layout.state, self.layout.root / "state")
        self.assertEqual(self.layout.data, self.layout.root / "data")

    def test_ensure_dirs(self):
        self.layout.ensure_dirs()
        for d in self.layout.top_dirs().values():
            self.assertTrue(d.exists())

    def test_data_is_protected(self):
        self.assertIn("data", layout_mod.PROTECTED_TOP_DIRS)

    def test_clean_before_apply(self):
        self.assertTrue(self.layout.is_clean())


class TestManifest(unittest.TestCase):
    def test_required_components_present(self):
        names = {c.name for c in load_manifest()}
        for n in ("python", "node", "prefect", "opencode", "opencode-mcp", "mcp-proxy"):
            self.assertIn(n, names)

    def test_no_unverified_required(self):
        # every required component now has a trusted integrity proof
        self.assertEqual(unverified_components(load_manifest()), [])

    def test_binaries_have_sha256(self):
        node = component_by_name(load_manifest(), "node")
        opencode = component_by_name(load_manifest(), "opencode")
        self.assertEqual(node.integrity["method"], "sha256")
        self.assertEqual(opencode.integrity["method"], "sha256")
        self.assertEqual(len(node.integrity["value"]), 64)

    def test_python_is_sha256(self):
        py = component_by_name(load_manifest(), "python")
        self.assertEqual(py.integrity["method"], "sha256")
        self.assertEqual(len(py.integrity["value"]), 64)
        self.assertEqual(py.integrity["value"], PYTHON_BUILD_SHA256)
        self.assertEqual(py.version, "3.13.18")
        self.assertEqual(py.source, python_download_url())

    def test_python_no_msi(self):
        py = component_by_name(load_manifest(), "python")
        self.assertNotIn("installer-per-user", py.install.get("method", ""))
        self.assertNotIn(".exe", py.source)
        self.assertIn("install_only.tar.gz", py.source)

    def test_opencode_mcp_pinned(self):
        c = component_by_name(load_manifest(), "opencode-mcp")
        self.assertEqual(c.integrity["method"], "pkg")
        self.assertEqual(c.integrity["value"], "4.0.0")

    def test_components_json_mirrors_the_authoritative_manifest(self):
        # manifests/components.json ships in the package and nothing reads it at
        # run time, so it can only be trusted while it equals installer/manifest.py.
        # Drift here once carried a wrong integrity proof: opencode had no proof at
        # all and opencode-mcp labelled an npm sha1 shasum as sha256.
        path = Path(__file__).resolve().parents[1] / "manifests" / "components.json"
        self.assertTrue(path.exists(), f"mirror manifest is absent: {path}")
        authoritative = load_manifest()
        mirrored = load_manifest(path)
        self.assertEqual([c.name for c in mirrored], [c.name for c in authoritative])
        for want, got in zip(authoritative, mirrored):
            with self.subTest(component=want.name):
                self.assertEqual(got.version, want.version)
                self.assertEqual(got.kind, want.kind)
                self.assertEqual(got.source, want.source)
                self.assertEqual(got.install, want.install)
                self.assertEqual(got.integrity, want.integrity)
                self.assertEqual(got.required, want.required)


class TestPythonBuildStandalone(unittest.TestCase):
    def test_asset_name_format(self):
        name = python_asset_name()
        self.assertEqual(name, "cpython-3.13.18+20261215-x86_64-pc-windows-msvc-install_only.tar.gz")
        self.assertTrue(name.startswith("cpython-3.13."))
        self.assertTrue(name.endswith("install_only.tar.gz"))

    def test_download_url_matches_pin(self):
        url = python_download_url()
        self.assertIn("astral-sh/python-build-standalone", url)
        self.assertIn("/releases/download/20261215/", url)
        self.assertTrue(url.endswith(python_asset_name()))

    def test_sha256_pin_well_formed(self):
        self.assertEqual(len(PYTHON_BUILD_SHA256), 64)
        self.assertTrue(all(c in "0123456789abcdef" for c in PYTHON_BUILD_SHA256))

    def test_sha256_matches_true(self):
        self.assertTrue(python_sha256_matches(PYTHON_BUILD_SHA256))
        self.assertTrue(python_sha256_matches(PYTHON_BUILD_SHA256.upper()))

    def test_sha256_matches_false(self):
        self.assertFalse(python_sha256_matches("0" * 64))


class TestVerify(unittest.TestCase):
    def test_sha256(self):
        self.assertEqual(len(verify.sha256_of_bytes(b"abc")), 64)

    def test_verify_sha256_match(self):
        digest = verify.sha256_of_bytes(b"payload")
        self.assertTrue(verify.verify_sha256(b"payload", digest)[0])

    def test_verify_sha256_mismatch(self):
        ok, detail = verify.verify_sha256(b"payload", "0" * 64)
        self.assertFalse(ok)
        self.assertIn("mismatch", detail)

    def test_verify_artifact_bytes_match(self):
        ok, _ = verify.verify_artifact_bytes({"method": "sha256", "value": FAKE_SHA}, FAKE)
        self.assertTrue(ok)

    def test_verify_artifact_bytes_mismatch(self):
        ok, detail = verify.verify_artifact_bytes({"method": "sha256", "value": "0" * 64}, FAKE)
        self.assertFalse(ok)
        self.assertIn("mismatch", detail)

    def test_verify_artifact_no_proof(self):
        ok, detail = verify.verify_artifact_bytes({"method": "none"}, FAKE)
        self.assertFalse(ok)
        self.assertIn("no integrity proof", detail)

    def test_py_syntax(self):
        self.assertTrue(verify.py_syntax_ok("x = 1\n")[0])
        self.assertFalse(verify.py_syntax_ok("def (:\n")[0])

    def test_jsonc(self):
        self.assertTrue(verify.jsonc_ok('{\n // c\n "a": 1\n}')[0])

    def test_looks_like_secret(self):
        self.assertTrue(verify.looks_like_secret("Bearer abc"))
        self.assertFalse(verify.looks_like_secret("ngrok config add-authtoken <token>"))

    def test_opencode_mcp_origin(self):
        ok, _ = verify.opencode_mcp_origin_ok(
            '{"components":[{"name":"opencode-mcp","version":"4.0.0",'
            '"source":"https://github.com/AlaeddineMessadi/opencode-mcp"}]}')
        self.assertTrue(ok)


class TestSecrets(unittest.TestCase):
    def test_memory_roundtrip(self):
        s = MemorySecretStore()
        s.store("MCP_BEARER", "secret-value")
        self.assertTrue(s.exists("MCP_BEARER"))
        self.assertEqual(s.load("MCP_BEARER"), "secret-value")

    def test_redact_hides_value(self):
        self.assertNotIn("anything", redact("anything"))

    def test_make_store_without_dpapi(self):
        self.assertIsInstance(make_store(Path(tempfile.mkdtemp()), use_dpapi=False),
                              MemorySecretStore)


class TestState(TempLayout):
    def test_journal_roundtrip(self):
        j = {}
        record(j, "a", "1", "ok", "done", "t0")
        save_journal(self.layout.journal_path, j)
        self.assertTrue(is_done(load_journal(self.layout.journal_path), "a", "1"))

    def test_idempotency_same_version(self):
        j = {}
        record(j, "a", "1", "ok", "d", "t")
        self.assertTrue(is_done(j, "a", "1"))
        self.assertFalse(is_done(j, "a", "2"))

    def test_rollback_reverse_order(self):
        j = {}
        for sid in ("a", "b", "c"):
            record(j, sid, "1", "ok", "d", "t")
        self.assertEqual(rollback_order(j), ["c", "b", "a"])

    def test_rollback_preserves_data(self):
        j = {}
        record(j, "a", "1", "ok", "d", "t")
        self.assertEqual(reset_releases(self.layout, j, {"a": "releases/node"}), ["releases/node"])
        j2 = {}
        record(j2, "a", "1", "ok", "d", "t")
        self.assertEqual(reset_releases(self.layout, j2, {"a": "data/project"}), [])


class TestSteps(TempLayout):
    """Шаги установщика проверяются под интерпретатором 3.13.

    installer/steps.py:161 останавливает шаг python, если установка идёт не под
    Python 3.13: установщик запускается тем интерпретатором, который положил
    bootstrap.ps1. Проверка версии подменяется в тестах, чтобы набор не зависел
    от интерпретатора машины прогона; сама защита проверяется отдельным тестом.
    """

    def setUp(self):
        super().setUp()
        self._version = mock.patch.object(sys, "version_info", (3, 13, 0))
        self._version.start()

    def tearDown(self):
        self._version.stop()
        super().tearDown()

    def _env(self, **kw):
        runner = FakeRunner()
        secrets = MemorySecretStore()
        manifest = kw.pop("manifest", synthetic_manifest())
        env = load_env(self.layout, secrets, runner, manifest=manifest, **kw)
        return env, runner

    def test_full_run(self):
        env, runner = self._env()
        res = run_steps(env)
        self.assertEqual(res["status"], "ok")
        self.assertTrue(any(c[0] == "download" for c in runner.calls))

    def test_python_step_refuses_other_interpreter(self):
        # Защита installer/steps.py: шаг python не идёт под чужим интерпретатором.
        self._version.stop()
        foreign = mock.patch.object(sys, "version_info", (3, 14, 0))
        foreign.start()
        try:
            env, _ = self._env()
            res = run_steps(env)
        finally:
            foreign.stop()
            self._version.start()
        self.assertEqual(res["status"], "error")
        self.assertEqual(res["step"], "python")

    def test_integrity_mismatch_stops(self):
        bad = [replace(c, integrity={"method": "sha256", "value": "0" * 64})
               for c in synthetic_manifest()]
        env, _ = self._env(manifest=bad)
        res = run_steps(env)
        self.assertEqual(res["status"], "error")
        self.assertEqual(res["step"], "node")

    def test_idempotent_rerun(self):
        env, _ = self._env()
        run_steps(env)
        env2, runner2 = self._env()
        res2 = run_steps(env2)
        self.assertEqual(res2["status"], "ok")
        self.assertEqual(len(runner2.calls), 0)

    def test_rollback_on_failure_keeps_data(self):
        data_file = self.layout.data / "keep.txt"
        self.layout.ensure_dirs()
        data_file.write_text("user data", encoding="utf-8")
        bad = [replace(c, integrity={"method": "sha256", "value": "0" * 64})
               for c in synthetic_manifest()]
        env, _ = self._env(manifest=bad)
        res = run_steps(env)
        self.assertEqual(res["status"], "error")
        self.assertTrue(is_done(env.journal, "python", "3.13.18"))
        self.assertTrue(data_file.exists())

    def test_ngrok_skipped_when_not_opted_in(self):
        env, _ = self._env(apply_ngrok=False)
        run_steps(env)
        self.assertEqual(env.journal["ngrok"]["status"], "skipped")


class TestNgrokGating(unittest.TestCase):
    RESTRICTED = opencode_loopback_config()

    def test_enabled_only_when_all_conditions(self):
        ok, _ = ngrok_enabled(True, True, True, self.RESTRICTED)
        self.assertTrue(ok)

    def test_disabled_without_optin(self):
        ok, reason = ngrok_enabled(False, True, True, self.RESTRICTED)
        self.assertFalse(ok)
        self.assertIn("opted in", reason)

    def test_disabled_without_bearer(self):
        ok, reason = ngrok_enabled(True, False, True, self.RESTRICTED)
        self.assertFalse(ok)
        self.assertIn("MCP Bearer", reason)

    def test_disabled_when_config_not_restricted(self):
        ok, reason = ngrok_enabled(True, True, True, '{"model": "x"}')
        self.assertFalse(ok)
        self.assertIn("restrict", reason)


class TestConfigRestrictsTools(unittest.TestCase):
    def test_restricted_config_true(self):
        self.assertTrue(config_restricts_tools(opencode_loopback_config()))

    def test_open_config_false(self):
        self.assertFalse(config_restricts_tools('{"model": "x", "permissions": []}'))


class TestNgrokPolicy(unittest.TestCase):
    def test_template_has_no_secret(self):
        self.assertTrue(policy_template_has_no_secret())

    def test_render_injects_bearer(self):
        out = render_ngrok_policy("secret-bearer")
        self.assertIn("Bearer secret-bearer", out)
        self.assertNotIn("{{MCP_BEARER}}", out)


class TestConfig(unittest.TestCase):
    def test_loopback_config_denies_shell_execute(self):
        cfg = opencode_loopback_config()
        self.assertIn('"shell"', cfg)
        self.assertIn('"effect": "deny"', cfg)
        self.assertIn('"execute"', cfg)

    def test_loopback_config_allows_prefect_wrapper(self):
        cfg = opencode_loopback_config()
        self.assertIn('"*prefect-run.cmd*"', cfg)
        self.assertIn('"effect": "allow"', cfg)

    def test_loopback_config_has_no_secret(self):
        self.assertFalse(verify.looks_like_secret(opencode_loopback_config()))

    def test_wrapper_is_portable(self):
        w = prefect_run_wrapper()
        self.assertIn("%ROOT%", w)
        self.assertNotIn("C:\\PPLX_STACK", w)
        self.assertNotIn("H2-BR-SRV", w)


if __name__ == "__main__":
    unittest.main()
