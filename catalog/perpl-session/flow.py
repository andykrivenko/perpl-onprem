import base64
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

try:
    import fcntl
    msvcrt = None
except ImportError:  # Windows: межпроцессная блокировка через msvcrt
    fcntl = None
    import msvcrt

from prefect import flow, get_run_logger

NODE = r"C:\Perpl_onprem\releases\node\node-v22.24.0-win-x64\node.exe"
ASI = r"C:\Perpl_onprem\releases\agentsecrets-cli\node_modules\@the-17\agentsecrets\bin\agentsecrets.js"
CLIDIR = r"C:\Perpl_onprem\releases\agentsecrets-cli"
BASE = "http://127.0.0.1:4096"
REG = r"C:\Perpl_onprem\state\sessions"
EFFECTS = r"C:\Perpl_onprem\state\effects"
JOURNAL = "effects.jsonl"
MARK_RE = re.compile(r"[^A-Za-z0-9_.:-]+")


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


def delivery_key(task_id):
    """Ключ доставки поручения: единица различения повторов.

    Пустая строка означает «ключ не задан»: это отдельное состояние, а не
    догадка, и повтор в нём идемпотентности не обещает.
    """
    t = (task_id or "").strip()
    return "task:" + t if t else ""


def effect_id_for(key):
    """Идентификатор эффекта, выведенный из ключа доставки.

    Движок принимает id при создании сессии и возвращает существующую сессию
    с тем же id без изменений, поэтому повтор с тем же ключом не создаёт
    вторую сессию: идемпотентность обеспечивает целевая система.
    """
    return "ses_" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]


def title_for(task_id):
    """Метка поручения для человека: печатная форма task_id в поле title."""
    t = MARK_RE.sub("_", (task_id or "").strip())[:120]
    return "perpl-session " + t if t else ""


def attempt_number():
    """Номер попытки из контекста запуска; вне запуска — первая."""
    try:
        from prefect.runtime import flow_run
        return int(flow_run.run_count or 1)
    except Exception:
        return 1


