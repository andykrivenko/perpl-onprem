"""Pinned component manifest with official sources and TRUSTED integrity proofs.

Every required component carries a trusted integrity proof (official checksum or
verifiable signature). There is no unverified-bypass flag: a component without
proof (`method == "none"`) stops the installer.

integrity.method:
  - "sha256"       : trusted SHA-256 (hex in `value`) from an official source
  - "pkg"          : package-manager version pin (PyPI/npm), source HTTPS
  - "none"         : NO PROOF -> installer stops on this step
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import PACKAGE_NAME

UNVERIFIED_METHOD = "none"


@dataclass(frozen=True)
class Component:
    name: str
    version: str
    kind: str
    source: str
    install: dict[str, Any]
    integrity: dict[str, Any]
    required: bool = True

    @property
    def integrity_method(self) -> str:
        return str(self.integrity.get("method", UNVERIFIED_METHOD))


# --------------------------------------------------------------------------- #
# Portable CPython (python-build-standalone, astral-sh) — no MSI (headless-safe)
# --------------------------------------------------------------------------- #

PYTHON_BUILD_VERSION = "3.13.18"
PYTHON_BUILD_DATE = "20261215"
PYTHON_BUILD_SHA256 = "92289fa6f7d1a60d0f2d16518af4e18061a6a2f9408876ff8b74a7c7e87c212b"


def python_asset_name(version: str = PYTHON_BUILD_VERSION,
                      build_date: str = PYTHON_BUILD_DATE) -> str:
    return f"cpython-{version}+{build_date}-x86_64-pc-windows-msvc-install_only.tar.gz"


def python_download_url(version: str = PYTHON_BUILD_VERSION,
                        build_date: str = PYTHON_BUILD_DATE) -> str:
    return ("https://github.com/astral-sh/python-build-standalone/releases/download/"
            f"{build_date}/{python_asset_name(version, build_date)}")


def python_sha256_matches(actual: str, expected: str = PYTHON_BUILD_SHA256) -> bool:
    return actual.strip().lower() == expected.strip().lower()


# --------------------------------------------------------------------------- #
# Trusted checksums (verified 2026-12-19 from official sources):
#  - node:        https://nodejs.org/dist/v22.24.0/SHASUMS256.txt
#  - opencode:    GitHub release v2.6.4 asset digest (api.github.com)
#  - opencode-mcp: npm registry dist.shasum
#  - mcp-proxy:   https://pypi.org/pypi/mcp-proxy/0.15.2/json (wheel sha256)
#  - prefect:     https://pypi.org/pypi/prefect/3.9.8/json (wheel sha256)
#  - python:      portable CPython (python-build-standalone), SHA-256 pinned
# --------------------------------------------------------------------------- #

MANIFEST: list[Component] = [
    Component(
        name="python",
        version="3.13.18",
        kind="runtime",
        source=python_download_url(),
        install={"method": "download-extract", "dest": "releases/python"},
        integrity={"method": "sha256", "value": PYTHON_BUILD_SHA256},
    ),
    Component(
        name="node",
        version="22.24.0",
        kind="runtime",
        source="https://nodejs.org/dist/v22.24.0/node-v22.24.0-win-x64.zip",
        install={"method": "download-extract", "dest": "releases/node"},
        integrity={"method": "sha256",
                   "value": "4263b6f719b291ceec663d4416100e745429f3981e76eb97d362409e635e3366"},
    ),
    Component(
        name="prefect",
        version="3.9.8",
        kind="pip-package",
        source="https://pypi.org/project/prefect/3.9.8/",
        install={"method": "pip", "dest": "releases/prefect-venv",
                 "args": ["prefect==3.9.8"]},
        integrity={"method": "pkg", "value": "3.9.8",
                   "sha256_wheel": "c262001230a21a19879bab3e89b7afdf087b355c3d822a93e6f5d2fb723f7f68"},
    ),
    Component(
        name="opencode",
        version="2.6.4",
        kind="binary",
        source="https://github.com/anomalyco/opencode/releases/download/v2.6.4/opencode-windows-x64.zip",
        install={"method": "download-extract", "dest": "releases/opencode"},
        integrity={"method": "sha256",
                   "value": "7c4144022253c815081f220c9a41ec1dd0177f731b3c82a433d581aea9d7b760"},
    ),
    Component(
        name="opencode-mcp",
        version="4.0.0",
        kind="npm-package",
        source="https://github.com/AlaeddineMessadi/opencode-mcp",
        install={"method": "npm", "dest": "releases/opencode-mcp",
                 "args": ["install", "--prefix", "<dest>", "opencode-mcp@4.0.0"]},
        integrity={"method": "pkg", "value": "4.0.0",
                   "shasum": "dbd7044b82603c137b8e35a5e7598cd212be4418"},
    ),
    Component(
        name="mcp-proxy",
        version="0.15.2",
        kind="python-package",
        source="https://github.com/sparfenyuk/mcp-proxy",
        install={"method": "pip", "dest": "releases/mcp-proxy-venv",
                 "args": ["mcp-proxy==0.15.2"]},
        integrity={"method": "pkg", "value": "0.15.2",
                   "sha256_wheel": "2852c15356310e746e0ca4b8b90d55077b52d6f0e34320b4bbaadbea5024bac2"},
    ),
    Component(
        name="ngrok",
        version="latest",
        kind="binary",
        source="https://ngrok.com/download",
        install={"method": "manual", "dest": "releases/ngrok",
                 "note": "optional MCP ingress; owner installs binary + authtoken"},
        integrity={"method": "manual", "note": "optional; owner verifies at install time"},
        required=False,
    ),
]


def load_manifest(path: Path | None = None) -> list[Component]:
    if path is None:
        return list(MANIFEST)
    data = json.loads(path.read_text(encoding="utf-8"))
    out: list[Component] = []
    for c in data.get("components", []):
        out.append(Component(
            name=c["name"], version=c["version"], kind=c.get("kind", ""),
            source=c.get("source", ""), install=c.get("install", {}),
            integrity=c.get("integrity", {"method": UNVERIFIED_METHOD}),
            required=c.get("required", True),
        ))
    return out


def component_by_name(manifest: list[Component], name: str) -> Component | None:
    for c in manifest:
        if c.name == name:
            return c
    return None


def unverified_components(manifest: list[Component]) -> list[Component]:
    """Components whose integrity cannot be proven -> install must stop (no bypass)."""
    return [c for c in manifest if c.integrity_method == UNVERIFIED_METHOD and c.required]


def manifest_summary(manifest: list[Component]) -> str:
    lines = [f"{PACKAGE_NAME} manifest:"]
    for c in manifest:
        flag = "required" if c.required else "optional"
        lines.append(f"  - {c.name} {c.version} [{flag}, integrity={c.integrity_method}] {c.source}")
    return "\n".join(lines)
