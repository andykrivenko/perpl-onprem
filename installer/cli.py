"""Single local run entry point (invoked by bootstrap.ps1 after Python is ready).

Default (no --apply): diagnose read-only, print plan, make NO changes.
--apply requires explicit confirmation (--yes or interactive 'YES').

Order: diagnose -> plan -> verify authenticity/versions -> (confirm) -> apply ->
report. Stops on any component without a trusted integrity proof (no bypass).
"""
from __future__ import annotations

import argparse
import shutil
import socket
import sys
from pathlib import Path

from . import __version__, PACKAGE_NAME
from . import layout as layout_mod
from .manifest import load_manifest, manifest_summary, unverified_components
from .runner import SubprocessRunner
from .secrets import make_store
from .state import load_journal
from .steps import load_env, run_steps


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def diagnose() -> dict:
    import platform
    return {
        "os": platform.system(),
        "release": platform.release(),
        "arch": platform.machine(),
        "is_windows_x64": (platform.system() == "Windows"
                           and platform.machine().lower() in ("amd64", "x86_64")),
        "python": sys.version.split()[0],
        "node": shutil.which("node"),
        "npm": shutil.which("npm"),
        "uv": shutil.which("uv"),
        "ports": {"4097_free": _port_free(4097),
                  "4200_free": _port_free(4200),
                  "8080_free": _port_free(8080)},
    }


def confirm(assume_yes: bool) -> bool:
    if assume_yes:
        return True
    try:
        answer = input("Type YES to apply changes (anything else aborts): ")
    except EOFError:
        return False
    return answer.strip().upper() == "YES"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog=PACKAGE_NAME,
                                description="Portable installer (diagnose by default)")
    p.add_argument("--root", type=Path, default=Path.cwd() / "perpl_onprem",
                   help="install root (default: ./perpl_onprem)")
    p.add_argument("--manifest", type=Path, default=None)
    p.add_argument("--apply", action="store_true",
                   help="apply install steps (default: diagnose only)")
    p.add_argument("--yes", action="store_true",
                   help="skip interactive confirmation")
    p.add_argument("--ngrok", action="store_true",
                   help="opt in to optional ngrok MCP ingress (still gated by real checks)")
    p.add_argument("--version", action="version", version=f"{PACKAGE_NAME} {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    facts = diagnose()
    layout = layout_mod.Layout(args.root)
    manifest = load_manifest(args.manifest)

    print(f"{PACKAGE_NAME} {__version__} — diagnose")
    for k, v in facts.items():
        print(f"  {k}: {v}")
    print(manifest_summary(manifest))

    unverified = unverified_components(manifest)
    if unverified:
        names = ", ".join(f"{c.name}@{c.version}" for c in unverified)
        print(f"UNVERIFIED DEPENDENCIES (no trusted integrity proof): {names}")

    if not args.apply:
        print("No changes made (diagnose only). Use --apply --yes to install.")
        return 0 if facts["is_windows_x64"] else 2

    # verify phase: stop on unverified (NO bypass exists)
    if unverified:
        print("STOPPED: unverified dependencies (integrity not provable).")
        return 3

    if not confirm(args.yes):
        print("Aborted by user.")
        return 4

    layout.ensure_dirs()
    secrets = make_store(layout.secrets_dir, use_dpapi=(sys.platform == "win32"))
    runner = SubprocessRunner()
    env = load_env(layout, secrets, runner, apply_ngrok=args.ngrok, manifest=manifest)
    result = run_steps(env)
    print(f"APPLY RESULT: {result['status']}")
    if result.get("detail"):
        print(f"  detail: {result['detail']}")
    for s in result.get("steps", []):
        print(f"  - {s['id']} [{s['phase']}] -> {s['status']}")

    journal = load_journal(layout.journal_path)
    print(f"Journal steps: {len(journal)}")
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