class journal_lock:
    """Межпроцессная блокировка журнала эффектов.

    Потоков создания сессии может быть несколько одновременно, поэтому
    строка журнала пишется под блокировкой файла. Доказать единственного
    писателя для диспетчера нельзя: писателей столько, сколько запусков.
    """

    def __init__(self, path):
        self.path = path
        self.fh = None

    def __enter__(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.fh = open(self.path, "a+b")
        if fcntl is not None:
            fcntl.flock(self.fh.fileno(), fcntl.LOCK_EX)
        else:
            self.fh.seek(0)
            msvcrt.locking(self.fh.fileno(), msvcrt.LK_LOCK, 1)
        return self.fh

    def __exit__(self, *exc):
        try:
            if fcntl is not None:
                fcntl.flock(self.fh.fileno(), fcntl.LOCK_UN)
            else:
                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
        finally:
            self.fh.close()
            self.fh = None
        return False


def journal_path():
    return os.path.join(EFFECTS, JOURNAL)


def append_event(record):
    """Дописать событие реестра эффектов: только добавление, без правок."""
    line = json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
    with journal_lock(journal_path()) as fh:
        fh.write(line.encode("utf-8"))
        fh.flush()
        os.fsync(fh.fileno())
    return record


def read_events():
    """Прочитать журнал эффектов; битая строка помечается, а не скрывается."""
    path = journal_path()
    out = []
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                out.append({"event": "broken", "raw": line[:200]})
    return out


def journal_state(key):
    """Последнее событие по ключу доставки: reserved, done или failed."""
    last = {}
    for e in read_events():
        if e.get("delivery_id") == key and e.get("event") in ("reserved", "done", "failed"):
            last = e
    return last


def session_record(sid, owner, task_id, ttl_minutes, tool_limit, name, process, thread_id):
    """Запись диспетчера по форме, которая уже лежит в state\\sessions."""
    now = datetime.now(timezone.utc)
    return {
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


def write_session_record(rec):
    """Запись диспетчера пишется до подтверждения эффекта и не перезаписывается."""
    os.makedirs(REG, exist_ok=True)
    path = os.path.join(REG, rec["session_id"] + ".json")
    if os.path.exists(path):
        return path
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False)
    return path


def session_exists(sid):
    """Спросить целевой системе, существует ли эффект.

    Список сессий — готовый запрос движка, им уже пользуется обход
    диспетчера. Отказ движка не выдаётся за отсутствие эффекта.
    """
    r = engine("GET", "/api/session")
    if r.get("code") != 200:
        raise RuntimeError("движок не отдал список сессий: код " + str(r.get("code")))
    items = json.loads(r["body"]).get("data") or []
    return sid in [x.get("id") for x in items]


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
    key = delivery_key(task_id)
    attempt = attempt_number()
    planned = effect_id_for(key) if key else ""
    body = {}
    if directory:
        body["location"] = {"directory": directory}
    if planned:
        body["id"] = planned
        mark = title_for(task_id)
        if mark:
            body["title"] = mark
    else:
        log.warning("ключ поручения не задан: повтор создания сессии может дать вторую сессию")
    rec = session_record(planned, owner, task_id, ttl_minutes, tool_limit, name, process, thread_id)
    if key:
        state = journal_state(key)
        if state.get("event") == "done" and state.get("record"):
            log.info("повтор по ключу " + key + ": эффект уже подтверждён, сессия " + str(state.get("effect_id")))
            return state["record"]
        if state.get("event") == "reserved":
            if session_exists(planned):
                rec = state.get("record") or rec
                write_session_record(rec)
                append_event({"ts": datetime.now(timezone.utc).isoformat(), "delivery_id": key,
                              "attempt": attempt, "event": "done", "effect": "session",
                              "effect_id": planned, "found": True, "record": rec})
                log.info("повтор по ключу " + key + ": эффект найден в движке, сессия " + planned)
                return rec
            log.info("повтор по ключу " + key + ": эффекта в движке нет, создание с тем же id")
    append_event({"ts": datetime.now(timezone.utc).isoformat(), "delivery_id": key, "attempt": attempt,
                  "event": "reserved", "effect": "session", "effect_id": planned, "record": rec})
    r = engine("POST", "/api/session", body)
    log.info("ответ движка на создание сессии: " + json.dumps(r, ensure_ascii=False))
    if r.get("code") != 200:
        if r.get("code"):
            append_event({"ts": datetime.now(timezone.utc).isoformat(), "delivery_id": key,
                          "attempt": attempt, "event": "failed", "effect": "session",
                          "effect_id": planned, "error": "код " + str(r.get("code"))})
        raise RuntimeError("движок отказал: код " + str(r.get("code")))
    sid = json.loads(r["body"])["data"]["id"]
    if planned and sid != planned:
        log.warning("движок вернул другой идентификатор: " + sid + " вместо " + planned)
    rec["session_id"] = sid
    write_session_record(rec)
    append_event({"ts": datetime.now(timezone.utc).isoformat(), "delivery_id": key, "attempt": attempt,
                  "event": "done", "effect": "session", "effect_id": sid, "found": False, "record": rec})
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
    # Порядок важен и обратен прежнему: сначала список движка, потом реестр и
    # журнал эффектов. Отметка reserved пишется до создания сессии, поэтому
    # сессия, созданная до чтения списка, видна в реестре или журнале уже
    # после него; сессия, созданная позже, в список не попала и не трогается.
    r = engine("GET", "/api/session")
    if r.get("code") != 200:
        raise RuntimeError("движок не отдал список сессий: код " + str(r.get("code")))
    items = json.loads(r["body"]).get("data") or []
    ids = [x.get("id") for x in items]
    known = set()
    for p in glob.glob(os.path.join(REG, "*.json")):
        with open(p, encoding="utf-8") as f:
            known.add(json.load(f).get("session_id"))
    started = {e.get("effect_id") for e in read_events() if e.get("effect") == "session"}
    unknown = [x for x in ids if x not in known and x not in started]
    waiting = [x for x in ids if x not in known and x in started]
    log.info("всего сессий в движке: " + str(len(ids)) + ", без записи диспетчера: " + str(len(unknown)) + ", в работе по журналу эффектов: " + str(len(waiting)))
    for x in waiting:
        log.info("сессия " + str(x) + " известна по журналу эффектов, удаление отложено")
    closed = []
    for x in unknown:
        log.warning("обход диспетчера: сессия " + str(x) + " создана не потоком")
        d = engine("DELETE", "/api/session/" + str(x))
        if d.get("code") in (200, 204, 404):
            closed.append(x)
            log.warning("обход отклонён: сессия " + str(x) + " закрыта, записи диспетчера нет")
        else:
            log.error("не удалось закрыть сессию " + str(x) + ": код " + str(d.get("code")))
    return {"total": len(ids), "unknown": unknown, "waiting": waiting, "closed": closed}
