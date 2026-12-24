"""Prefect flow `perpl-installer` — runs the "prefect" phase on the laptop.

After bootstrap.ps1 provisions Python and the installer installs Node/Python/
Prefect, this flow (run BY NAME) performs the remaining steps: OpenCode,
opencode-mcp, mcp-proxy, loopback config, and the optional gated ngrok ingress.

It imports the portable `installer` package from the package root (parents[2]).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from installer import layout as layout_mod  # noqa: E402
from installer.manifest import load_manifest  # noqa: E402
from installer.runner import SubprocessRunner  # noqa: E402
from installer.secrets import make_store  # noqa: E402
from installer.steps import STEPS, load_env, run_steps  # noqa: E402

from prefect import flow  # noqa: E402


@flow(name="perpl-installer")
def perpl_installer_flow(root: str, apply_ngrok: bool = False,
                         manifest_path: str | None = None) -> dict:
    layout = layout_mod.Layout(Path(root))
    manifest = load_manifest(Path(manifest_path) if manifest_path else None)
    layout.ensure_dirs()
    secrets = make_store(layout.secrets_dir, use_dpapi=(os.name == "nt"))
    runner = SubprocessRunner()
    env = load_env(layout, secrets, runner, apply_ngrok=apply_ngrok, manifest=manifest)
    prefect_steps = [s for s in STEPS if s.phase == "prefect"]
    return run_steps(env, steps=prefect_steps)


if __name__ == "__main__":
    import argparse
    import json
    p = argparse.ArgumentParser()
    p.add_argument("--root", default=str(_ROOT))
    p.add_argument("--ngrok", action="store_true")
    a = p.parse_args()
    result = perpl_installer_flow(a.root, apply_ngrok=a.ngrok)
    print(json.dumps(result, ensure_ascii=False, indent=2))
