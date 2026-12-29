"""Static tests for the rights narrowing script (debt D06, debt D33)."""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "narrow-rights.ps1"


def script_text() -> str:
    return SCRIPT.read_text(encoding="utf-8")


def test_script_exists_and_is_pure_ascii():
    raw = SCRIPT.read_bytes()
    assert raw == raw.decode("ascii").encode("ascii")
    assert len(raw) > 8000


def test_principals_are_sids_only():
    t = script_text()
    for sid in ("S-1-5-18", "S-1-5-32-544", "S-1-5-32-545"):
        assert sid in t
    # localized group names must never reach a grant on this node
    assert "icacls" in t
    assert "'/grant:r'" in t
    assert "('*' + $rule.Sid" in t
    # Authenticated Users is exactly the principal that must lose write
    assert "S-1-5-11" not in t


def test_plan_is_the_default_and_apply_is_a_switch():
    t = script_text()
    assert "[switch]$Apply" in t
    assert "[switch]$Restore" in t
    assert "NARROW plan_only no changes made" in t
    plan_exit = t.index("NARROW plan_only no changes made")
    first_change = t.index("Save-Sddl -Name $name")
    assert plan_exit < first_change


def test_sddl_backup_happens_before_every_change():
    t = script_text()
    assert "Save-Sddl -Name $name" in t
    assert "Set-NarrowAcl -Name $name" in t
    assert t.index("Save-Sddl -Name $name") < t.index("Set-NarrowAcl -Name $name")
    assert "$acl.Sddl" in t
    assert "Get-Date -Format 'yyyyMMdd-HHmmss'" in t


def test_restore_reads_the_backup_back():
    t = script_text()
    assert "$Restore" in t
    assert "SetSecurityDescriptorSddlForm" in t
    assert "Set-Acl -Path $path -AclObject $acl" in t
    assert "RESTORE " in t
    assert "$restoreOk" in t
    assert "verify=" in t


def test_four_targets_from_the_approved_scope():
    t = script_text()
    for name in ("'params'", "'pg_cred'", "'opencode_cfg'", "'d06'"):
        assert name in t
    assert "state\\params" in t
    assert "state\\pg_postgres.cred" in t
    assert "config\\opencode.jsonc" in t
    assert "Remove-LocalGroupMember -Group $group -Member $member[0]" in t


def test_approved_rights_per_target():
    t = script_text()
    assert "(OI)(CI)RX" in t  # Users read on state\params
    assert "Rights = '(R)'" in t  # pplx_svc read only on the database credential
    assert "Owner = $SID_ADMINS" in t  # engine config owner stays Administrators


def test_self_check_after_apply_and_exit_codes():
    t = script_text()
    assert "Write-Output ('CHECK ' + $Name" in t
    assert "CHECK d06" in t
    assert "NARROW summary green=1" in t
    assert "NARROW summary green=0" in t
    assert "exit 2" in t


def test_icacls_is_called_with_an_argument_array():
    t = script_text()
    assert "& icacls.exe @icaclsArgs" in t
    assert "/inheritance:r" in t
    assert "$args = " not in t

def test_write_check_covers_ownership_and_permissions_rights():
    t = script_text()
    line = [x for x in t.splitlines() if "foreach ($w in @(" in x][0]
    for right in ("TakeOwnership", "ChangePermissions"):
        assert right in line
