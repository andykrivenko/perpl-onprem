"""Concrete and fake runners (injectable for tests)."""
from __future__ import annotations

import shutil
import subprocess
import urllib.request
from pathlib import Path


def flatten_single_dir(dest: Path) -> None:
    """Normalize an extracted archive: if `dest` holds exactly one top-level
    directory, hoist its contents up so tools resolve regardless of the archive's
    internal layout (e.g. ``node-v22.24.0-win-x64/...`` vs a flat zip)."""
    if not dest.is_dir():
        return
    entries = list(dest.iterdir())
    if len(entries) == 1 and entries[0].is_dir():
        top = entries[0]
        for child in list(top.iterdir()):
            shutil.move(str(child), str(dest / child.name))
        shutil.rmtree(top)


class SubprocessRunner:
    """Real runner: downloads over HTTPS, extracts archives, runs commands."""

    def run(self, cmd: list[str], **kw) -> tuple[int, str, str]:
        timeout = kw.get("timeout", 1800)
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout or "", p.stderr or ""

    def download(self, url: str, dest: Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": "Perpl_onprem/0.1.0"})
        with urllib.request.urlopen(req, timeout=600) as resp, open(dest, "wb") as f:
            shutil.copyfileobj(resp, f)

    def extract(self, archive: Path, dest: Path) -> None:
        dest.mkdir(parents=True, exist_ok=True)
        shutil.unpack_archive(str(archive), str(dest))
        flatten_single_dir(dest)

    def write_text(self, path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def read_text(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")


class FakeRunner:
    """In-memory runner for synthetic tests; records calls, installs nothing real
    (but materializes expected artifacts under the layout so artifact checks pass)."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.files: dict[str, str] = {}
        self.fail_on: dict[str, Exception] = {}
        self.return_codes: dict[str, int] = {}

    def run(self, cmd: list[str], **kw) -> tuple[int, str, str]:
        key = cmd[0] if cmd else ""
        self.calls.append(("run", list(cmd)))
        if key in self.fail_on:
            raise self.fail_on[key]
        rc = self.return_codes.get(key, 0)
        # simulate venv creation: [<python>, "-m", "venv", <dest>]
        if len(cmd) >= 4 and cmd[1] == "-m" and cmd[2] == "venv":
            venv = Path(cmd[3])
            (venv / "Scripts").mkdir(parents=True, exist_ok=True)
            (venv / "Scripts" / "python.exe").write_bytes(b"")
        # simulate npm install: [<node>, <npm-cli.js>, "install", "--prefix", <dest>, ...]
        if "install" in cmd and "--prefix" in cmd:
            dest = Path(cmd[cmd.index("--prefix") + 1])
            dest.mkdir(parents=True, exist_ok=True)
            (dest / "package.json").write_text("{}", encoding="utf-8")
        return rc, "", ""

    def download(self, url: str, dest: Path) -> None:
        self.calls.append(("download", url, str(dest)))
        if url in self.fail_on:
            raise self.fail_on[url]
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"FAKE")

    def extract(self, archive: Path, dest: Path) -> None:
        self.calls.append(("extract", str(archive), str(dest)))
        dest.mkdir(parents=True, exist_ok=True)
        if "node" in str(archive):
            (dest / "node.exe").write_bytes(b"")
            npm_bin = dest / "node_modules" / "npm" / "bin"
            npm_bin.mkdir(parents=True, exist_ok=True)
            (npm_bin / "npm-cli.js").write_text("", encoding="utf-8")
        elif "opencode" in str(archive):
            (dest / "opencode.exe").write_bytes(b"")

    def write_text(self, path: Path, text: str) -> None:
        self.calls.append(("write", str(path)))
        self.files[str(path)] = text
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def read_text(self, path: Path) -> str:
        try:
            return path.read_text(encoding="utf-8")
        except OSError:
            return self.files.get(str(path), "")
