import hashlib
import json
import os
import shutil
import time

import jsonschema

BASE = r"C:\Perpl_onprem\state\params"
BK = r"C:\Perpl_onprem\state\backup"
SP = os.path.join(BASE, "schema.json")
BP = os.path.join(BASE, "baseline.json")
ts = time.strftime("%Y%m%d-%H%M%S")


def read_text(p):
    with open(p, "rb") as f:
        return f.read().decode("utf-8")


def rep(text, old, new, tag):
    n = text.count(old)
    if n != 1:
        raise RuntimeError("ANCHOR_FAIL " + tag + " count=" + str(n))
    return text.replace(old, new, 1)


def digest(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest().upper()[:16]


S_LINES = [
    '"limitguard": {',
    '      "type": "object",',
    '      "description": "\u041e\u0433\u0440\u0430\u043d\u0438\u0447\u0438\u0442\u0435\u043b\u044c \u043f\u0435\u0440\u0435\u0434 \u043c\u043e\u0441\u0442\u043e\u043c: \u043f\u0440\u0435\u0434\u0435\u043b\u044b \u0447\u0430\u0441\u0442\u043e\u0442\u044b \u0438 \u043e\u0431\u044a\u0451\u043c\u0430, \u0440\u0435\u0436\u0438\u043c, \u043f\u043e\u0440\u0442\u044b \u0438 \u0436\u0443\u0440\u043d\u0430\u043b.",',
    '      "properties": {',
    '        "requests_per_minute": {"type": "integer", "minimum": 1, "maximum": 600, "description": "\u0421\u043a\u043e\u043b\u044c\u043a\u043e \u043e\u0431\u0440\u0430\u0449\u0435\u043d\u0438\u0439 \u0432 \u043c\u0438\u043d\u0443\u0442\u0443 \u0440\u0430\u0437\u0440\u0435\u0448\u0435\u043d\u043e \u043e\u0434\u043d\u043e\u0439 \u0441\u0435\u0441\u0441\u0438\u0438."},',
    '        "burst": {"type": "integer", "minimum": 0, "maximum": 600, "description": "\u0417\u0430\u043f\u0430\u0441 \u043e\u0431\u0440\u0430\u0449\u0435\u043d\u0438\u0439 \u043d\u0430 \u0432\u0441\u043f\u043b\u0435\u0441\u043a \u0441\u0432\u0435\u0440\u0445 \u043c\u0438\u043d\u0443\u0442\u043d\u043e\u0433\u043e \u043f\u0440\u0435\u0434\u0435\u043b\u0430."},',
    '        "call_bytes": {"type": "integer", "minimum": 1024, "maximum": 8388608, "description": "\u041f\u0440\u0435\u0434\u0435\u043b \u043e\u0431\u044a\u0451\u043c\u0430 \u043e\u0434\u043d\u043e\u0433\u043e \u043e\u0431\u0440\u0430\u0449\u0435\u043d\u0438\u044f \u0432 \u0431\u0430\u0439\u0442\u0430\u0445."},',
    '        "concurrent": {"type": "integer", "minimum": 1, "maximum": 64, "description": "\u0421\u043a\u043e\u043b\u044c\u043a\u043e \u043e\u0434\u043d\u043e\u0432\u0440\u0435\u043c\u0435\u043d\u043d\u044b\u0445 \u043e\u0431\u0440\u0430\u0449\u0435\u043d\u0438\u0439 \u0434\u043e\u043f\u0443\u0441\u043a\u0430\u0435\u0442\u0441\u044f."},',
    '        "mode": {"type": "string", "enum": ["count", "enforce"], "description": "\u0420\u0435\u0436\u0438\u043c: count \u0442\u043e\u043b\u044c\u043a\u043e \u0441\u0447\u0438\u0442\u0430\u0435\u0442, enforce \u043e\u0442\u043a\u043b\u043e\u043d\u044f\u0435\u0442 \u0441\u0432\u0435\u0440\u0445 \u043f\u0440\u0435\u0434\u0435\u043b\u043e\u0432."},',
    '        "listen_port": {"$ref": "#/$defs/port", "description": "\u041f\u043e\u0440\u0442, \u043a\u043e\u0442\u043e\u0440\u044b\u0439 \u0441\u043b\u0443\u0448\u0430\u0435\u0442 \u043e\u0433\u0440\u0430\u043d\u0438\u0447\u0438\u0442\u0435\u043b\u044c."},',
    '        "upstream_port": {"$ref": "#/$defs/port", "description": "\u041f\u043e\u0440\u0442 \u043c\u043e\u0441\u0442\u0430 \u0437\u0430 \u043e\u0433\u0440\u0430\u043d\u0438\u0447\u0438\u0442\u0435\u043b\u0435\u043c."},',
    '        "journal_path": {"$ref": "#/$defs/winpath", "description": "\u0424\u0430\u0439\u043b \u0436\u0443\u0440\u043d\u0430\u043b\u0430 \u043e\u0433\u0440\u0430\u043d\u0438\u0447\u0438\u0442\u0435\u043b\u044f."}',
    '      },',
    '      "required": ["requests_per_minute", "burst", "call_bytes", "concurrent", "mode", "listen_port", "upstream_port", "journal_path"],',
    '      "additionalProperties": false',
    '    },',
]
S_BLOCK = "\n".join(S_LINES) + "\n    "

RET_PROP = '        "limitguard_journal_days": {"type": "integer", "minimum": 1, "maximum": 365, "description": "\u0421\u043a\u043e\u043b\u044c\u043a\u043e \u0434\u043d\u0435\u0439 \u0445\u0440\u0430\u043d\u0438\u0442\u0441\u044f \u0436\u0443\u0440\u043d\u0430\u043b \u043e\u0433\u0440\u0430\u043d\u0438\u0447\u0438\u0442\u0435\u043b\u044f."},\n        "reports_retention":'

B_LINES = [
    '"limitguard": {',
    '  "requests_per_minute": 60,',
    '  "burst": 30,',
    '  "call_bytes": 2097152,',
    '  "concurrent": 8,',
    '  "mode": "count",',
    '  "listen_port": 8099,',
    '  "upstream_port": 8100,',
    '  "journal_path": "C:\\\\Perpl_onprem\\\\state\\\\limitguard.jsonl"',
    ' },',
]
B_BLOCK = "\r\n".join(B_LINES) + "\r\n "

LV = [
    '  "limitguard.requests_per_minute": "core",',
    '  "limitguard.burst": "core",',
    '  "limitguard.call_bytes": "core",',
    '  "limitguard.concurrent": "core",',
    '  "limitguard.mode": "core",',
    '  "limitguard.listen_port": "core",',
    '  "limitguard.upstream_port": "core",',
    '  "limitguard.journal_path": "core",',
    '  "retention.limitguard_journal_days": "core",',
]

try:
    s = read_text(SP)
    b = read_text(BP)
    i = s.find('"change_semantics"')
    print("PROBE_TOPRQ|" + repr(s[max(0, i - 160):i + 40]))
    s2 = rep(s, '"retention": {\n      "type": "object",', S_BLOCK + '"retention": {\n      "type": "object",', "schema.section")
    s2 = rep(s2, '        "reports_retention":', RET_PROP, "schema.retention.prop")
    s2 = rep(s2, '"watchdog_events_hours", "reports_retention", "logs_retention"]', '"watchdog_events_hours", "limitguard_journal_days", "reports_retention", "logs_retention"]', "schema.retention.req")

    b2 = rep(b, '"retention": {', B_BLOCK + '"retention": {', "baseline.section")
    b2 = rep(b2, '"reports_retention":', '"limitguard_journal_days": 14,\r\n  "reports_retention":', "baseline.retention")
    b2 = rep(b2, '"levels": {', '"levels": {' + "\r\n" + "\r\n".join(LV), "baseline.levels")

    sd = json.loads(s2)
    bd = json.loads(b2)
    jsonschema.validate(instance=bd, schema=sd)
    print("VALID=ok")
    print("LG_PROPS|" + ",".join(sorted(list(sd["properties"]["limitguard"]["properties"].keys()))))
    print("RET_PROP=" + str("limitguard_journal_days" in sd["properties"]["retention"]["properties"]))
    print("BASE_LG|" + json.dumps(bd["limitguard"], ensure_ascii=False))
    print("BASE_RET_DAYS=" + str(bd["retention"].get("limitguard_journal_days")))
    print("LEVELS_NEW=" + str(len([k for k in bd["levels"] if "limitguard" in k])))
    os.makedirs(BK, exist_ok=True)
    shutil.copy2(SP, os.path.join(BK, "schema.json." + ts + ".bak"))
    shutil.copy2(BP, os.path.join(BK, "baseline.json." + ts + ".bak"))
    with open(SP, "wb") as f:
        f.write(s2.encode("utf-8"))
    with open(BP, "wb") as f:
        f.write(b2.encode("utf-8"))
    print("SIZES|schema=" + str(os.path.getsize(SP)) + " baseline=" + str(os.path.getsize(BP)))
    print("SHA|schema=" + digest(SP) + " baseline=" + digest(BP))
    print("BACKUP_TS=" + ts)
    print("DONE_APPLY")
except Exception as e:
    print("ABORT|" + str(type(e).__name__) + " " + str(e)[:300])
print("RC 0")
