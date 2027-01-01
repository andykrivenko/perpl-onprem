#!/usr/bin/env python3
"""Generate requirements/mcp-proxy.txt with sha256 hashes for the whole tree.

The installer builds releases\\mcp-proxy-venv with pip --require-hashes, so the
requirements file has to name every transitive dependency with the hash of the
file pip will download. This script produces that file reproducibly:

1. Reads the pinned mcp-proxy version from releases/manifest.json.
2. Resolves the tree for CPython 3.13 twice, once for Windows and once for
   Linux, with uv (``uv pip compile --python-platform``). Resolution has to
   evaluate environment markers for the target platform: pip's own --platform
   switch only selects wheels and keeps the markers of the machine it runs on,
   so a Windows-only dependency such as pywin32 silently fell out of the file
   and the node's ``pip --require-hashes`` stopped with exit 1 (defect D60). uv
   evaluates the markers of the target, so the Windows tree carries what Windows
   installs. A package that exists on both platforms must have the same version;
   a package that exists on one platform only is written with that platform's
   marker, so a Linux run of the same file does not ask for a Windows wheel.
3. Fetches the PyPI metadata of every resolved name and version and writes the
   hash of each file that can be installed on those two targets: sdists,
   py3-none-any wheels, and wheels for win_amd64 or manylinux x86_64 (the
   manylinux2014_x86_64 tag and its newer manylinux_x_y_x86_64 spelling). Wheels
   of other platforms are left out on purpose: they cannot be installed on
   either target, and carrying them would hide a platform switch instead of
   showing it.

The output is sorted and carries no timestamps, so two runs against the same
PyPI state give byte-identical files. A new upstream release can change the
resolved tree: that shows up as a diff to review, which is the point of locking.

Usage: python3 tools/gen-mcp-proxy-hashes.py [--check]
  --check  compare with the file on disk and exit 1 on a difference
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "releases" / "manifest.json"
OUTPUT = ROOT / "requirements" / "mcp-proxy.txt"
PACKAGE = "mcp-proxy"
PYTHON_VERSION = "3.13"
# Resolved platforms and the markers that mark a package living on only one of
# them. The marker is written without spaces at all: PEP 508 allows it, and the
# file keeps one pin per line in the compact form the gate tests parse.
PLATFORMS = ("windows", "linux")
PLATFORM_MARKERS = {"windows": 'sys_platform=="win32"', "linux": 'sys_platform!="win32"'}
# Wheel platform tags that install on the two targets: the Windows node takes
# win_amd64, Linux CI takes manylinux2014_x86_64 and its manylinux_x_y spelling.
TARGET_TAGS = ("win_amd64", "manylinux2014_x86_64", "manylinux")


def pinned_version() -> str:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return str(manifest["entries"][PACKAGE]["version"])


def uv_executable() -> str:
    """uv from PATH: pip cannot evaluate the markers of a foreign platform (D60)."""
    found = shutil.which("uv")
    if not found:
        raise SystemExit(
            "uv is not found in PATH. The Windows resolution has to evaluate the markers "
            "of the target (sys_platform) and pip --platform does not: pywin32 fell out of "
            "the file and the node install stopped with exit 1. Install uv and rerun."
        )
    return found


def locked_versions() -> dict[str, str]:
    """Versions already locked in the file: they stay until they are raised by hand.

    Without this constraint a rerun would pull fresh transitive releases and move
    the installed tree as a side effect of an unrelated edit (defect D60: a
    deliberate version bump is an edit of the file, not a generator side effect).
    """
    if not OUTPUT.exists():
        return {}
    locked: dict[str, str] = {}
    for line in OUTPUT.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "==" not in line:
            continue
        name, got = line.split("==", 1)
        locked[name.strip().lower().replace("_", "-")] = got.split(";", 1)[0].split("\\", 1)[0].strip()
    return locked


def resolve(version: str, platform: str, workdir: Path) -> dict[str, str]:
    """Resolve the tree for one platform: name -> version, markers of the target honoured."""
    pin = workdir / f"pin-{platform}.txt"
    pin.write_text(f"{PACKAGE}=={version}\n", encoding="utf-8", newline="\n")
    locked = locked_versions()
    locked.pop(PACKAGE, None)
    constraints = workdir / "constraints.txt"
    constraints.write_text(
        "".join(f"{name}=={ver}\n" for name, ver in sorted(locked.items())),
        encoding="utf-8",
        newline="\n",
    )
    out = workdir / f"tree-{platform}.txt"
    cmd = [
        uv_executable(), "pip", "compile", "--quiet",
        "--python-version", PYTHON_VERSION,
        "--python-platform", platform,
        "--no-header", "--no-annotate",
        "--output-file", str(out),
        "--constraint", str(constraints),
        str(pin),
    ]
    done = subprocess.run(cmd, capture_output=True, text=True)
    if done.returncode != 0:
        raise SystemExit(f"uv pip compile failed for {platform}:\n{done.stderr[-2000:]}")
    tree: dict[str, str] = {}
    for line in out.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "==" not in line:
            continue
        name, got = line.split("==", 1)
        name = name.strip().lower().replace("_", "-")
        got = got.split(";", 1)[0].split("\\", 1)[0].strip()
        if name in tree and tree[name] != got:
            raise SystemExit(f"resolution gave two versions of {name} on {platform}")
        tree[name] = got
    if not tree:
        raise SystemExit(f"no packages were resolved for {platform}")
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


def render(version: str, tree: dict[str, str], markers: dict[str, str]) -> str:
    lines = [
        "# Generated by tools/gen-mcp-proxy-hashes.py from releases/manifest.json.",
        "# Do not edit by hand: rerun the generator and review the diff.",
        f"# Top pin {PACKAGE}=={version}; the whole tree is locked, every package",
        "# names the sha256 of each file pip may install on the Windows node or on",
        "# Linux CI. Trees for Windows and Linux were resolved with uv, which",
        "# evaluates the markers of the target platform: a package that only one",
        "# platform installs carries that platform's marker (pywin32 on win32).",
        "",
    ]
    for name in sorted(tree):
        pin = f"{name}=={tree[name]}"
        if name in markers:
            pin = f"{pin};{markers[name]}"
        digests = file_hashes(name, tree[name])
        lines.append(pin + " \\")
        for index, digest in enumerate(digests):
            suffix = " \\" if index < len(digests) - 1 else ""
            lines.append(f"    --hash=sha256:{digest}{suffix}")
    return "\n".join(lines) + "\n"


def main() -> int:
    version = pinned_version()
    trees = {}
    with tempfile.TemporaryDirectory() as tmp:
        workdir = Path(tmp)
        for platform in PLATFORMS:
            trees[platform] = resolve(version, platform, workdir)
    first, second = (trees[p] for p in PLATFORMS)
    moved = sorted(n for n in set(first) & set(second) if first[n] != second[n])
    if moved:
        raise SystemExit(
            "the same package resolves to different versions per platform, "
            f"no silent platform branch is allowed: {[(n, first[n], second[n]) for n in moved]}"
        )
    tree = dict(first)
    markers = {}
    for name in sorted(set(second) - set(first)):
        tree[name] = second[name]
        markers[name] = PLATFORM_MARKERS[PLATFORMS[1]]
    for name in sorted(set(first) - set(second)):
        markers[name] = PLATFORM_MARKERS[PLATFORMS[0]]
    for platform in PLATFORMS:
        if PACKAGE not in trees[platform]:
            raise SystemExit(f"{PACKAGE} is absent from the resolved tree of {platform}")
        if trees[platform][PACKAGE] != version:
            raise SystemExit(
                f"resolution gave {PACKAGE} {trees[platform][PACKAGE]} on {platform}, manifest says {version}"
            )
    text = render(version, tree, markers)
    if "--check" in sys.argv[1:]:
        current = OUTPUT.read_text(encoding="utf-8") if OUTPUT.exists() else ""
        if current != text:
            raise SystemExit(f"{OUTPUT} is not what the generator produces")
        print(f"{OUTPUT.name}: up to date, {len(tree)} packages")
        return 0
    OUTPUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"{OUTPUT.name}: written, {len(tree)} packages, {len(text.encode('utf-8'))} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
