"""Synthetic tests for the laptop access bootstrap decision logic (installer.access).

No secrets are generated, no SSH/ngrok is started, no services touched.
"""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from installer import access as A  # noqa: E402


class TestSshdConfigSnippet(unittest.TestCase):
    def test_loopback_and_port(self):
        s = A.sshd_config_snippet(A.AccessSpec(port=2222))
        self.assertIn("ListenAddress 127.0.0.1", s)
        self.assertIn("Port 2222", s)

    def test_key_only_no_password(self):
        s = A.sshd_config_snippet(A.AccessSpec())
        self.assertIn("PasswordAuthentication no", s)
        self.assertIn("PubkeyAuthentication yes", s)
        self.assertNotIn("PasswordAuthentication yes", s)

    def test_allow_only_account_and_deny_admins(self):
        s = A.sshd_config_snippet(A.AccessSpec(account="perpl_svc_access"))
        self.assertIn("AllowUsers perpl_svc_access", s)
        self.assertIn("DenyGroups administrators", s)

    def test_authorized_keys_file_absolute_path(self):
        s = A.sshd_config_snippet(A.AccessSpec(account="perpl_svc_access"))
        self.assertIn("AuthorizedKeysFile C:/Users/perpl_svc_access/.ssh/authorized_keys", s)

    def test_no_tunneling(self):
        s = A.sshd_config_snippet(A.AccessSpec())
        self.assertIn("AllowTcpForwarding no", s)
        self.assertIn("AllowAgentForwarding no", s)

    def test_sftp_subystem(self):
        self.assertIn("Subsystem sftp sftp-server.exe", A.sshd_config_snippet(A.AccessSpec()))

    def test_avoids_unsupported_windows_directives(self):
        s = A.sshd_config_snippet(A.AccessSpec())
        self.assertNotIn("StrictModes", s)      # unsupported on Windows
        self.assertNotIn("PermitRootLogin", s)  # not applicable on Windows

    def test_marked_block(self):
        s = A.sshd_config_snippet(A.AccessSpec())
        self.assertIn("managed block (start)", s)
        self.assertIn("managed block (end)", s)


class TestPublicKeyValidation(unittest.TestCase):
    def test_valid_ed25519(self):
        ok, _ = A.validate_public_key(
            "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGxRrQ7Zk8P1aQ user@host")
        self.assertTrue(ok)

    def test_valid_ecdsa(self):
        ok, _ = A.validate_public_key(
            "ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAI user@host")
        self.assertTrue(ok)

    def test_reject_empty(self):
        ok, detail = A.validate_public_key("")
        self.assertFalse(ok)
        self.assertIn("empty", detail)

    def test_reject_private_key_material(self):
        pem = "-----BEGIN " + "OPENSSH PRIVATE KEY" + "-----"
        ok, detail = A.validate_public_key(pem)
        self.assertFalse(ok)
        self.assertIn("private key", detail)

    def test_reject_garbage(self):
        ok, _ = A.validate_public_key("not a key at all")
        self.assertFalse(ok)


class TestFailClosed(unittest.TestCase):
    def test_foreign_active_config_blocks(self):
        ok, reason = A.fail_closed_ssh(config_foreign_active=True, ours=False, sshd_running=False)
        self.assertFalse(ok)
        self.assertIn("fail-closed", reason)

    def test_running_sshd_blocks(self):
        ok, _ = A.fail_closed_ssh(config_foreign_active=False, ours=False, sshd_running=True)
        self.assertFalse(ok)

    def test_fresh_install_allowed(self):
        ok, _ = A.fail_closed_ssh(config_foreign_active=False, ours=False, sshd_running=False)
        self.assertTrue(ok)

    def test_own_config_allowed(self):
        ok, _ = A.fail_closed_ssh(config_foreign_active=True, ours=True, sshd_running=True)
        self.assertTrue(ok)

    def test_elevation_required(self):
        ok, reason = A.elevation_required(is_elevated=False, sshd_present=True)
        self.assertFalse(ok)
        self.assertIn("elevation", reason)

    def test_key_required(self):
        ok, reason = A.requires_key(key_provided=False)
        self.assertFalse(ok)
        self.assertIn("public key", reason)


class TestLifetime(unittest.TestCase):
    def test_no_expiry_is_expired(self):
        self.assertTrue(A.is_expired(None))

    def test_past_expiry(self):
        past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        self.assertTrue(A.is_expired(past))

    def test_future_not_expired(self):
        fut = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
        self.assertFalse(A.is_expired(fut))

    def test_lifetime_needs_registered_task(self):
        ok, reason = A.lifetime_technically_enforced(True, task_registered=False, task_verified=False)
        self.assertFalse(ok)
        self.assertIn("registered", reason)

    def test_lifetime_needs_verified_task(self):
        ok, reason = A.lifetime_technically_enforced(True, task_registered=True, task_verified=False)
        self.assertFalse(ok)
        self.assertIn("verified", reason)

    def test_lifetime_ok_when_verified(self):
        ok, _ = A.lifetime_technically_enforced(True, task_registered=True, task_verified=True)
        self.assertTrue(ok)


