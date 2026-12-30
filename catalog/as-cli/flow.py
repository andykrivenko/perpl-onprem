"""Универсальный запуск CLI AgentSecrets на этом узле (диагностика и операции).

Зачем: авторизация хранилища привязана к точному пути бинарника, а PowerShell не
запускает файл с расширением .exe_3.4.0. Поэтому CLI вызывается только из Python
по полному пути.

Управление: файл C:\\Perpl_onprem\\state\\ascli\\cmd.json
  {"args": ["secrets", "list"], "stdin": null}
Результат: C:\\Perpl_onprem\\state\\ascli\\out.json
  {"rc": 0, "out": "...", "err": "..."}
Значения секретов в файлы не пишутся: для операций записи используйте веб-форму
модуля agentsecrets-webinput.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

BASE = Path(r"C:\Perpl_onprem")
STATE = BASE / "state" / "ascli"
CMD = STATE / "cmd.json"
OUT = STATE / "out.json"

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

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]")


def _strip_ansi(text: str) -> str:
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


def main() -> int:
    STATE.mkdir(parents=True, exist_ok=True)
    result = {"rc": None, "out": "", "err": "", "args": [], "used_stdin": False}
    try:
        spec = json.loads(CMD.read_text(encoding="utf-8"))
    except Exception as exc:
        result["err"] = "cmd.json unreadable: %s" % type(exc).__name__
        OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return 2
    args = [str(a) for a in (spec.get("args") or [])]
    stdin_text = spec.get("stdin")
    result["args"] = args
    result["used_stdin"] = stdin_text is not None
    if not args:
        result["err"] = "empty args"
        OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return 2
    try:
        proc = subprocess.run(
            [str(AS_BIN), *args],
            input=stdin_text,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=240,
            env=_env(),
            cwd=str(STATE),
        )
        result["rc"] = proc.returncode
        result["out"] = _strip_ansi(proc.stdout or "")[:4000]
        result["err"] = _strip_ansi(proc.stderr or "")[:4000]
    except FileNotFoundError:
        result["rc"] = -1
        result["err"] = "cli_not_found"
    except PermissionError:
        result["rc"] = -1
        result["err"] = "cli_permission_denied"
    except subprocess.TimeoutExpired:
        result["rc"] = -2
        result["err"] = "timeout"
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"rc": result["rc"], "err": result["err"][:200]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
