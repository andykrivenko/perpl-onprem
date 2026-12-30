#!/usr/bin/env python3
"""Add sha256 hashes to requirements/prefect.txt so pip can run --require-hashes.

The installer builds releases\\prefect-venv with pip --require-hashes, so every
requirement pip may install has to name the hash of the file it downloads. The
pin set itself is not invented here: it is the freeze snapshot taken from the
live laptop_2 venv, which requirements/prefect.txt carries. This script only
attaches hashes to that existing set, reproducibly:

1. Reads the pins from requirements/prefect.txt (a hashed file is accepted: the
   hash continuation lines are ignored, so a rerun is idempotent).
2. Resolves the same pin set for the Windows target the venv is built on
   (CPython 3.13, win_amd64, --only-binary=:all:), with the file passed both as
   the requirement set and as the constraint set. Any package the resolution
   adds, drops or moves against the freeze is a hard stop with the difference
   named: a tree that resolves elsewhere must be reviewed, not silently locked.
3. Fetches the PyPI metadata of every pinned name and version and writes the
   hash of each file that can be installed on the Windows node or, for a future
   Linux consumer, from a pure wheel, sdist or manylinux x86_64 wheel. Wheels of
   other platforms are left out on purpose: they cannot be installed on either
   target, and carrying them would hide a platform switch instead of showing it.

The Windows target is the only one resolved on purpose. The venv exists only on
the Windows node, and this exact freeze has no Linux resolution at all: pip
reports a greenlet==3.5.6 dependency conflict for manylinux2014_x86_64, so a
two-platform comparison would stop on a platform the file is never installed on.

The output is sorted and carries no timestamps, so two runs against the same
PyPI state give byte-identical files. A new upstream release cannot change a
pinned version; if the freeze is retaken, the diff shows what moved.

Usage: python3 tools/gen-prefect-hashes.py [--check]
  --check  compare with the file on disk and exit 1 on a difference
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "requirements" / "prefect.txt"
MANIFEST = ROOT / "releases" / "manifest.json"
PACKAGE = "prefect"
PYTHON_VERSION = "3.13"
PLATFORM = "win_amd64"
TARGET_TAGS = ("win_amd64", "manylinux")


def normalise(name: str) -> str:
    """PEP 503 normalisation, so ruamel.yaml and ruamel-yaml are one name."""
    return name.lower().replace("_", "-").replace(".", "-")


def pins() -> dict[str, str]:
    """Read name -> version from the file, ignoring hash continuation lines."""
    if not SOURCE.exists():
        raise SystemExit(f"pin file is absent: {SOURCE}")
    found: dict[str, str] = {}
    for raw in SOURCE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("--hash"):
            continue
        pinned = line.rstrip("\\").strip()
        if "==" not in pinned:
            raise SystemExit(f"line is not an exact pin: {raw!r}")
        name, version = pinned.split("==", 1)
        found[normalise(name)] = version.strip()
    if not found:
        raise SystemExit(f"no pins were read from {SOURCE}")
    return found


def resolve(pinned: dict[str, str], workdir: Path) -> dict[str, str]:
    """Resolve the pin set for the Windows target, returning name -> version."""
    pin_file = workdir / "pins.txt"
    pin_file.write_text(
        "".join(f"{name}=={version}\n" for name, version in sorted(pinned.items())),
        encoding="utf-8", newline="\n",
    )
    dest = workdir / f"dl-{PLATFORM}"
    dest.mkdir()
    cmd = [
        sys.executable, "-m", "pip", "download", "--quiet", "--no-cache-dir",
        "--dest", str(dest), "--only-binary=:all:",
        "--python-version", PYTHON_VERSION, "--implementation", "cp",
        "--abi", "cp313", "--platform", PLATFORM,
        "--requirement", str(pin_file), "--constraint", str(pin_file),
    ]
    done = subprocess.run(cmd, capture_output=True, text=True)
    if done.returncode != 0:
        raise SystemExit(f"pip download failed for {PLATFORM}:\n{done.stderr[-2000:]}")
    tree: dict[str, str] = {}
    for wheel in sorted(dest.glob("*.whl")):
        parts = wheel.name[: -len(".whl")].split("-")
        if len(parts) < 5:
            raise SystemExit(f"unexpected wheel name: {wheel.name}")
        name = normalise(parts[0])
        got = parts[1]
        if name in tree and tree[name] != got:
            raise SystemExit(f"resolution gave two versions of {name} on {PLATFORM}")
        tree[name] = got
    if not tree:
        raise SystemExit(f"no wheels were resolved for {PLATFORM}")
    return tree


def wanted(filename: str) -> bool:
    if filename.endswith(".tar.gz") or filename.endswith(".zip"):
        return True
    if not filename.endswith(".whl"):
        return False
    tags = filename[: -len(".whl")].split("-")
    if len(tags) < 5:
        return False
    platform_tag = tags[-1]
    if platform_tag == "any":
        return True
    return any(token in platform_tag for token in TARGET_TAGS)


def file_hashes(name: str, version: str) -> list[str]:
    url = f"https://pypi.org/pypi/{name}/{version}/json"
    with urllib.request.urlopen(url, timeout=60) as response:
        payload = json.load(response)
    digests = {item["digests"]["sha256"] for item in payload["urls"] if wanted(item["filename"])}
    if not digests:
        raise SystemExit(f"no installable files with sha256 for {name} {version}")
    return sorted(digests)


def render(version: str, tree: dict[str, str]) -> str:
    lines = [
        "# Generated by tools/gen-prefect-hashes.py from the freeze snapshot in this file.",
        "# Do not edit by hand: rerun the generator and review the diff.",
        f"# Top pin {PACKAGE}=={version}; the whole tree is locked, every package",
        "# names the sha256 of each file pip may install. The tree is the freeze",
        f"# snapshot of the live laptop_2 venv; resolution was checked for {PLATFORM}",
        "# (CPython 3.13) and had to match the snapshot package for package.",
        "",
    ]
    for name in sorted(tree):
        pin = f"{name}=={tree[name]}"
        digests = file_hashes(name, tree[name])
        lines.append(pin + " \\")
        for index, digest in enumerate(digests):
            suffix = " \\" if index < len(digests) - 1 else ""
            lines.append(f"    --hash=sha256:{digest}{suffix}")
    return "\n".join(lines) + "\n"


def main() -> int:
    pinned = pins()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8-sig"))
    version = str(manifest["entries"][PACKAGE]["version"])
    if pinned.get(PACKAGE) != version:
        raise SystemExit(
            f"{SOURCE.name} pins {PACKAGE} {pinned.get(PACKAGE)}, the manifest says {version}"
        )
    with tempfile.TemporaryDirectory() as tmp:
        tree = resolve(pinned, Path(tmp))
    missing = sorted(set(pinned) - set(tree))
    extra = sorted(set(tree) - set(pinned))
    moved = sorted(n for n in set(pinned) & set(tree) if pinned[n] != tree[n])
    if missing or extra or moved:
        raise SystemExit(
            "resolved tree differs from the freeze snapshot, no silent lock is allowed: "
            f"only in snapshot: {missing}; only in resolution: {extra}; "
            f"versions differ: {[(n, pinned[n], tree[n]) for n in moved]}"
        )
    text = render(version, tree)
    if "--check" in sys.argv[1:]:
        current = SOURCE.read_text(encoding="utf-8") if SOURCE.exists() else ""
        if current != text:
            raise SystemExit(f"{SOURCE} is not what the generator produces")
        print(f"{SOURCE.name}: up to date, {len(tree)} packages")
        return 0
    SOURCE.write_text(text, encoding="utf-8", newline="\n")
    print(f"{SOURCE.name}: written, {len(tree)} packages, {len(text.encode('utf-8'))} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
