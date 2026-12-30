"""Tests for the INSPECT verifier of step 18 (tools/perpl-inspect-verify.ps1).

The verifier runs on a Windows node, but its comparison is a pure function of
the passport, the node profile and a state map. These tests feed it a synthetic
state through a small PowerShell driver, so no live node, no service and no
network are needed. Static tests pin the read-only frame: allowed verbs only,
no program launch, exit codes 0/1/2, layers reported separately.

What cannot be lost here, in the architect's terms of 30.12.2026:
  - UNKNOWN, STALE and INCOMPLETE are never counted as PASS;
  - exit 0 means everything compared with no discrepancy;
  - exit 1 means a discrepancy or a refused check;
  - exit 2 means no discrepancy, but part of the checks is not comparable;
  - structural passport gaps go to a separate debt list, not into the verdict.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "perpl-inspect-verify.ps1"
ROOT_DIR = "C:\\X"
NODE_PATH = "C:\\X\\releases\\node\\node-v22.24.0-win-x64\\node.exe"
AT = "2026-12-30T00:00:00Z"

DRIVER = """
$ErrorActionPreference = 'Stop'
. '__SCRIPT__'
$passport = Get-Content $env:IV_PASSPORT -Raw | ConvertFrom-Json
$profile = $null
if ($env:IV_PROFILE -and (Test-Path $env:IV_PROFILE)) {
    $profile = Get-Content $env:IV_PROFILE -Raw | ConvertFrom-Json
}
$state = Get-Content $env:IV_STATE -Raw | ConvertFrom-Json
$at = [datetime]::Parse($env:IV_AT, [System.Globalization.CultureInfo]::InvariantCulture)
$r = Invoke-InspectCompare -Passport $passport -ProfileNode $profile -State $state -InstallRoot $env:IV_ROOT -At $at -PassportPath 'passport.json' -PassportSha 'SHA' -ProfilePath 'profile.json'
Write-Output (ConvertTo-Json -InputObject $r -Depth 8 -Compress)
"""


def pwsh() -> str:
    found = shutil.which("pwsh")
    if found:
        return found
    fallback = Path("/tmp/pwsh/pwsh")
    if fallback.exists():
        return str(fallback)
    pytest.skip("PowerShell (pwsh) is not available on this host")


def passport(artifacts: list[dict] | None = None) -> dict:
    if artifacts is None:
        artifacts = [
            {
                "name": "node",
                "version": "22.24.0",
                "version_status": "locked",
                "source_url": None,
                "size_bytes": 100,
                "sha256": "A" * 64,
            },
            {
                "name": "python",
                "version": "3.13.17",
                "version_status": "unknown",
                "source_url": None,
                "size_bytes": None,
                "sha256": None,
            },
        ]
    return {
        "passport_version": 2,
        "release_id": None,
        "release_status": "DRAFT",
        "created": "2026-12-29",
        "source": {"repository": "a/b", "tag": None, "commit": None, "artifact_manifest": "m.json"},
        "artifacts": artifacts,
        "policy": {"verify": "x", "unknown_rule": "y", "no_node_values": "z"},
    }


def profile(**over) -> dict:
    doc = {
        "profile_version": "1.0.0",
        "host_id": "laptop-2",
        "roles": ["node"],
        "accounts": [{"account": "svc", "sid": "S-1-5-18", "purpose": "p", "service": True}],
        "service_map": [
            {"component": "engine", "service_name": "perpl-engine", "account_sid": "S-1-5-18", "autostart": True}
        ],
        "paths": {"install_root": ROOT_DIR},
        "ports": [{"port": 4096, "protocol": "tcp", "component": "engine", "exposure": "local"}],
        "process_multiplicity": [{"component": "engine", "allowed_instances": 1, "purpose": "main"}],
        "task_allowlist": [{"task_path": "\\Perpl\\", "task_name": "hb", "decision": "KEEP"}],
        "secret_names": ["A_B"],
        "valid_until": "2027-06-01T00:00:00Z",
        "owner_approval": {"status": "APPROVED", "approved_by": "owner", "approved_at": "2026-12-29T00:00:00Z"},
    }
    doc.update(over)
    return doc


def state(**over) -> dict:
    doc = {
        "Services": {"perpl-engine": {"Present": True, "StartMode": "Auto", "AccountSid": "S-1-5-18"}},
        "Listeners": [{"Port": 4096, "Protocol": "tcp", "Address": "127.0.0.1"}],
        "Tasks": {"\\Perpl\\|hb": {"Present": True}},
        "Files": {NODE_PATH: {"Exists": True, "Length": 100, "Sha256": "A" * 64}},
        "Paths": {ROOT_DIR: True},
    }
    doc.update(over)
    return doc


def as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def compare(tmp_path: Path, passport_doc: dict, profile_doc: dict | None, state_doc: dict) -> dict:
    (tmp_path / "passport.json").write_text(json.dumps(passport_doc), encoding="utf-8")
    (tmp_path / "state.json").write_text(json.dumps(state_doc), encoding="utf-8")
    profile_file = tmp_path / "profile.json"
    if profile_doc is None:
        if profile_file.exists():
            profile_file.unlink()
    else:
        profile_file.write_text(json.dumps(profile_doc), encoding="utf-8")
    driver = tmp_path / "driver.ps1"
    driver.write_text(DRIVER.replace("__SCRIPT__", SCRIPT.as_posix()), encoding="utf-8")
    env = {
        "IV_PASSPORT": str(tmp_path / "passport.json"),
        "IV_PROFILE": str(profile_file),
        "IV_STATE": str(tmp_path / "state.json"),
        "IV_ROOT": ROOT_DIR,
        "IV_AT": AT,
    }
    proc = subprocess.run(
        [pwsh(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(driver)],
        capture_output=True,
        text=True,
        env={**__import__("os").environ, **env},
        timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


def by_id(result: dict, ident: str) -> dict:
    for line in as_list(result["Checks"]) + as_list(result["Debts"]):
        if line["Id"] == ident:
            return line
    raise AssertionError(f"no line {ident}")


# ---------------------------------------------------------------- static frame


def test_script_is_pure_ascii():
    raw = SCRIPT.read_bytes()
    assert raw == raw.decode("ascii").encode("ascii")
    assert len(raw) > 15000


def test_no_writing_or_launching_verb_is_used():
    t = SCRIPT.read_text(encoding="ascii")
    forbidden = [
        "Start-Process",
        "Invoke-Expression",
        "Set-Content",
        "Add-Content",
        "Out-File",
        "New-Item",
        "Remove-Item",
        "Copy-Item",
        "Move-Item",
        "Set-Service",
        "Start-Service",
        "Stop-Service",
        "Restart-Service",
        "Set-ItemProperty",
        "New-ItemProperty",
        "schtasks",
        "Invoke-WebRequest",
        "Invoke-RestMethod",
        "Start-Job",
        "New-Object System.Net",
    ]
    for word in forbidden:
        assert word not in t, f"forbidden operation in INSPECT verifier: {word}"


def test_only_reading_sources_are_used():
    t = SCRIPT.read_text(encoding="ascii")
    for word in ("Get-CimInstance", "Get-NetTCPConnection", "Get-NetUDPEndpoint", "Get-ScheduledTask", "Get-FileHash", "Test-Path"):
        assert word in t, f"missing read source: {word}"
    assert "Win32_Service" in t


def test_exit_codes_and_layers_are_fixed():
    t = SCRIPT.read_text(encoding="ascii")
    assert "$exitCode = 0" in t and "$exitCode = 1" in t and "$exitCode = 2" in t
    assert "'ARTIFACT'" in t and "'NODE'" in t
    assert "'STALE'" in t and "'INCOMPLETE'" in t
    for state_name in ("'PASS'", "'FAIL'", "'UNKNOWN'"):
        assert state_name in t


def test_version_check_is_debt_not_execution():
    t = SCRIPT.read_text(encoding="ascii")
    assert "INSPECT forbids execution" in t
    assert "--version" not in t


# ------------------------------------------------------------- hermetic checks


def test_clean_node_is_exit_zero_with_no_discrepancy(tmp_path):
    r = compare(tmp_path, passport(), profile(), state())
    assert r["ExitCode"] == 0, r
    assert r["Counts"]["FAIL"] == 0
    assert r["Counts"]["UNKNOWN"] == 0
    assert by_id(r, "artifact:node:size")["State"] == "PASS"
    assert by_id(r, "artifact:node:sha256")["State"] == "PASS"
    assert by_id(r, "service:perpl-engine:startup")["State"] == "PASS"
    assert by_id(r, "port:4096/tcp")["State"] == "PASS"


def test_null_passport_value_is_debt_unknown_not_pass(tmp_path):
    r = compare(tmp_path, passport(), profile(), state())
    python_line = by_id(r, "artifact:python")
    assert python_line["State"] == "UNKNOWN"
    assert "no size or sha256" in python_line["Reason"]
    assert python_line in as_list(r["Debts"])
    versions = by_id(r, "artifact:versions")
    assert versions["State"] == "UNKNOWN"
    assert "forbids execution" in versions["Reason"]
    assert r["DebtCount"] >= 2


def test_wrong_size_and_hash_are_fail(tmp_path):
    st = state(Files={NODE_PATH: {"Exists": True, "Length": 99, "Sha256": "B" * 64}})
    r = compare(tmp_path, passport(), profile(), st)
    assert r["ExitCode"] == 1
    assert by_id(r, "artifact:node:size")["State"] == "FAIL"
    assert by_id(r, "artifact:node:sha256")["State"] == "FAIL"
    assert r["Verdict"] == "FAIL"


def test_absent_artifact_file_is_fail_not_pass(tmp_path):
    r = compare(tmp_path, passport(), profile(), state(Files={}))
    assert by_id(r, "artifact:node:size")["State"] == "FAIL"
    assert by_id(r, "artifact:node:sha256")["State"] == "FAIL"
    assert r["ExitCode"] == 1


def test_stale_profile_stops_node_comparison(tmp_path):
    r = compare(tmp_path, passport(), profile(valid_until="2026-01-01T00:00:00Z"), state())
    assert by_id(r, "profile:valid_until")["State"] == "STALE"
    assert by_id(r, "node:layer")["State"] == "STALE"
    assert r["Counts"]["STALE"] >= 2
    assert r["ExitCode"] == 2
    with pytest.raises(AssertionError):
        by_id(r, "service:perpl-engine:startup")


def test_unapproved_profile_is_incomplete(tmp_path):
    prof = profile()
    prof["owner_approval"] = {"status": "PENDING", "approved_by": "owner", "approved_at": None}
    r = compare(tmp_path, passport(), prof, state())
    assert by_id(r, "profile:owner_approval")["State"] == "INCOMPLETE"
    assert by_id(r, "node:layer")["State"] == "INCOMPLETE"
    assert r["ExitCode"] == 2


def test_absent_profile_is_unknown_everywhere(tmp_path):
    r = compare(tmp_path, passport(), None, state())
    line = by_id(r, "profile:source")
    assert line["State"] == "UNKNOWN"
    assert "absent" in line["Reason"]
    assert r["ExitCode"] == 2


def test_service_and_port_drift_are_fail(tmp_path):
    st = state(
        Services={"perpl-engine": {"Present": False}},
        Listeners=[{"Port": 4096, "Protocol": "tcp", "Address": "0.0.0.0"}],
        Tasks={"\\Perpl\\|hb": {"Present": False}},
        Paths={ROOT_DIR: False},
    )
    r = compare(tmp_path, passport(), profile(), st)
    assert by_id(r, "service:perpl-engine:startup")["State"] == "FAIL"
    assert by_id(r, "service:perpl-engine:account")["State"] == "FAIL"
    assert by_id(r, "port:4096/tcp")["State"] == "FAIL"
    assert "non-loopback" in by_id(r, "port:4096/tcp")["Reason"]
    assert by_id(r, "task:\\Perpl\\hb")["State"] == "FAIL"
    assert by_id(r, "path:install_root")["State"] == "FAIL"
    assert r["ExitCode"] == 1


def test_retire_decision_expects_absent_task(tmp_path):
    prof = profile(task_allowlist=[{"task_path": "\\Perpl\\", "task_name": "old", "decision": "RETIRE"}])
    st = state(Tasks={"\\Perpl\\|old": {"Present": False}})
    r = compare(tmp_path, passport(), prof, st)
    assert by_id(r, "task:\\Perpl\\old")["State"] == "PASS"


def test_report_never_prints_secret_values(tmp_path):
    # The verifier only ever sees secret names from the profile; the vault is
    # not executed, so a value cannot leak. Pin both halves of that statement.
    r = compare(tmp_path, passport(), profile(), state())
    secret = by_id(r, "profile:secret_names")
    assert secret["State"] == "UNKNOWN"
    assert "vault CLI" in secret["Reason"]
    t = SCRIPT.read_text(encoding="ascii")
    assert "agentsecrets.exe" not in t.lower()
    assert "secret_names" in t


def test_script_runs_end_to_end_and_exits_two_without_profile(tmp_path):
    # Full entry point, not the pure function: the passport carries only an
    # artifact without a readable fingerprint, the profile is absent, so the
    # answer must be a debt plus an unknown profile source, exit 2.
    only_python = [
        {
            "name": "python",
            "version": "3.13.17",
            "version_status": "unknown",
            "source_url": None,
            "size_bytes": None,
            "sha256": None,
        }
    ]
    doc = tmp_path / "passport.json"
    doc.write_text(json.dumps(passport(only_python)), encoding="utf-8")
    proc = subprocess.run(
        [
            pwsh(),
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(SCRIPT),
            "-Passport",
            str(doc),
            "-Profile",
            str(tmp_path / "no-profile.json"),
            "-Root",
            str(tmp_path / "install"),
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 2, (proc.returncode, proc.stdout, proc.stderr)
    assert "SUMMARY" in proc.stdout and "exit=2" in proc.stdout
    assert "DEBT ARTIFACT artifact:python UNKNOWN" in proc.stdout
    assert "CHECK NODE profile:source UNKNOWN" in proc.stdout
    body = proc.stdout.split("INSPECT_JSON_BEGIN")[1].split("INSPECT_JSON_END")[0]
    machine = json.loads(body)
    assert machine["exit_code"] == 2
    assert machine["header"]["passport_version"] == "2"
