"""Install steps and the run loop (idempotent, ordered, gated, integrity-checked).

Phases:
  phase "bootstrap" -> runs directly (Python already provisioned by bootstrap.ps1)
  phase "prefect"   -> runs as Prefect flows by name (once Prefect is installed)

Every downloaded binary is verified against its trusted checksum BEFORE it is
used; any mismatch raises and stops the install. There is no unverified bypass.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Protocol

from . import layout as layout_mod
from . import verify as V
from .manifest import Component, component_by_name, load_manifest, unverified_components
from .secrets import SecretStore
from .state import Journal, is_done, load_journal, record, save_journal


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Runner(Protocol):
    def run(self, cmd: list[str], **kw) -> tuple[int, str, str]: ...
    def download(self, url: str, dest: Path) -> None: ...
    def extract(self, archive: Path, dest: Path) -> None: ...
    def write_text(self, path: Path, text: str) -> None: ...
    def read_text(self, path: Path) -> str: ...


@dataclass
class Env:
    layout: layout_mod.Layout
    manifest: list[Component]
    secrets: SecretStore
    runner: Runner
    journal: Journal = field(default_factory=dict)
    apply_ngrok: bool = False


@dataclass(frozen=True)
class Step:
    id: str
    name: str
    phase: str  # "bootstrap" | "prefect"
    run: Callable[[Env], None]


def _skip_if_done(env: Env, step_id: str, version: str,
                  artifact_ok: Callable[[Env], bool] | None = None) -> bool:
    """Idempotency gate. A journal entry marked ok is honored only when the step's
    artifact is still present; a missing artifact forces a re-run (recovers a
    falsely-ok journal)."""
    if not is_done(env.journal, step_id, version):
        return False
    if artifact_ok is not None and not artifact_ok(env):
        return False
    return True


def _verify_download(env: Env, name: str, path: Path) -> None:
    """Verify a downloaded file against the component's trusted integrity proof."""
    c = component_by_name(env.manifest, name)
    assert c is not None
    ok, detail = V.verify_artifact_file(c.integrity, path)
    if not ok:
        raise RuntimeError(f"{name} integrity check failed: {detail}")


# --------------------------------------------------------------------------- #
# Tool resolution (no PATH dependency) + checked run + artifact assertions
# --------------------------------------------------------------------------- #

def _find_executable(root: Path, name: str) -> Path | None:
    """Locate an executable by filename, working for flat and nested layouts."""
    if not root.is_dir():
        return None
    direct = root / name
    if direct.is_file():
        return direct
    for p in root.rglob(name):
        if p.is_file():
            return p
    return None


def resolve_node_exe(releases: Path) -> Path | None:
    return _find_executable(releases / "node", "node.exe")


def resolve_npm_cli_js(releases: Path) -> Path | None:
    node_root = releases / "node"
    if not node_root.is_dir():
        return None
    for p in node_root.rglob("npm-cli.js"):
        if p.is_file():
            return p
    return None


def npm_command(releases: Path, args: list[str]) -> list[str]:
    """Run npm via node.exe + npm-cli.js (no PATH, no cmd shim required)."""
    node = resolve_node_exe(releases)
    cli = resolve_npm_cli_js(releases)
    if node is None or cli is None:
        raise RuntimeError(f"npm/node not found under {releases / 'node'}")
    return [str(node), str(cli), *args]


def _run_checked(runner: Runner, cmd: list[str], what: str) -> None:
    """Run a command and fail loudly on a non-zero exit code (with stderr tail)."""
    code, stdout, stderr = runner.run(cmd)
    if code != 0:
        tail = "\n".join((stderr or stdout or "").strip().splitlines()[-5:])
        raise RuntimeError(f"{what} failed (exit {code}): {tail}")


def _require(ok: bool, what: str) -> None:
    if not ok:
        raise RuntimeError(f"artifact check failed: {what}")


def _node_ok(env: Env) -> bool:
    return resolve_node_exe(env.layout.releases) is not None


def _prefect_ok(env: Env) -> bool:
    return (env.layout.releases / "prefect-venv" / "Scripts" / "python.exe").is_file()


def _opencode_ok(env: Env) -> bool:
    return (env.layout.releases / "opencode" / "opencode.exe").is_file()


def _opencode_mcp_ok(env: Env) -> bool:
    return (env.layout.releases / "opencode-mcp" / "package.json").is_file()


def _mcp_proxy_ok(env: Env) -> bool:
    return (env.layout.releases / "mcp-proxy-venv" / "Scripts" / "python.exe").is_file()


def _configure_ok(env: Env) -> bool:
    return ((env.layout.config / "opencode.jsonc").is_file()
            and (env.layout.root / "bin" / "prefect-run.cmd").is_file())


def _step_python(env: Env) -> None:
    c = component_by_name(env.manifest, "python")
    assert c is not None
    if _skip_if_done(env, "python", c.version):
        return
    # The installer runs under the Python provisioned by bootstrap.ps1.
    if sys.version_info[:2] != (3, 13):
        raise RuntimeError(f"expected Python 3.13, got {sys.version.split()[0]}")
    record(env.journal, "python", c.version, "ok", f"python {sys.version.split()[0]}", now_iso())


