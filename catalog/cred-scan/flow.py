"""Сканирование утечек секретов на laptop_2 (слой перенесён с эталона).

Модуль ищет в текстовых файлах экземпляра точное значение действующего
Bearer-токена моста, приватные ключи и характерные префиксы ключей. Значения
никогда не попадают ни в отчёт, ни в журнал: только путь, номер строки и вид
находки.

Запуск: C:\\Perpl_onprem\\bin\\prefect-run.cmd flow cred-scan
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
    """Токен берём из среды службы, файл — только запасной путь.

    Файл с токеном закрыт правами от служебной учётки, поэтому основной
    источник — переменная среды MCP_PROXY_AUTH_TOKEN.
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
        "# Сканирование утечек секретов на laptop_2",
        "",
        f"- Время проверки: {now}",
        f"- Проверено файлов: {len(files)}",
        f"- Найдено совпадений: {len(unique)}",
        f"- Точных совпадений действующего токена: {len(exact)}",
        f"- Токен для сравнения загружен: {'да' if token else 'нет'}",
        "",
        "Точное совпадение действующего токена — критично, остальные виды находок требуют разбора.",
        "",
    ]
    if unique:
        lines.append("| Файл | Строка | Вид | Важность |")
        lines.append("|---|---|---|---|")
        for f in unique[:200]:
            sev = "критично" if f["kind"] == "exact_token" else "к разбору"
            lines.append(f"| {f['path']} | {f['line']} | {f['kind']} | {sev} |")
    else:
        lines.append("Совпадений нет.")
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")

    if exact:
        raise RuntimeError(
            f"действующий токен моста найден в открытом виде в {len(exact)} местах, см. {REPORT}"
        )
    return {"files": len(files), "findings": len(unique), "exact": len(exact)}


if __name__ == "__main__":
    cred_scan_flow()
