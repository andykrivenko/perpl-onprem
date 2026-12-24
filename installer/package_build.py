"""Distributable ZIP build + integrity/secret scan (stdlib only, no network).

Builds the Perpl_onprem ZIP from the allowlist, writes SHA256SUMS + a contents
manifest, and verifies the unpacked archive contains no secrets, cache, or H2
data. Used both by `build/build.py` and by the Prefect validation flow.
"""
from __future__ import annotations

import hashlib
import re
import tempfile
import zipfile
from pathlib import Path

from . import __version__

ACCESS_VERSION = "0.2.0"

DENY_SUBSTRINGS = ("__pycache__", ".pyc", "reports/", "dist/", "state/",
                   "secrets/", ".zip", ".bin", ".tmp", ".log", ".git")

# Tight value patterns for the unpack scan (avoid matching the scanner's own
# marker definitions or references to secret NAMES like "MCP_BEARER").
PEM_RE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
BEARER_TOKEN_RE = re.compile(r"Bearer [A-Za-z0-9_\-]{24,}")
FORBIDDEN_FILE_SUFFIXES = (".pyc", ".bin", ".pem", ".key", ".env", ".pw", ".log")
FORBIDDEN_PATH_PARTS = ("__pycache__", "state/", "secrets/", "reports/", "dist/")

TEXT_EXTS = (".py", ".ps1", ".json", ".jsonc", ".yml", ".yaml", ".md", ".txt",
             ".cmd", ".bat", ".toml", ".ini", ".cfg")


def sha256_of_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_of_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_allowlist(package_root: Path, name: str = "allowlist.txt") -> list[str]:
    path = package_root / "build" / name
    if not path.exists():
        return ["installer", "catalog", "tests", "manifests", "bootstrap",
                "docs", "plans", "roles", "instructions", "README.md"]
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        out.append(line)
    return out


def _allowed(rel: str, prefixes: list[str]) -> bool:
    posix = rel.replace("\\", "/")
    for p in prefixes:
        p = p.strip().replace("\\", "/").rstrip("/")
        if not p:
            continue
        if posix == p or posix.startswith(p + "/"):
            return True
    return False


def _denied(rel: str) -> bool:
    posix = rel.replace("\\", "/")
    return any(d in posix for d in DENY_SUBSTRINGS)


def collect_files(package_root: Path, allowlist_name: str = "allowlist.txt") -> list[Path]:
    prefixes = load_allowlist(package_root, allowlist_name)
    files = []
    for p in sorted(package_root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(package_root).as_posix()
        if not _allowed(rel, prefixes) or _denied(rel):
            continue
        files.append(p)
    return files


def build_dist(package_root: Path, dist_dir: Path | None = None,
               allowlist_name: str = "allowlist.txt", zip_stem: str = "Perpl_onprem",
               version: str = __version__, sums_name: str = "SHA256SUMS",
               contents_name: str = "contents.txt") -> dict:
    files = collect_files(package_root, allowlist_name)
    dist_dir = dist_dir or (package_root / "dist")
    dist_dir.mkdir(parents=True, exist_ok=True)
    zip_path = dist_dir / f"{zip_stem}-{version}.zip"
    contents: list[str] = [f"# {zip_stem} contents manifest", f"# version {version}", ""]

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            rel = f.relative_to(package_root).as_posix()
            zf.write(f, arcname=rel)
            contents.append(f"{rel}\t{f.stat().st_size}\t{sha256_of_file(f)}")

    zip_sha = sha256_of_file(zip_path)
    (dist_dir / sums_name).write_text(f"{zip_sha}  {zip_path.name}\n", encoding="utf-8")
    (dist_dir / contents_name).write_text("\n".join(contents) + "\n", encoding="utf-8")
    return {
        "zip_path": str(zip_path),
        "sha256": zip_sha,
        "size": zip_path.stat().st_size,
        "file_count": len(files),
        "contents_path": str(dist_dir / contents_name),
    }


def build_access_dist(package_root: Path, dist_dir: Path | None = None) -> dict:
    return build_dist(package_root, dist_dir,
                      allowlist_name="allowlist-access.txt",
                      zip_stem="Perpl_access",
                      version=ACCESS_VERSION,
                      sums_name="SHA256SUMS.access",
                      contents_name="contents-access.txt")


def _scan_text(text: str) -> list[str]:
    issues: list[str] = []
    if PEM_RE.search(text):
        issues.append("private-key-block")
    if BEARER_TOKEN_RE.search(text):
        issues.append("bearer-token-like")
    return issues


def verify_dist(zip_path: Path, extract_root: Path | None = None) -> dict:
    """Extract the ZIP and verify: no forbidden files, no secrets, no cache."""
    issues: list[str] = []
    names: list[str] = []
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        for n in names:
            low = n.replace("\\", "/").lower()
            if any(part in low for part in FORBIDDEN_PATH_PARTS) \
                    or n.lower().endswith(FORBIDDEN_FILE_SUFFIXES):
                issues.append(f"forbidden-file-in-zip:{n}")
        tmp = extract_root or Path(tempfile.mkdtemp(prefix="perpl_verify_"))
        zf.extractall(tmp)
    file_count = 0
    for p in sorted(tmp.rglob("*")):
        if not p.is_file():
            continue
        file_count += 1
        if p.suffix.lower() in TEXT_EXTS:
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for issue in _scan_text(text):
                issues.append(f"{p.relative_to(tmp)}: {issue}")
    return {"ok": not issues, "issues": issues, "file_count": file_count,
            "zip_entries": len(names), "extract_root": str(tmp)}