def _step_node(env: Env) -> None:
    c = component_by_name(env.manifest, "node")
    assert c is not None
    if _skip_if_done(env, "node", c.version, _node_ok):
        return
    dest = env.layout.releases / "node"
    dest.mkdir(parents=True, exist_ok=True)
    archive = env.layout.releases / "node.zip"
    env.runner.download(c.source, archive)
    _verify_download(env, "node", archive)
    env.runner.extract(archive, dest)
    _require(_node_ok(env), f"node.exe not found under {dest}")
    record(env.journal, "node", c.version, "ok", f"installed {c.version}", now_iso())


def _step_prefect(env: Env) -> None:
    c = component_by_name(env.manifest, "prefect")
    assert c is not None
    if _skip_if_done(env, "prefect", c.version, _prefect_ok):
        return
    dest = env.layout.releases / "prefect-venv"
    _run_checked(env.runner, [sys.executable, "-m", "venv", str(dest)], "create prefect venv")
    _run_checked(env.runner, [str(dest / "Scripts" / "python.exe"), "-m", "pip",
                              "install", *c.install.get("args", [])], "install prefect")
    _require(_prefect_ok(env), f"{dest / 'Scripts' / 'python.exe'} missing")
    record(env.journal, "prefect", c.version, "ok", f"installed {c.version} (version pin)", now_iso())


def _step_opencode(env: Env) -> None:
    c = component_by_name(env.manifest, "opencode")
    assert c is not None
    if _skip_if_done(env, "opencode", c.version, _opencode_ok):
        return
    dest = env.layout.releases / "opencode"
    dest.mkdir(parents=True, exist_ok=True)
    archive = env.layout.releases / "opencode.zip"
    env.runner.download(c.source, archive)
    _verify_download(env, "opencode", archive)
    env.runner.extract(archive, dest)
    _require(_opencode_ok(env), f"{dest / 'opencode.exe'} missing")
    record(env.journal, "opencode", c.version, "ok", f"installed {c.version}", now_iso())


def _step_opencode_mcp(env: Env) -> None:
    c = component_by_name(env.manifest, "opencode-mcp")
    assert c is not None
    if _skip_if_done(env, "opencode-mcp", c.version, _opencode_mcp_ok):
        return
    dest = env.layout.releases / "opencode-mcp"
    dest.mkdir(parents=True, exist_ok=True)
    args = [str(a).replace("<dest>", str(dest)) for a in c.install.get("args", [])]
    _run_checked(env.runner, npm_command(env.layout.releases, args),
                 "npm install opencode-mcp")
    _require(_opencode_mcp_ok(env), f"{dest / 'package.json'} missing")
    record(env.journal, "opencode-mcp", c.version, "ok", f"installed {c.version} (npm pin)", now_iso())


def _step_mcp_proxy(env: Env) -> None:
    c = component_by_name(env.manifest, "mcp-proxy")
    assert c is not None
    if _skip_if_done(env, "mcp-proxy", c.version, _mcp_proxy_ok):
        return
    dest = env.layout.releases / "mcp-proxy-venv"
    _run_checked(env.runner, [sys.executable, "-m", "venv", str(dest)], "create mcp-proxy venv")
    _run_checked(env.runner, [str(dest / "Scripts" / "python.exe"), "-m", "pip",
                              "install", *c.install.get("args", [])], "install mcp-proxy")
    _require(_mcp_proxy_ok(env), f"{dest / 'Scripts' / 'python.exe'} missing")
    record(env.journal, "mcp-proxy", c.version, "ok", f"installed {c.version} (version pin)", now_iso())


def _step_configure(env: Env) -> None:
    """Apply config: loopback opencode.jsonc + Prefect wrapper. No secrets."""
    version = "loopback"
    if _skip_if_done(env, "configure", version, _configure_ok):
        return
    env.layout.config.mkdir(parents=True, exist_ok=True)
    env.runner.write_text(env.layout.config / "opencode.jsonc", opencode_loopback_config())
    env.runner.write_text(env.layout.root / "bin" / "prefect-run.cmd", prefect_run_wrapper())
    _require(_configure_ok(env), "config/opencode.jsonc or bin/prefect-run.cmd missing")
    record(env.journal, "configure", version, "ok", "loopback config + wrapper applied", now_iso())


def _step_ngrok(env: Env) -> None:
    """Optional MCP ingress: only when opted in AND secrets set AND config really
    restricts shell/execute (read from the applied config, not a flag)."""
    from .ngrok import ngrok_enabled, render_ngrok_policy
    c = component_by_name(env.manifest, "ngrok")
    assert c is not None
    version = c.version
    if _skip_if_done(env, "ngrok", version):
        return
    config_text = ""
    try:
        config_text = env.runner.read_text(env.layout.config / "opencode.jsonc")
    except Exception:
        config_text = ""
    ok, reason = ngrok_enabled(
        env.apply_ngrok,
        env.secrets.exists("MCP_BEARER"),
        env.secrets.exists("NGROK_AUTHTOKEN"),
        config_text,
    )
    if not ok:
        record(env.journal, "ngrok", version, "skipped", reason, now_iso())
        return
    bearer = env.secrets.load("MCP_BEARER") or ""
    env.runner.write_text(env.layout.config / "ngrok-policy.yml", render_ngrok_policy(bearer))
    record(env.journal, "ngrok", version, "ok", "MCP ingress enabled", now_iso())


