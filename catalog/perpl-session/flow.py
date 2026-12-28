import base64
import glob
import json
import os
import re
import subprocess
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

from prefect import flow, get_run_logger

NODE = r"C:\Perpl_onprem\releases\node\node-v22.24.0-win-x64\node.exe"
ASI = r"C:\Perpl_onprem\releases\agentsecrets-cli\node_modules\@the-17\agentsecrets\bin\agentsecrets.js"
CLIDIR = r"C:\Perpl_onprem\releases\agentsecrets-cli"
BASE = "http://127.0.0.1:4096"
REG = r"C:\Perpl_onprem\state\sessions"


def engine(method, path, body=None):
    args = [NODE, ASI, "env", "--", sys.executable, os.path.abspath(__file__), "--engine", method, path]
    if body is not None:
        args.append(json.dumps(body))
    p = subprocess.run(args, cwd=CLIDIR, capture_output=True, text=True, timeout=180)
    for line in (p.stdout or "").splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    return {"code": 0, "error": (p.stderr or p.stdout or "no output")[:200]}


if __name__ == "__main__" and "--engine" in sys.argv:
    i = sys.argv.index("--engine")
    method, path = sys.argv[i + 1], sys.argv[i + 2]
    raw = sys.argv[i + 3] if len(sys.argv) > i + 3 else None
    pw = os.environ.get("OPENCODE_SERVER_PASSWORD", "")
    if not pw:
        print(json.dumps({"code": 0, "error": "secret not injected"}))
        raise SystemExit(0)
    auth = "Basic " + base64.b64encode(("opencode:" + pw).encode()).decode()
    req = urllib.request.Request(BASE + path, method=method, headers={"Authorization": auth})
    if raw:
        req.add_header("Content-Type", "application/json")
        req.data = raw.encode()
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            print(json.dumps({"code": resp.status, "body": resp.read().decode()}))
    except Exception as e:
        print(json.dumps({"code": getattr(e, "code", 0) or 0, "error": str(e)[:200]}))
    raise SystemExit(0)


PROCESS_RE = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
THREAD_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{7,127}$")
NAME_MAX = 200


def name_fields(name, process):
    """Проверка имени и процесса сессии до обращения к движку.

    Имя сессии — подсказка маршрутизации с машинным префиксом, а не основание
    для прав. Здесь проверяется только форма: длина и допустимые символы.
    """
    n = (name or "").strip()
    if len(n) > NAME_MAX:
        raise ValueError("имя сессии длиннее 200 символов")
    p = (process or "").strip()
    if p and not PROCESS_RE.match(p):
        raise ValueError("недопустимая форма процесса: " + p)
    return n, p


def thread_field(thread_id):
    """Проверка идентификатора беседы до записи в реестр сессий.

    Идентификатор беседы приходит из запроса и хранится в записи сессии, чтобы
    возврат результата мог сверить его с реестром. Здесь проверяется только
    форма: пустое значение допустимо, кривое — нет.
    """
    t = (thread_id or "").strip()
    if t and not THREAD_RE.match(t):
        raise ValueError("недопустимая форма идентификатора беседы: " + t)
    return t


@flow(name="perpl-session-create", retries=2, retry_delay_seconds=15)
def create_session_flow(owner: str = "", ttl_minutes: int = 0, tool_limit: int = 0, task_id: str = "", directory: str = "", name: str = "", process: str = "", thread_id: str = ""):
    log = get_run_logger()
    owner = (owner or "").strip()
    if not owner:
        log.error("отказ: сессия без владельца не создаётся")
        raise ValueError("нужен владелец сессии")
    if ttl_minutes < 1 or ttl_minutes > 1440:
        log.error("отказ: срок должен быть от 1 до 1440 минут, получено " + str(ttl_minutes))
        raise ValueError("недопустимый срок")
    if tool_limit < 1 or tool_limit > 1000:
        log.error("отказ: лимит инструментов от 1 до 1000, получено " + str(tool_limit))
        raise ValueError("недопустимый лимит")
    try:
        name, process = name_fields(name, process)
        thread_id = thread_field(thread_id)
    except ValueError as e:
        log.error("отказ: " + str(e))
        raise
    body = {}
    if directory:
        body["location"] = {"directory": directory}
    r = engine("POST", "/api/session", body)
    log.info("ответ движка на создание сессии: " + json.dumps(r, ensure_ascii=False))
    if r.get("code") != 200:
        raise RuntimeError("движок отказал: код " + str(r.get("code")))
    sid = json.loads(r["body"])["data"]["id"]
    now = datetime.now(timezone.utc)
    rec = {
        "session_id": sid,
        "owner": owner,
        "task_id": task_id or "",
        "created": now.isoformat(),
        "expires": (now + timedelta(minutes=ttl_minutes)).isoformat(),
        "tool_limit": tool_limit,
        "state": "open",
        "name": name,
        "process": process,
        "thread_id": thread_id,
    }
    os.makedirs(REG, exist_ok=True)
    with open(os.path.join(REG, sid + ".json"), "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False)
    log.info("сессия " + sid + " создана, владелец " + owner + ", срок до " + rec["expires"] + ", лимит " + str(tool_limit))
    return rec


@flow(name="perpl-session-close", retries=2, retry_delay_seconds=15)
def close_expired_flow(force: bool = False):
    log = get_run_logger()
    now = datetime.now(timezone.utc)
    closed = []
    for p in sorted(glob.glob(os.path.join(REG, "*.json"))):
        with open(p, encoding="utf-8") as f:
            rec = json.load(f)
        if rec.get("state") != "open":
            continue
        if not force and datetime.fromisoformat(rec["expires"]) > now:
            continue
        r = engine("DELETE", "/api/session/" + rec["session_id"])
        log.info("закрытие сессии " + rec["session_id"] + ": " + json.dumps(r, ensure_ascii=False))
        if r.get("code") in (200, 204, 404):
            rec["state"] = "closed"
            rec["closed"] = now.isoformat()
            with open(p, "w", encoding="utf-8") as f:
                json.dump(rec, f, ensure_ascii=False)
            closed.append(rec["session_id"])
    log.info("закрыто сессий: " + str(len(closed)))
    return closed


@flow(name="perpl-session-audit", retries=2, retry_delay_seconds=15)
def audit_sessions_flow():
    log = get_run_logger()
    known = set()
    for p in glob.glob(os.path.join(REG, "*.json")):
        with open(p, encoding="utf-8") as f:
            known.add(json.load(f).get("session_id"))
    r = engine("GET", "/api/session")
    if r.get("code") != 200:
        raise RuntimeError("движок не отдал список сессий: код " + str(r.get("code")))
    items = json.loads(r["body"]).get("data") or []
    ids = [x.get("id") for x in items]
    unknown = [x for x in ids if x not in known]
    log.info("всего сессий в движке: " + str(len(ids)) + ", без записи диспетчера: " + str(len(unknown)))
    closed = []
    for x in unknown:
        log.warning("обход диспетчера: сессия " + str(x) + " создана не потоком")
        d = engine("DELETE", "/api/session/" + str(x))
        if d.get("code") in (200, 204, 404):
            closed.append(x)
            log.warning("обход отклонён: сессия " + str(x) + " закрыта, записи диспетчера нет")
        else:
            log.error("не удалось закрыть сессию " + str(x) + ": код " + str(d.get("code")))
    return {"total": len(ids), "unknown": unknown, "closed": closed}
