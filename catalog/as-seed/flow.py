"""Перенос секретов из файлов узла в хранилище AgentSecrets.

Значения читаются с диска и передаются CLI; наружу выводятся только имена,
длина и статус. Сами значения не печатаются и в отчёт не попадают.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

BASE = Path(r"C:\Perpl_onprem")
SECRETS_DIR = BASE / "state" / "secrets"
OUT = BASE / "state" / "ascli" / "seed-out.json"

SVC_PROFILE = r"C:\Users\pplx_svc"
CLI_NAME = "agentsecrets.exe_3.4.0"


def _cli_path(primary: Path, fallback: Path) -> Path:
    """Путь CLI: на FOK это <Root>\bin, на laptop_2 — профиль службы pplx_svc.

    Авторизация хранилища привязана к точному пути бинарника, поэтому при
    отсутствии обоих кандидатов возвращается основной путь FOK: тогда ошибка
    назовёт настоящий путь установки, а не профиль донорского узла.
    """
    for candidate in (primary, fallback):
        if candidate.exists():
            return candidate
    return primary


AS_BIN = _cli_path(BASE / "bin" / CLI_NAME, Path(SVC_PROFILE) / ".agentsecrets" / "bin" / CLI_NAME)

MAP = [
    ("pplx_svc.pw", "PPLX_SVC_PASSWORD"),
    ("mcp-bearer-token.txt", "MCP_BEARER"),
    ("opencode-server-password.txt", "OPENCODE_SERVER_PASSWORD"),
]

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]")


def _strip(text: str) -> str:
    return ANSI_RE.sub("", text or "")


def _env() -> dict:
    env = dict(os.environ)
    env["USERPROFILE"] = SVC_PROFILE
    env["HOME"] = SVC_PROFILE
    env["APPDATA"] = SVC_PROFILE + r"\AppData\Roaming"
    env["LOCALAPPDATA"] = SVC_PROFILE + r"\AppData\Local"
    env["NO_COLOR"] = "1"
    env["TERM"] = "dumb"
    return env


def run_cli(args, timeout: int = 240) -> dict:
    try:
        proc = subprocess.run(
            [str(AS_BIN), *args],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            env=_env(),
            stdin=subprocess.DEVNULL,
            cwd=str(BASE),
        )
        return {"rc": proc.returncode, "out": proc.stdout or "", "err": proc.stderr or ""}
    except FileNotFoundError:
        return {"rc": -1, "out": "", "err": "cli_not_found"}
    except subprocess.TimeoutExpired:
        return {"rc": -2, "out": "", "err": "timeout"}


def main() -> int:
    results = []
    for filename, key in MAP:
        path = SECRETS_DIR / filename
        item = {"key": key, "file": filename, "exists": path.exists()}
        if not path.exists():
            item["status"] = "file_missing"
            results.append(item)
            continue
        value = path.read_text(encoding="utf-8", errors="replace").strip()
        item["len"] = len(value)
        if not value:
            item["status"] = "empty"
            results.append(item)
            continue
        res = run_cli(["secrets", "set", "%s=%s" % (key, value)])
        item["rc"] = res["rc"]
        item["status"] = "saved" if res["rc"] == 0 else "error"
        if res["rc"] != 0:
            tail = _strip(res["out"] + res["err"])[-300:]
            item["err"] = tail.replace(value, "***")
        results.append(item)

    listing = run_cli(["secrets", "list"])
    text = _strip(listing["out"] + listing["err"])
    present = sorted(set(re.findall(r"^([A-Z][A-Z0-9_]{2,63})\b", text, re.MULTILINE)))

    out = {
        "phase": "seed",
        "items": results,
        "list_rc": listing["rc"],
        "present": present,
        "saved": sum(1 for i in results if i.get("status") == "saved"),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"saved": out["saved"], "total": len(results)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