STEPS: list[Step] = [
    Step("python", "Verify Python", "bootstrap", _step_python),
    Step("node", "Install Node.js", "bootstrap", _step_node),
    Step("prefect", "Install Prefect", "bootstrap", _step_prefect),
    Step("opencode", "Install OpenCode", "prefect", _step_opencode),
    Step("opencode-mcp", "Install opencode-mcp", "prefect", _step_opencode_mcp),
    Step("mcp-proxy", "Install mcp-proxy", "prefect", _step_mcp_proxy),
    Step("configure", "Apply loopback config", "prefect", _step_configure),
    Step("ngrok", "Optional ngrok MCP ingress", "prefect", _step_ngrok),
]


def run_steps(env: Env, steps: list[Step] | None = None) -> dict:
    """Run steps in order; idempotent; stops on unverified (no bypass)."""
    steps = steps or STEPS
    unverified = unverified_components(env.manifest)
    if unverified:
        names = ", ".join(c.name for c in unverified)
        return {"status": "blocked-unverified", "detail": f"unverified: {names}",
                "steps": list(env.journal.keys())}

    results: list[dict] = []
    for s in steps:
        try:
            s.run(env)
            e = env.journal.get(s.id, {})
            results.append({"id": s.id, "phase": s.phase,
                            "status": e.get("status", "ok")})
        except Exception as exc:  # noqa: BLE001
            results.append({"id": s.id, "phase": s.phase,
                            "status": "error", "detail": type(exc).__name__})
            save_journal(env.layout.journal_path, env.journal)
            return {"status": "error", "step": s.id,
                    "detail": type(exc).__name__, "steps": results}
    save_journal(env.layout.journal_path, env.journal)
    return {"status": "ok", "steps": results}


def opencode_loopback_config() -> str:
    """Loopback OpenCode config: shell/execute denied, Prefect wrapper allowed."""
    return (
        "{\n"
        '  "$schema": "https://opencode.ai/config.json",\n'
        '  "model": "deepseek/deepseek-v4-pro",\n'
        '  "automations": false,\n'
        '  "permissions": [\n'
        '    { "action": "shell", "resource": "*", "effect": "deny" },\n'
        '    { "action": "shell", "resource": "*prefect-run.cmd*", "effect": "allow" },\n'
        '    { "action": "execute", "resource": "*", "effect": "deny" }\n'
        "  ]\n"
        "}\n"
    )


def prefect_run_wrapper() -> str:
    """Thin Prefect wrapper (root-relative, by name). Not an orchestration kernel."""
    return (
        "@echo off\r\n"
        "setlocal\r\n"
        "set \"ROOT=%~dp0..\"\r\n"
        "set \"PREFECT_HOME=%ROOT%\\state\\prefect-home\"\r\n"
        "set \"PREFECT_API_URL=http://127.0.0.1:4200/api\"\r\n"
        "set \"PY=%ROOT%\\releases\\prefect-venv\\Scripts\\python.exe\"\r\n"
        "if \"%~1\"==\"\" goto usage\r\n"
        "if /I \"%~1\"==\"flow\" goto flow\r\n"
        "if /I \"%~1\"==\"test\" goto test\r\n"
        "goto usage\r\n"
        ":flow\r\n"
        "if \"%~2\"==\"\" goto usage\r\n"
        "if not exist \"%ROOT%\\catalog\\%~2\\flow.py\" ( echo FLOW_NOT_FOUND %~2 & exit /b 3 )\r\n"
        "shift\r\n"
        "\"%PY%\" \"%ROOT%\\catalog\\%~1\\flow.py\"\r\n"
        "exit /b %ERRORLEVEL%\r\n"
        ":test\r\n"
        "if \"%~2\"==\"\" goto usage\r\n"
        "if not exist \"%ROOT%\\catalog\\%~2\" ( echo FLOW_NOT_FOUND %~2 & exit /b 3 )\r\n"
        "\"%PY%\" -m unittest discover -s \"%ROOT%\\catalog\\%~2\" -p \"test_*.py\" -v\r\n"
        "exit /b %ERRORLEVEL%\r\n"
        ":usage\r\n"
        "echo usage: prefect-run.cmd flow ^<name^> ^| test ^<name^>\r\n"
        "exit /b 2\r\n"
    )


def load_env(layout: layout_mod.Layout, secrets: SecretStore, runner: Runner,
             apply_ngrok: bool = False,
             manifest: list[Component] | None = None) -> Env:
    return Env(
        layout=layout,
        manifest=manifest if manifest is not None else load_manifest(),
        secrets=secrets,
        runner=runner,
        journal=load_journal(layout.journal_path),
        apply_ngrok=apply_ngrok,
    )
