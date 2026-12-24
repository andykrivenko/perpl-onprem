import datetime, hashlib, json, os, sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

BASE = r"C:\Perpl_onprem"
DOC = os.path.join(BASE, "state", "params", "baseline.json")
SCHEMA = os.path.join(BASE, "state", "params", "schema.json")
VDIR = os.path.join(BASE, "state", "params", "versions")
REQ = os.path.join(BASE, "state", "params", "edit-request.json")

WHITE = {
    "retention.db_backup_copies": "срок хранения копий базы, штук",
    "retention.watchdog_events_hours": "срок хранения событий сторожа, часов",
    "watchdog.boot_grace_minutes": "отсрочка сторожа после загрузки, минут",
    "watchdog.cooldown_minutes": "пауза между вмешательствами сторожа, минут",
    "flow_retries.retry_delay_seconds": "пауза между повторами модуля, секунд",
    "sessions.ttl_minutes_max": "предельный срок жизни сессии, минут",
    "limitguard.requests_per_minute": "предел обращений в минуту, штук",
    "limitguard.burst": "запас обращений на всплеск, штук",
    "limitguard.call_bytes": "предел объёма одного обращения, байт",
    "limitguard.concurrent": "предел одновременных обращений, штук",
    "limitguard.mode": "режим ограничителя: count или enforce",
    "limitguard.listen_port": "порт, который слушает ограничитель",
    "limitguard.upstream_port": "порт моста за ограничителем",
    "limitguard.journal_path": "файл журнала ограничителя",
    "retention.limitguard_journal_days": "срок хранения журнала ограничителя, дней",
}


def out(s):
    print(s)
    sys.stdout.flush()


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def get(d, path):
    cur = d
    for part in path.split("."):
        cur = cur[part]
    return cur


def put(d, path, val):
    parts = path.split(".")
    cur = d
    for p in parts[:-1]:
        cur = cur[p]
    cur[parts[-1]] = val


def digest(doc):
    b = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(b).hexdigest()[:16]


def who():
    return os.environ.get("USERNAME", "?") + "@" + os.environ.get("COMPUTERNAME", "?")


def stamp():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def subschema(path):
    node = load(SCHEMA)
    for part in path.split("."):
        node = node["properties"][part]
    return node


def check_value(path, value):
    import jsonschema
    try:
        jsonschema.validate(value, subschema(path))
        return []
    except jsonschema.ValidationError as e:
        return [str(e.message)[:160]]


def check_doc(doc):
    import jsonschema
    try:
        jsonschema.validate(doc, load(SCHEMA))
        return []
    except jsonschema.ValidationError as e:
        return ["документ не прошёл схему: " + str(e.message)[:120]]


def save_version(rec):
    os.makedirs(VDIR, exist_ok=True)
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    name = ts + "_" + rec["param"].replace(".", "-") + ".json"
    with open(os.path.join(VDIR, name), "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=1)
    return name


def all_versions():
    if not os.path.isdir(VDIR):
        return []
    return sorted(os.path.join(VDIR, n) for n in os.listdir(VDIR) if n.endswith(".json"))


def write_doc(doc):
    tmp = DOC + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(tmp, DOC)


def main():
    if not os.path.exists(REQ):
        out("ОТКАЗ: нет файла запроса " + REQ)
        out("КОД ВОЗВРАТА: 3")
        return 3
    req = load(REQ)
    action = str(req.get("action", "show"))
    doc = load(DOC)
    before = digest(doc)

    if action == "show":
        out("БЕЛЫЙ СПИСОК И ТЕКУЩИЕ ЗНАЧЕНИЯ:")
        for p in WHITE:
            out("  " + p + " = " + str(get(doc, p)) + "   (" + WHITE[p] + ")")
        out("ЗАПИСЕЙ ВЕРСИЙ: " + str(len(all_versions())) + ", отпечаток документа " + before)
        out("КОД ВОЗВРАТА: 0")
        return 0

    if action == "set":
        param = str(req.get("param", ""))
        if param not in WHITE:
            out("ОТКАЗ: параметр вне белого списка: " + param)
            out("ФАЙЛ НЕ ИЗМЕНЁН: " + DOC)
            out("КОД ВОЗВРАТА: 2")
            return 2
        value = req.get("value")
        errs = check_value(param, value)
        if errs:
            for e in errs:
                out("ОТКАЗ: значение не подходит: " + e)
            out("ФАЙЛ НЕ ИЗМЕНЁН: " + DOC)
            out("КОД ВОЗВРАТА: 2")
            return 2
        newdoc = json.loads(json.dumps(doc))
        put(newdoc, param, value)
        errs = check_doc(newdoc)
        if errs:
            for e in errs:
                out("ОТКАЗ: " + e)
            out("ФАЙЛ НЕ ИЗМЕНЁН: " + DOC)
            out("КОД ВОЗВРАТА: 2")
            return 2
        old = get(doc, param)
        write_doc(newdoc)
        rec = {"op": "set", "param": param, "old": old, "new": value, "who": who(),
               "when": stamp(), "doc_sha_before": before, "doc_sha_after": digest(newdoc)}
        name = save_version(rec)
        out("ЗАПИСАНО: " + param + ": было " + str(old) + ", стало " + str(value))
        out("ВЕРСИЯ: " + name + " (кто " + rec["who"] + ", когда " + rec["when"] + ")")
        out("ОТПЕЧАТОК: было " + before + ", стало " + rec["doc_sha_after"])
        out("КОД ВОЗВРАТА: 0")
        return 0

    if action == "rollback":
        vers = all_versions()
        if not vers:
            out("ОТКАЗ: версий для отката нет")
            out("КОД ВОЗВРАТА: 2")
            return 2
        rec = load(vers[-1])
        param = rec["param"]
        if param not in WHITE:
            out("ОТКАЗ: в последней версии параметр вне белого списка: " + param)
            out("КОД ВОЗВРАТА: 2")
            return 2
        cur = get(doc, param)
        newdoc = json.loads(json.dumps(doc))
        put(newdoc, param, rec["old"])
        errs = check_doc(newdoc)
        if errs:
            for e in errs:
                out("ОТКАЗ: " + e)
            out("ФАЙЛ НЕ ИЗМЕНЁН: " + DOC)
            out("КОД ВОЗВРАТА: 2")
            return 2
        write_doc(newdoc)
        rec2 = {"op": "rollback", "param": param, "old": cur, "new": rec["old"], "who": who(),
                "when": stamp(), "doc_sha_before": before, "doc_sha_after": digest(newdoc),
                "from_version": os.path.basename(vers[-1])}
        name = save_version(rec2)
        out("ОТКАТ: " + param + ": было " + str(cur) + ", стало " + str(rec["old"]) + " (из " + os.path.basename(vers[-1]) + ")")
        out("ВЕРСИЯ: " + name)
        out("КОД ВОЗВРАТА: 0")
        return 0

    out("ОТКАЗ: неизвестное действие " + action)
    out("КОД ВОЗВРАТА: 3")
    return 3


if __name__ == "__main__":
    sys.exit(main())
