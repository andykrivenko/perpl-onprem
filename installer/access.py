"""Pure decision logic for the laptop access bootstrap (mirrors bootstrap-access.ps1).

This module is the testable mirror of the PowerShell script's decisions. The
PowerShell script performs the Windows-specific I/O (account, sshd service,
config files); these functions hold the *rules* that are unit-tested here with
synthetic data. No secrets are read or generated here.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone

# --------------------------------------------------------------------------- #
# Spec / defaults
# --------------------------------------------------------------------------- #

TEARDOWN_TASK_NAME = "Perpl_onprem_access_teardown"


@dataclass(frozen=True)
class AccessSpec:
    account: str = "perpl_svc_access"      # non-admin local account (lowercase)
    port: int = 2222                       # loopback-only sshd port
    listen: str = "127.0.0.1"
    lifetime_minutes: int = 60
    sshd_config_path: str = r"C:\ProgramData\ssh\sshd_config"
    host_keys_dir: str = r"C:\ProgramData\ssh"

    @property
    def key_file(self) -> str:
        return rf"C:\Users\{self.account}\.ssh\authorized_keys"

    @property
    def config_marker_start(self) -> str:
        return "# === Perpl_onprem access managed block (start) ==="

    @property
    def config_marker_end(self) -> str:
        return "# === Perpl_onprem access managed block (end) ==="


def sshd_config_snippet(spec: AccessSpec) -> str:
    """The sshd directives for the temporary access (loopback, key-only)."""
    return "\n".join([
        spec.config_marker_start,
        f"ListenAddress {spec.listen}",
        f"Port {spec.port}",
        "PasswordAuthentication no",
        "PermitEmptyPasswords no",
        "KbdInteractiveAuthentication no",
        "PubkeyAuthentication yes",
        "AllowTcpForwarding no",
        "AllowAgentForwarding no",
        f"AllowUsers {spec.account}",
        f"AuthorizedKeysFile C:/Users/{spec.account}/.ssh/authorized_keys",
        "DenyGroups administrators",
        "Subsystem sftp sftp-server.exe",
        "SyslogFacility LOCAL0",
        spec.config_marker_end,
    ])


# --------------------------------------------------------------------------- #
# Public key validation
# --------------------------------------------------------------------------- #

_PUBKEY_RE = re.compile(
    r"^(ssh-ed25519|sk-ssh-ed25519@openssh\.com|ecdsa-sha2-nistp256|ssh-rsa)"
    r"\s+[A-Za-z0-9+/]+={0,2}(\s+\S+)?$"
)


def validate_public_key(line: str) -> tuple[bool, str]:
    s = (line or "").strip()
    if not s:
        return False, "empty public key"
    if len(s) > 4096:
        return False, "public key too long"
    if "PRIVATE KEY" in s.upper():
        return False, "private key material must not be used as an authorized key"
    if not _PUBKEY_RE.match(s):
        return False, "not a recognized public key format (expected ssh-ed25519/ecdsa/ssh-rsa)"
    return True, "public key format ok"


# --------------------------------------------------------------------------- #
# Host key ACL normalization (SYSTEM + Administrators, SID form)
# --------------------------------------------------------------------------- #

HOST_KEY_ALLOWED_SIDS = ("S-1-5-18", "S-1-5-32-544")


def host_key_acl_command(path: str) -> list[str]:
    """icacls args to normalize a host private key ACL (SID form, localization-safe)."""
    return ["icacls.exe", path, "/inheritance:r",
            "/grant", "*S-1-5-18:(F)", "/grant", "*S-1-5-32-544:(F)"]


def host_key_acl_is_clean(ace_sids: list[str]) -> bool:
    """True only when every ACE is SYSTEM or Administrators and the list is non-empty."""
    if not ace_sids:
        return False
    return all(s in HOST_KEY_ALLOWED_SIDS for s in ace_sids)


# --------------------------------------------------------------------------- #
# Fail-closed decisions
# --------------------------------------------------------------------------- #

def fail_closed_ssh(config_foreign_active: bool, ours: bool,
                    sshd_running: bool) -> tuple[bool, str]:
    """Decide whether Apply may proceed. A fresh install (sshd exists but stopped,
    default commented sshd_config) is NOT a foreign active config."""
    if ours:
        return True, ""
    if config_foreign_active:
        return False, "active non-ours sshd_config detected - refusing to modify (fail-closed)"
    if sshd_running:
        return False, "running sshd we do not own - refusing to replace its configuration (fail-closed)"
    return True, ""


def elevation_required(is_elevated: bool, sshd_present: bool) -> tuple[bool, str]:
    if is_elevated:
        return True, ""
    return False, "elevation required to install/configure sshd and create the local account (separate local step)"


def requires_key(key_provided: bool) -> tuple[bool, str]:
    if key_provided:
        return True, ""
    return False, "no install public key provided — generate one with generate-access-key.ps1 (fail-closed)"


# --------------------------------------------------------------------------- #
# Lifetime / state
# --------------------------------------------------------------------------- #

def is_expired(expiry_iso: str | None, now: datetime | None = None) -> bool:
    if not expiry_iso:
        return True  # no expiry recorded => treat as expired (never enable without lifetime)
    now = now or datetime.now(timezone.utc)
    try:
        exp = datetime.fromisoformat(expiry_iso)
    except ValueError:
        return True
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    return now >= exp


def expiry_from_minutes(minutes: int, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    return (now + __import__("datetime").timedelta(minutes=minutes)).isoformat()


def lifetime_technically_enforced(expiry_recorded: bool, task_registered: bool,
                                  task_verified: bool) -> tuple[bool, str]:
    """Lifetime is only trustworthy when an expiry is recorded AND a scheduled
    teardown task is registered AND verified enabled (window/reboot independent)."""
    if not expiry_recorded:
        return False, "no expiry recorded - lifetime cannot be enforced"
    if not task_registered:
        return False, "no teardown task registered - access would outlive its lifetime"
    if not task_verified:
        return False, "teardown task not verified enabled - refusing to open access"
    return True, ""


def teardown_task_action(script_path: str, root: str) -> str:
    """The scheduled-task command that runs -Disable at expiry."""
    return f'-NoProfile -ExecutionPolicy Bypass -File "{script_path}" -Disable -Root "{root}"'


def teardown_action_runs_disable(action: str) -> bool:
    return "-Disable" in action and "-Root" in action


# --------------------------------------------------------------------------- #
# ngrok v3 config + launch args (web API address via config, NOT --web-addr)
# --------------------------------------------------------------------------- #

def ngrok_config_v3(authtoken: str, api_port: int) -> str:
    """ngrok v3 agent config; web_addr sets the local web API address."""
    return ('version: "3"\n'
            'agent:\n'
            f'  authtoken: {authtoken}\n'
            f'  web_addr: 127.0.0.1:{api_port}\n')


def ngrok_launch_args(port: int, marker_cfg: str, ngrok_log: str) -> list[str]:
    """Launch args for `ngrok tcp`; NO `--web-addr` flag (unsupported in ngrok 3.x)."""
    return ['tcp', str(port), '--config', marker_cfg, '--log', ngrok_log, '--log-level', 'info']


def ngrok_api_url(api_port: int) -> str:
    return f'http://127.0.0.1:{api_port}/api/tunnels'


def ngrok_build_kind(version_string: str, source_path: str) -> str:
    """Classify the resolved ngrok binary from its version string and source path.

    The Microsoft Store (MSIX) packaged build is a packaged app that Windows
    suspends/terminates in the background, so the tunnel dies silently after a few
    minutes. It is detected by the '-msix-' version suffix or an app alias under
    ``...\\WindowsApps``.
    """
    v = (version_string or "").lower()
    s = (source_path or "").lower()
    if "msix" in v:
        return "msix"
    if "windowsapps" in s:
        return "msix"
    if "ngrok" in v:
        return "standalone"
    return "unknown"


# --------------------------------------------------------------------------- #
# Cleanup plan (reverse order; only our own artifacts)
# --------------------------------------------------------------------------- #

# Cleanup sequence (fixed order, matches Get-CleanupOrder in bootstrap-access.ps1).
CLEANUP_ORDER = (
    "ngrok_tunnel", "started_sshd", "teardown_task",
    "created_sshd_block", "created_authorized_keys", "created_account",
)

STAGE_FLAGS = {
    "task": "teardown_task",
    "account": "created_account",
    "authorized_keys": "created_authorized_keys",
    "sshd_block": "created_sshd_block",
    "sshd_started": "started_sshd",
    "ngrok": "ngrok_tunnel",
}
STAGES = ("task", "account", "authorized_keys", "sshd_block", "sshd_started", "ngrok")


def cleanup_plan(created: dict[str, bool], reverse: bool = False) -> list[str]:
    """Ordered list of own-artifact removals, filtered by the flags we set."""
    return [a for a in CLEANUP_ORDER if created.get(a)]


def cleanup_is_self_only(plan: list[str]) -> bool:
    """A plan must never reference others' artifacts."""
    return all(a in CLEANUP_ORDER for a in plan)


def completed_before_failure(failed_stage: str) -> dict[str, bool]:
    """State after a failure at `failed_stage`: only earlier stages are flagged."""
    idx = STAGES.index(failed_stage)
    state = {flag: False for flag in STAGE_FLAGS.values()}
    for s in STAGES[:idx]:
        state[STAGE_FLAGS[s]] = True
    return state
