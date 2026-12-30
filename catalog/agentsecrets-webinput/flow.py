"""AgentSecrets: локальная веб-форма ввода ключей владельцем (только loopback).

Фазы (управление файлом catalog\\agentsecrets-webinput\\run.txt):
  diag         — состояние CLI, хранилища и авторизации (без значений);
  launch       — поднять форму на 127.0.0.1:8700 и проверить /health;
  status       — pid, /health, /status;
  stop         — остановить форму;
  testkey-set  — проверка записи служебного ключа (значение не печатается);
  testkey-delete — удаление служебного ключа;
  serve        — внутренний режим: сам сервер формы (запускается фазой launch).

Правила: значения не пишутся в файлы, не попадают в логи и в ответы; после
сохранения возвращается только статус. Службы стека не меняются.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib import error as urlerr
from urllib import request as urlreq

BASE = Path(r"C:\Perpl_onprem")
MOD = BASE / "catalog" / "agentsecrets-webinput"
CONTROL = MOD / "run.txt"
STATE = BASE / "state" / "webinput"
PID_FILE = STATE / "webapp.pid"
LOG_FILE = STATE / "webapp.log"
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

HOST = "127.0.0.1"
PORT = int(os.environ.get("AS_WEBINPUT_PORT", "8702"))
URL = "http://%s:%d" % (HOST, PORT)

KEY_NAMES = [
    "MCP_BEARER",
    "MCP_PROXY_AUTH_TOKEN",
    "NGROK_AUTHTOKEN",
    "OPENCODE_SERVER_PASSWORD",
    "OPENCODE_PASSWORD",
    "PERPLEXITY_API_KEY",
    "DEEPSEEK_API_KEY",
    "GMAIL_OAUTH_CLIENT_ID",
    "GMAIL_OAUTH_CLIENT_SECRET",
    "GMAIL_OAUTH_REFRESH_TOKEN",
    "YANDEX_API_KEY",
    "TELEGRAM_BOT_TOKEN",
    "PERPL_SVC_PASSWORD",
    "PERPL_ENG_PASSWORD",
    "PPLX_SVC_PASSWORD",
    "GITHUB_REPO_TOKEN",
    "GITHUB_TOKEN_DEV",
    "PERPL_WINRM_USER_FOK",
    "PERPL_WINRM_PASSWORD_FOK",
    "DYADVANYA_VPN_KEY",
]
# Необязательные имена: интеграционные и персональные ключи, которые службы
# стека не читают ни при старте, ни в работе. Их отсутствие — наблюдение, а не
# отказ, поэтому проверка здоровья показывает такие пропуски отдельной
# информационной строкой. Обязательные — все прочие имена из KEY_NAMES.
OPTIONAL_NAMES = [
    "PERPLEXITY_API_KEY",
    "GMAIL_OAUTH_CLIENT_ID",
    "GMAIL_OAUTH_CLIENT_SECRET",
    "GMAIL_OAUTH_REFRESH_TOKEN",
    "YANDEX_API_KEY",
    "TELEGRAM_BOT_TOKEN",
    "GITHUB_TOKEN_DEV",
    "PERPL_WINRM_USER_FOK",
    "PERPL_WINRM_PASSWORD_FOK",
    "DYADVANYA_VPN_KEY",
]
TEST_KEY = "PERPL_PANEL_SELFTEST"

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]")

MASK = "<скрыто>"
MIN_SECRET_LEN = 8
SECRET_PREFIX_RE = re.compile(r"\b(sk-|pplx-)[A-Za-z0-9_\-]{8,}")


def secret_values() -> list:
    """Значения ключей из окружения, длиной от восьми символов.

    Короткие значения не маскируются: замена однобуквенных строк испортила бы
    журнал, а секретом такой длины они быть не могут.
    """
    values = []
    for name in KEY_NAMES:
        value = (os.environ.get(name) or "").strip()
        if len(value) >= MIN_SECRET_LEN:
            values.append(value)
    return sorted(values, key=len, reverse=True)


def mask_secrets(text: str) -> str:
    """Заменить значения ключей и явные префиксы ключей меткой."""
    for value in secret_values():
        text = text.replace(value, MASK)
    return SECRET_PREFIX_RE.sub(lambda m: m.group(1) + MASK, text)


class MaskedStream:
    """Поток, который маскирует секреты при записи.

    Журнал веб-форма получает через stdout и stderr дочернего процесса, куда
    попадает всё, что печатает сервер и его библиотеки. Перехватить значение
    можно только на записи, поэтому маскируется сам поток.
    """

    def __init__(self, stream):
        self._stream = stream

    def write(self, data):
        if isinstance(data, str):
            data = mask_secrets(data)
        return self._stream.write(data)

    def __getattr__(self, name):
        return getattr(self._stream, name)


def log_line(method: str, path: str) -> str:
    """Строка журнала запроса без строки параметров.

    Параметры запроса в журнал не попадают: 29.12 в журнал веб-ввода так
    попал живой ключ модели — он был в адресе запроса, а журнал писал адрес
    целиком. Значения маскируются ещё раз на случай, если окажутся в пути.
    """
    return "[webinput] " + mask_secrets(str(method) + " " + str(path).split("?", 1)[0])


def install_masking() -> None:
    """Надеть маскировку на stdout и stderr один раз."""
    if not isinstance(sys.stdout, MaskedStream):
        sys.stdout = MaskedStream(sys.stdout)
    if not isinstance(sys.stderr, MaskedStream):
        sys.stderr = MaskedStream(sys.stderr)


def _strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text or "")


def _cli_env() -> dict:
    env = dict(os.environ)
    env["USERPROFILE"] = SVC_PROFILE
    env["HOME"] = SVC_PROFILE
    env["APPDATA"] = SVC_PROFILE + r"\AppData\Roaming"
    env["LOCALAPPDATA"] = SVC_PROFILE + r"\AppData\Local"
    env["NO_COLOR"] = "1"
    env["TERM"] = "dumb"
    return env


def run_cli(args, *, input_text=None, timeout=180) -> dict:
    """Запуск CLI AgentSecrets. Значение, если есть, идёт через stdin, не в argv."""
    try:
        proc = subprocess.run(
            [str(AS_BIN), *args],
            input=input_text,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            env=_cli_env(),
            cwd=str(MOD),
        )
        return {"rc": proc.returncode, "out": proc.stdout or "", "err": proc.stderr or ""}
    except FileNotFoundError:
        return {"rc": -1, "out": "", "err": "cli_not_found"}
    except PermissionError:
        return {"rc": -1, "out": "", "err": "cli_permission_denied"}
    except subprocess.TimeoutExpired:
        return {"rc": -2, "out": "", "err": "timeout"}


def _is_keychain_error(text: str) -> bool:
    t = (text or "").lower()
    return ("keychain" in t) or ("authoriz" in t) or ("authoris" in t)


def list_keys() -> list:
    """Только имена ключей; значения не читаются и не выводятся."""
    r = run_cli(["secrets", "list"], timeout=240)
    out = _strip_ansi((r["out"] + r["err"]).strip())
    names = []
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.match(r"^([A-Z][A-Z0-9_]{1,63})\b", line)
        if m:
            names.append(m.group(1))
    for key_name in KEY_NAMES + [TEST_KEY]:
        if key_name in out:
            names.append(key_name)
    return sorted(set(names))


def set_secret(name: str, value: str) -> dict:
    """Запись одного ключа через CLI; наружу — только статус."""
    r = run_cli(["secrets", "set", "%s=%s" % (name, value)], timeout=240)
    out = _strip_ansi((r["out"] + r["err"]).strip())
    if r["rc"] == 0:
        return {"name": name, "status": "saved"}
    if _is_keychain_error(out):
        return {"name": name, "status": "error", "reason": "keychain_reauthorization_required"}
    return {"name": name, "status": "error", "reason": "cli_failed", "rc": r["rc"]}


def delete_secret(name: str) -> dict:
    r = run_cli(["secrets", "delete", name], timeout=240)
    return {"name": name, "status": "deleted" if r["rc"] == 0 else "error", "rc": r["rc"]}


def auth_state() -> dict:
    """Состояние авторизации хранилища, без значений."""
    r = run_cli(["doctor"], timeout=240)
    txt = _strip_ansi((r["out"] + r["err"]).strip())
    bad = [ln.strip() for ln in txt.splitlines() if ln.strip().startswith("x ")]
    return {"healthy": not bad, "problem_count": len(bad), "problems": bad[:6]}


FORM_HTML = """<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AgentSecrets — ввод ключей</title>
<style>
 body{font-family:system-ui,Segoe UI,sans-serif;max-width:720px;margin:2rem auto;padding:0 1rem;color:#1a1a1a}
 h1{font-size:1.25rem} .note{color:#555;font-size:.9rem}
 .row{display:flex;align-items:center;gap:.5rem;margin:.45rem 0}
 .row label{flex:0 0 250px;font-family:monospace;font-size:.82rem}
 .row input{flex:1;padding:.35rem;font-family:monospace}
 .badge{font-size:.7rem;padding:1px 6px;border-radius:8px;background:#e6f4ea;color:#137333}
 .badge.empty{background:#eee;color:#777}
 button{padding:.55rem 1.3rem;font-size:1rem;cursor:pointer}
 #result{margin-top:1rem;white-space:pre-wrap;font-family:monospace;font-size:.82rem;border:1px solid #ddd;padding:.6rem;border-radius:6px;min-height:2rem}
 #authstate{margin:.5rem 0 1rem;font-size:.82rem;color:#a50}
</style></head><body>
<h1>Ввод ключей AgentSecrets</h1>
<p class="note">Значения маскируются и никуда не сохраняются на этой машине, в чат и логи не попадают.
После сохранения показывается только статус. Пустое поле — ключ не меняется.</p>
<div id="authstate">проверка авторизации...</div>
<form id="f">
__ROWS__
<p><button type="submit">Сохранить</button></p>
</form>
<div id="result"></div>
<script>
async function load(){
  try{
    const r = await fetch('/status'); const j = await r.json();
    const filled = new Set(j.present||[]);
    document.querySelectorAll('.badge').forEach(b=>{
      const k=b.getAttribute('data-key');
      if(filled.has(k)){ b.textContent='заполнен'; b.classList.remove('empty'); }
      else { b.textContent='пусто'; b.classList.add('empty'); }
    });
    const a=j.auth||{};
    const el=document.getElementById('authstate');
    if(a.healthy===true){ el.textContent='Авторизация хранилища: OK'; }
    else if(a.healthy===false){ el.textContent='Авторизация: проблема ('+(a.problem_count||0)+'), см. ответ /status'; }
    else { el.textContent='Авторизация: неизвестно'; }
  }catch(e){ document.getElementById('authstate').textContent='ошибка чтения /status'; }
}
document.getElementById('f').addEventListener('submit', async (ev)=>{
  ev.preventDefault();
  const payload={};
  document.querySelectorAll('input[data-key]').forEach(i=>{ if(i.value!=='') payload[i.getAttribute('data-key')]=i.value; });
  const out=document.getElementById('result');
  if(Object.keys(payload).length===0){ out.textContent='Нет заполненных полей.'; return; }
  out.textContent='Сохранение...';
  try{
    const r = await fetch('/save',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const j = await r.json();
    const lines=(j.results||[]).map(x=>x.name+': '+(x.status||'')+(x.reason?(' ('+x.reason+')'):''));
    out.textContent='Сохранено: '+(j.saved_count||0)+'\\n'+lines.join('\\n');
    document.querySelectorAll('input[data-key]').forEach(i=>{ i.value=''; });
    load();
  }catch(e){ out.textContent='Ошибка сети: '+e; }
});
load();
</script></body></html>"""


def _rows_html() -> str:
    rows = []
    for k in KEY_NAMES:
        rows.append(
            '<div class="row"><label for="%s">%s</label>'
            '<span class="badge empty" data-key="%s">пусто</span>'
            '<input type="password" id="%s" name="%s" data-key="%s" autocomplete="off" spellcheck="false"></div>'
            % (k, k, k, k, k, k)
        )
    return "\n".join(rows)


def _form() -> str:
    return FORM_HTML.replace("__ROWS__", _rows_html())


class Handler(BaseHTTPRequestHandler):
    server_version = "AgentSecretsOwnerInput/1.0"

    def log_message(self, fmt, *args):
        try:
            sys.stderr.write(log_line(self.command, self.path) + "\n")
            sys.stderr.flush()
        except Exception:
            pass

    def _send(self, code, body, ctype):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, _form(), "text/html; charset=utf-8")
        elif self.path == "/health":
            self._json(200, {"status": "ok", "service": "agentsecrets-owner-input"})
        elif self.path == "/status":
            self._json(200, {"expected": KEY_NAMES, "present": list_keys(), "auth": auth_state()})
        else:
            self._json(404, {"error": "not_found"})

    def do_POST(self):
        if self.path != "/save":
            self._json(404, {"error": "not_found"})
            return
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length else b""
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            self._json(400, {"error": "bad_json"})
            return
        if not isinstance(payload, dict):
            self._json(400, {"error": "bad_body"})
            return
        results = []
        for name, val in payload.items():
            if name not in KEY_NAMES or val in (None, ""):
                continue
            results.append(set_secret(name, str(val)))
        self._json(200, {
            "saved_count": sum(1 for r in results if r["status"] == "saved"),
            "results": results,
        })


def serve() -> None:
    install_masking()
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    sys.stderr.write("[webinput] listening on %s\n" % URL)
    sys.stderr.flush()
    httpd.serve_forever()


def _http_get(url: str, timeout: int = 15) -> dict:
    try:
        with urlreq.urlopen(url, timeout=timeout) as resp:
            return {"status": resp.status, "body": resp.read().decode("utf-8", "replace")}
    except urlerr.HTTPError as exc:
        return {"status": exc.code, "body": ""}
    except Exception as exc:
        return {"error": type(exc).__name__}


def _read_pid() -> int:
    try:
        return int(PID_FILE.read_text(encoding="utf-8").strip() or "0")
    except Exception:
        return 0


def _pid_alive(pid: int) -> bool:
    if not pid:
        return False
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "PID eq %d" % pid, "/NH"],
            capture_output=True, text=True, errors="replace", timeout=30,
        ).stdout or ""
        return str(pid) in out
    except Exception:
        return False


def _write_result(obj: dict) -> dict:
    STATE.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return obj


def phase_diag() -> dict:
    res = {"phase": "diag", "cli": str(AS_BIN), "cli_exists": AS_BIN.exists(), "port": PORT}
    res["auth"] = auth_state()
    res["secrets_list"] = list_keys()
    res["cli_version"] = _strip_ansi(
        (run_cli(["--version"], timeout=120)["out"] or "").strip()
    )[:80]
    res["pid"] = _read_pid()
    res["pid_alive"] = _pid_alive(res["pid"])
    res["health"] = _http_get(URL + "/health")
    return _write_result(res)


def phase_launch() -> dict:
    res = {"phase": "launch", "port": PORT, "url": URL}
    pid = _read_pid()
    if pid and _pid_alive(pid) and _http_get(URL + "/health").get("status") == 200:
        res.update(status="already_running", pid=pid)
        return _write_result(res)
    STATE.mkdir(parents=True, exist_ok=True)
    logf = open(LOG_FILE, "a", encoding="utf-8", errors="replace")
    DETACHED_PROCESS = 0x00000008
    CREATE_NEW_PROCESS_GROUP = 0x00000200
    proc = subprocess.Popen(
        [sys.executable, str(MOD / "flow.py"), "serve"],
        cwd=str(MOD),
        stdout=logf,
        stderr=subprocess.STDOUT,
        env=_cli_env(),
        creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
        close_fds=True,
    )
    logf.close()
    PID_FILE.write_text(str(proc.pid), encoding="utf-8")
    res["pid"] = proc.pid
    ready = False
    for _ in range(30):
        time.sleep(0.5)
        if _http_get(URL + "/health", timeout=5).get("status") == 200:
            ready = True
            break
        if proc.poll() is not None:
            break
    res["ready"] = ready
    res["status"] = "ok" if ready else "not_ready"
    form = _http_get(URL + "/", timeout=15) if ready else {}
    res["form_has_html"] = "<form" in (form.get("body") or "")
    return _write_result(res)


def phase_status() -> dict:
    res = {"phase": "status", "port": PORT, "url": URL}
    pid = _read_pid()
    res["pid"] = pid
    res["pid_alive"] = _pid_alive(pid)
    res["health"] = _http_get(URL + "/health")
    st = _http_get(URL + "/status", timeout=120)
    if st.get("status") == 200:
        try:
            j = json.loads(st["body"])
            res["present"] = j.get("present")
            res["auth"] = j.get("auth")
        except Exception:
            res["status_parse"] = "failed"
    else:
        res["status_page"] = st
    return _write_result(res)


def phase_stop() -> dict:
    res = {"phase": "stop", "port": PORT}
    pid = _read_pid()
    res["pid"] = pid
    if pid and _pid_alive(pid):
        r = subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           capture_output=True, text=True, errors="replace", timeout=60)
        res["terminated"] = r.returncode == 0
    else:
        res["terminated"] = "not_running"
    try:
        if PID_FILE.exists():
            PID_FILE.unlink()
    except Exception:
        pass
    time.sleep(1)
    res["port_open_after"] = _http_get(URL + "/health", timeout=5).get("status") is not None
    return _write_result(res)


def phase_testkey_set() -> dict:
    """Проверка записи: служебный ключ со случайным значением, значение не печатается."""
    res = {"phase": "testkey-set", "key": TEST_KEY}
    value = "selftest-" + os.urandom(8).hex()
    res["set"] = set_secret(TEST_KEY, value)
    names = list_keys()
    res["present_after_set"] = TEST_KEY in names
    res["present_total"] = len(names)
    return _write_result(res)


def phase_testkey_delete() -> dict:
    res = {"phase": "testkey-delete", "key": TEST_KEY}
    res["delete"] = delete_secret(TEST_KEY)
    names = list_keys()
    res["present_after_delete"] = TEST_KEY in names
    res["present_total"] = len(names)
    return _write_result(res)


PHASES = {
    "diag": phase_diag,
    "launch": phase_launch,
    "status": phase_status,
    "stop": phase_stop,
    "testkey-set": phase_testkey_set,
    "testkey-delete": phase_testkey_delete,
}


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "serve":
        serve()
        return 0
    phase = "diag"
    try:
        if CONTROL.exists():
            phase = (CONTROL.read_text(encoding="utf-8").strip().splitlines() or ["diag"])[0].strip() or "diag"
    except Exception:
        phase = "diag"
    fn = PHASES.get(phase)
    if fn is None:
        _write_result({"phase": phase, "status": "unknown_phase", "known": sorted(PHASES)})
        return 2
    res = fn()
    print(json.dumps(res, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
