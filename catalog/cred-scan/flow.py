"""Сканирование утечек секретов на laptop_2 (слой перенесён с эталона).

Модуль ищет в текстовых файлах экземпляра точное значение действующего
Bearer-токена моста, приватные ключи и характерные префиксы ключей. Значения
никогда не попадают ни в отчёт, ни в журнал: только путь, номер строки и вид
находки.

Рядом работают два готовых сканера (cred_scan_scanners.py, настройка в
scanners.json): Gitleaks и TruffleHog. TruffleHog проверяет, жив ли найденный
ключ; отдельно проверяется живость ключей из окружения (GITHUB_REPO_TOKEN).

Запуск: C:\\Perpl_onprem\\bin\\prefect-run.cmd flow cred-scan
Приёмка выпуска: python catalog/cred-scan/flow.py --strict (любая находка сканеров — отказ)
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from prefect import flow, get_run_logger

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cred_scan_scanners as scanners  # noqa: E402

ROOT = Path(os.environ.get("PERPL_ROOT") or Path(__file__).resolve().parents[2])
TOKEN_PATH = ROOT / "state" / "secrets" / "mcp-bearer-token.txt"
REPORT = ROOT / "state" / "reports" / "cred-scan.md"

TEXT_EXTENSIONS = {".md", ".ps1", ".txt", ".py", ".json", ".jsonc", ".cmd", ".reg", ".bak", ".yml", ".yaml", ".cfg", ".ini"}
EXCLUDED_DIRS = {"logs", ".venv", "node_modules", "releases", "build", "bootstrap", "backup", "data"}
EXCLUDED_PATHS = {"state/secrets", "state/backup", "state/probe"}
SELF = Path(__file__).resolve()
PATTERNS = [
    ("begin_private_key", "BEGIN PRIVATE KEY"),
    ("authorization_bearer", "Authorization: Bearer"),
    ("pplx_prefix", "pplx-"),
    ("sk_prefix", "sk-"),
]

STATE_TEXT = {
    scanners.ALIVE: "жив",
    scanners.DEAD: "МЁРТВ (сервис ответил 401)",
    scanners.REJECTED: "живым не подтверждён",
    scanners.UNKNOWN: "проверить не удалось",
    scanners.ABSENT: "не загружен в окружение, не проверен",
    scanners.UNRECOGNIZED: "вид ключа не распознан, не проверен",
}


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
    rel = path.relative_to(ROOT).as_posix().lower()
    parts = set(rel.split("/"))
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
def cred_scan_flow(strict: bool = False) -> dict:
    logger = get_run_logger()
    now = datetime.now(timezone.utc).isoformat()
    token = read_token(TOKEN_PATH)
    files = iter_files()
    findings: list[dict] = []
    for path in files:
        findings.extend(scan_file(path, token))

    config = scanners.load_config()
    failures: list[str] = []
    scanned: list[dict] = []
    env_keys: list[dict] = []
    for run, target in ((scanners.run_gitleaks, scanned), (scanners.run_trufflehog, scanned),
                        (scanners.check_env_keys, env_keys)):
        try:
            target.extend(run(ROOT, config))
        except scanners.ScannerError as exc:
            failures.append(str(exc))
    findings.extend(scanned)

    seen = set()
    unique = []
    for f in findings:
        key = (f["path"], f["line"], f["kind"], f.get("state"))
        if key in seen:
            continue
        seen.add(key)
        unique.append(f)

    exact = [f for f in unique if f["kind"] == "exact_token"]
    live = [f for f in unique if f.get("state") == scanners.ALIVE]
    dead = [k["name"] for k in env_keys if k["state"] == scanners.DEAD]
    unproven = [k for k in env_keys if k["state"] not in (scanners.ALIVE, scanners.DEAD)]
    for k in unproven:
        logger.warning("живость ключа %s не доказана: %s", k["name"], k["state"])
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
        "Точное совпадение действующего токена и живой ключ в файле — критично, остальные виды находок требуют разбора.",
        "",
        "## Ключи окружения",
        "",
        *[f"- {k['name']}: {STATE_TEXT[k['state']]}" for k in env_keys],
        *[f"- СБОЙ СКАНЕРА: {msg}" for msg in failures],
        "",
        "## Находки в файлах",
        "",
    ]
    if unique:
        unique.sort(key=lambda f: f["kind"] != "exact_token" and f.get("state") != scanners.ALIVE)
        lines.append("| Файл | Строка | Вид | Живость | Важность |")
        lines.append("|---|---|---|---|---|")
        for f in unique[:200]:
            sev = "критично" if f["kind"] == "exact_token" or f in live else "к разбору"
            state = STATE_TEXT[f["state"]] if "state" in f else "-"
            lines.append(f"| {f['path']} | {f['line']} | {f['kind']} | {state} | {sev} |")
        if len(unique) > 200:
            lines.append("")
            lines.append(f"Показано 200 из {len(unique)} находок; остальные в таблицу не помещены, см. полный список в журнале запуска.")
    else:
        lines.append("Совпадений нет.")
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")

    problems = list(failures)
    if exact:
        problems.append(f"действующий токен моста найден в открытом виде в {len(exact)} местах")
    if live:
        problems.append(f"живые ключи найдены в файлах: {len(live)}")
    if dead:
        problems.append("мёртвые ключи в окружении: " + ", ".join(dead))
    if strict and scanned:
        problems.append(f"строгий режим: находок сканеров {len(scanned)}")
    if strict and unproven:
        problems.append("строгий режим: живость не доказана: " + ", ".join(k["name"] for k in unproven))
    if problems:
        raise RuntimeError("; ".join(problems) + f"; см. {REPORT}")
    return {"files": len(files), "findings": len(unique), "exact": len(exact),
            "live": len(live), "env_keys": {k["name"]: k["state"] for k in env_keys}}


if __name__ == "__main__":
    cred_scan_flow(strict="--strict" in sys.argv[1:])