class TestTeardownTaskAction(unittest.TestCase):
    def test_action_runs_disable(self):
        act = A.teardown_task_action(r"C:\x\bootstrap-access.ps1", r"C:\Perpl_onprem")
        self.assertTrue(A.teardown_action_runs_disable(act))

    def test_action_negative_missing_disable(self):
        self.assertFalse(A.teardown_action_runs_disable('-NoProfile -File x.ps1 -Root y'))


class TestCleanupPlan(unittest.TestCase):
    def test_full_order(self):
        created = {"ngrok_tunnel": True, "started_sshd": True, "teardown_task": True,
                   "created_sshd_block": True, "created_authorized_keys": True, "created_account": True}
        plan = A.cleanup_plan(created)
        self.assertEqual(plan, ["ngrok_tunnel", "started_sshd", "teardown_task",
                                "created_sshd_block", "created_authorized_keys", "created_account"])

    def test_empty_when_nothing_created(self):
        self.assertEqual(A.cleanup_plan({}), [])


class TestCleanup(unittest.TestCase):
    def test_only_created_artifacts(self):
        created = {"created_authorized_keys": True}
        plan = A.cleanup_plan(created)
        self.assertEqual(plan, ["created_authorized_keys"])
        self.assertTrue(A.cleanup_is_self_only(plan))

    def test_self_only_guard(self):
        self.assertTrue(A.cleanup_is_self_only(["teardown_task", "created_account"]))
        self.assertFalse(A.cleanup_is_self_only(["created_account", "C:\\other\\ssh"]))


class TestStageFailureRollback(unittest.TestCase):
    def test_each_stage_cleans_exactly_completed_prefix(self):
        for failed in A.STAGES:
            state = A.completed_before_failure(failed)
            plan = A.cleanup_plan(state)
            idx = A.STAGES.index(failed)
            for s in A.STAGES[:idx]:
                self.assertIn(A.STAGE_FLAGS[s], plan, f"{failed}: missing cleanup for {s}")
            for s in A.STAGES[idx:]:
                self.assertNotIn(A.STAGE_FLAGS[s], plan, f"{failed}: over-cleaned {s}")

    def test_failure_after_account_does_not_stop_sshd(self):
        state = A.completed_before_failure("sshd_started")
        plan = A.cleanup_plan(state)
        self.assertNotIn("started_sshd", plan)
        self.assertIn("created_account", plan)
        self.assertIn("teardown_task", plan)


class TestHostKeyAcl(unittest.TestCase):
    def test_host_key_acl_command_sid_form(self):
        cmd = A.host_key_acl_command(r"C:\ProgramData\ssh\ssh_host_ed25519_key")
        self.assertIn("icacls.exe", cmd)
        self.assertIn("/inheritance:r", cmd)
        self.assertIn("*S-1-5-18:(F)", cmd)
        self.assertIn("*S-1-5-32-544:(F)", cmd)

    def test_host_key_acl_clean_system_admins(self):
        self.assertTrue(A.host_key_acl_is_clean(["S-1-5-18", "S-1-5-32-544"]))

    def test_host_key_acl_rejects_extraneous_user_ace(self):
        self.assertFalse(A.host_key_acl_is_clean(
            ["S-1-5-18", "S-1-5-32-544", "S-1-5-21-1234567890-1234567890-1234567890-1001"]))

    def test_host_key_acl_rejects_empty(self):
        self.assertFalse(A.host_key_acl_is_clean([]))


class TestNgrokWebAddr(unittest.TestCase):
    def test_launch_args_have_no_web_addr_flag(self):
        args = A.ngrok_launch_args(2222, 'cfg.yml', 'log.txt')
        self.assertNotIn('--web-addr', args)
        self.assertNotIn('web-addr', ' '.join(args))

    def test_config_has_web_addr(self):
        cfg = A.ngrok_config_v3('TOKEN', 4999)
        self.assertIn('web_addr: 127.0.0.1:4999', cfg)
        self.assertIn('authtoken: TOKEN', cfg)

    def test_web_addr_matches_api_tunnels_port(self):
        api_port = 4999
        cfg = A.ngrok_config_v3('TOKEN', api_port)
        self.assertIn(f'web_addr: 127.0.0.1:{api_port}', cfg)
        self.assertEqual(A.ngrok_api_url(api_port), f'http://127.0.0.1:{api_port}/api/tunnels')


class TestNgrokBuildKind(unittest.TestCase):
    def test_msix_by_version(self):
        self.assertEqual(A.ngrok_build_kind("ngrok version 3.39.11-msix-stable", ""), "msix")

    def test_msix_by_windowsapps_alias(self):
        self.assertEqual(
            A.ngrok_build_kind("ngrok version 3.39.11",
                               r"C:\Users\x\AppData\Local\Microsoft\WindowsApps\ngrok.exe"),
            "msix")

    def test_standalone(self):
        self.assertEqual(A.ngrok_build_kind("ngrok version 3.39.11", r"C:\tools\ngrok.exe"),
                         "standalone")

    def test_unknown(self):
        self.assertEqual(A.ngrok_build_kind("", ""), "unknown")


if __name__ == "__main__":
    unittest.main()
