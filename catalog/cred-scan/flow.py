"""РЎРєР°РЅРёСЂРѕРІР°РЅРёРµ СѓС‚РµС‡РµРє СЃРµРєСЂРµС‚РѕРІ РЅР° laptop_2 (СЃР»РѕР№ РїРµСЂРµРЅРµСЃС‘РЅ СЃ СЌС‚Р°Р»РѕРЅР°).

РњРѕРґСѓР»СЊ РёС‰РµС‚ РІ С‚РµРєСЃС‚РѕРІС‹С… С„Р°Р№Р»Р°С… СЌРєР·РµРјРїР»СЏСЂР° С‚РѕС‡РЅРѕРµ Р·РЅР°С‡РµРЅРёРµ РґРµР№СЃС‚РІСѓСЋС‰РµРіРѕ
Bearer-С‚РѕРєРµРЅР° РјРѕСЃС‚Р°, РїСЂРёРІР°С‚РЅС‹Рµ РєР»СЋС‡Рё Рё С…Р°СЂР°РєС‚РµСЂРЅС‹Рµ РїСЂРµС„РёРєСЃС‹ РєР»СЋС‡РµР№. Р—РЅР°С‡РµРЅРёСЏ
РЅРёРєРѕРіРґР° РЅРµ РїРѕРїР°РґР°СЋС‚ РЅРё РІ РѕС‚С‡С‘С‚, РЅРё РІ Р¶СѓСЂРЅР°Р»: С‚РѕР»СЊРєРѕ РїСѓС‚СЊ, РЅРѕРјРµСЂ СЃС‚СЂРѕРєРё Рё РІРёРґ
РЅР°С…РѕРґРєРё.

Р—Р°РїСѓСЃРє: C:\\Perpl_onprem\\bin\\prefect-run.cmd flow cred-scan
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

from prefect import flow, get_run_logger

ROOT = Path(r"C:\Perpl_onprem")
TOKEN_PATH = ROOT / "state" / "secrets" / "mcp-bearer-token.txt"
REPORT = ROOT / "state" / "reports" / "cred-scan.md"

TEXT_EXTENSIONS = {".md", ".ps1", ".txt", ".py", ".json", ".jsonc", ".cmd", ".reg", ".bak", ".yml", ".yaml", ".cfg", ".ini"}
EXCLUDED_DIRS = {"logs", ".venv", "node_modules", "releases", "build", "bootstrap", "backup", "data"}
EXCLUDED_PATHS = {"state\\secrets", "state\\backup", "state\\probe"}
SELF = Path(__file__).resolve()
PATTERNS = [
    ("begin_private_key", "BEGIN PRIVATE KEY"),
    ("authorization_bearer", "Authorization: Bearer"),
    ("pplx_prefix", "pplx-"),
    ("sk_prefix", "sk-"),
]


def read_token(path: Path) -> str:
    """РўРѕРєРµРЅ Р±РµСЂС‘Рј РёР· СЃСЂРµРґС‹ СЃР»СѓР¶Р±С‹, С„Р°Р№Р» вЂ” С‚РѕР»СЊРєРѕ Р·Р°РїР°СЃРЅРѕР№ РїСѓС‚СЊ.

    Р¤Р°Р№Р» СЃ С‚РѕРєРµРЅРѕРј Р·Р°РєСЂС‹С‚ РїСЂР°РІР°РјРё РѕС‚ СЃР»СѓР¶РµР±РЅРѕР№ СѓС‡С‘С‚РєРё, РїРѕСЌС‚РѕРјСѓ РѕСЃРЅРѕРІРЅРѕР№
    РёСЃС‚РѕС‡РЅРёРє вЂ” РїРµСЂРµРјРµРЅРЅР°СЏ СЃСЂРµРґС‹ MCP_PROXY_AUTH_TOKEN.
    """
    env = (os.environ.get("MCP_PROXY_AUTH_TOKEN") or "").strip()
    if len(env) >= 16:
        return env
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def excluded(path: Path) -> bool:
    rel = str(path.relative_to(ROOT)).lower()
    parts = set(rel.split("\\"))
    if parts & EXCLUDED_DIRS:
        return True
    return any(rel.startswith(p) for p in EXCLUDED_PATHS)


def iter_files() -> list[Path]:
    files: list[Path] = []
    for path in ROOT.rglob("*"):
        try:
            if not path.is_file() or path.suffix.lower() not in TEXT_EXTENSIONS:
                continue
        except OSError:
            continue
        if excluded(path):
            continue
        if path.resolve() == SELF:
            continue
        files.append(path)
    return sorted(files)


def scan_file(path: Path, token: str) -> list[dict]:
    findings: list[dict] = []
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError as exc:
        return [{"path": str(path), "line": 0, "kind": "read_error:" + exc.__class__.__name__}]
    for no, line in enumerate(text.splitlines(), start=1):
        if token and len(token) >= 16 and token in line:
            findings.append({"path": str(path), "line": no, "kind": "exact_token"})
        for kind, needle in PATTERNS:
            if needle in line:
                findings.append({"path": str(path), "line": no, "kind": kind})
    return findings


@flow(name="cred-scan", retries=2, retry_delay_seconds=15)
def cred_scan_flow() -> dict:
    logger = get_run_logger()
    now = datetime.now(timezone.utc).isoformat()
    token = read_token(TOKEN_PATH)
    files = iter_files()
    findings: list[dict] = []
    for path in files:
        findings.extend(scan_file(path, token))

    seen = set()
    unique = []
    for f in findings:
        key = (f["path"], f["line"], f["kind"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(f)

    exact = [f for f in unique if f["kind"] == "exact_token"]
    logger.info("cred-scan files=%d findings=%d exact=%d token_loaded=%s",
                len(files), len(unique), len(exact), bool(token))

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# РЎРєР°РЅРёСЂРѕРІР°РЅРёРµ СѓС‚РµС‡РµРє СЃРµРєСЂРµС‚РѕРІ РЅР° laptop_2",
        "",
        f"- Р’СЂРµРјСЏ РїСЂРѕРІРµСЂРєРё: {now}",
        f"- РџСЂРѕРІРµСЂРµРЅРѕ С„Р°Р№Р»РѕРІ: {len(files)}",
        f"- РќР°Р№РґРµРЅРѕ СЃРѕРІРїР°РґРµРЅРёР№: {len(unique)}",
        f"- РўРѕС‡РЅС‹С… СЃРѕРІРїР°РґРµРЅРёР№ РґРµР№СЃС‚РІСѓСЋС‰РµРіРѕ С‚РѕРєРµРЅР°: {len(exact)}",
        f"- РўРѕРєРµРЅ РґР»СЏ СЃСЂР°РІРЅРµРЅРёСЏ Р·Р°РіСЂСѓР¶РµРЅ: {'РґР°' if token else 'РЅРµС‚'}",
        "",
        "РўРѕС‡РЅРѕРµ СЃРѕРІРїР°РґРµРЅРёРµ РґРµР№СЃС‚РІСѓСЋС‰РµРіРѕ С‚РѕРєРµРЅР° вЂ” РєСЂРёС‚РёС‡РЅРѕ, РѕСЃС‚Р°Р»СЊРЅС‹Рµ РІРёРґС‹ РЅР°С…РѕРґРѕРє С‚СЂРµР±СѓСЋС‚ СЂР°Р·Р±РѕСЂР°.",
        "",
    ]
    if unique:
        lines.append("| Р¤Р°Р№Р» | РЎС‚СЂРѕРєР° | Р’РёРґ | Р’Р°Р¶РЅРѕСЃС‚СЊ |")
        lines.append("|---|---|---|---|")
        for f in unique[:200]:
            sev = "РєСЂРёС‚РёС‡РЅРѕ" if f["kind"] == "exact_token" else "Рє СЂР°Р·Р±РѕСЂСѓ"
            lines.append(f"| {f['path']} | {f['line']} | {f['kind']} | {sev} |")
    else:
        lines.append("РЎРѕРІРїР°РґРµРЅРёР№ РЅРµС‚.")
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")

    if exact:
        raise RuntimeError(
            f"РґРµР№СЃС‚РІСѓСЋС‰РёР№ С‚РѕРєРµРЅ РјРѕСЃС‚Р° РЅР°Р№РґРµРЅ РІ РѕС‚РєСЂС‹С‚РѕРј РІРёРґРµ РІ {len(exact)} РјРµСЃС‚Р°С…, СЃРј. {REPORT}"
        )
    return {"files": len(files), "findings": len(unique), "exact": len(exact)}


if __name__ == "__main__":
    cred_scan_flow()
