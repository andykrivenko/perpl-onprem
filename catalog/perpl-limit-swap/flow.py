"""Подмена ограничителя: стоп, копия, старт, проверка, автооткат при неудаче."""
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import time

ROOT = r"C:\Perpl_onprem"
LIVE = os.path.join(ROOT, "tools", "mcp-limit.js")
MARK = os.path.join(ROOT, "tools", "mcp-limit-mark.js")
BAK = os.path.join(ROOT, "state", "backup", "mcp-limit.js.20261222T215249.swap.bak")
ST = os.path.join(ROOT, "state", "limit-state.json")
JI = os.path.join(ROOT, "state", "limitguard.jsonl")


def ac(t, w):
    return t.encode("ascii", "replace").decode("ascii").strip()[:w]


def run(a, to=90):
    return subprocess.run(a, capture_output=True, timeout=to)


def ts(d):
    return d.strftime("%H:%M:%S.") + str(d.microsecond // 1000)


def state():
    try:
        d = json.load(open(ST, encoding="utf-8", errors="replace"))
        s = d.get("sessions")
        return str(d.get("ts"))[:24] + " S=" + str(len(s) if hasattr(s, "__len__") else -1)
    except Exception as ex:
        return "EX " + ac(str(ex), 40)


def up():
    port = False
    runn = False
    try:
        o = run(["netstat", "-ano"], 60).stdout.decode("cp866", "replace")
        for ln in o.splitlines():
            if ":8099" in ln and "LISTEN" in ln.upper():
                port = True
                break
        q = run(["sc", "query", "perpl-limit"], 60).stdout.decode("cp866", "replace").upper()
        runn = "RUNNING" in q
    except Exception:
        pass
    return port and runn


def h(p):
    b = open(p, "rb").read()
    return str(len(b)) + "/" + hashlib.sha256(b).hexdigest()[:16].upper()


t0 = datetime.datetime.now(datetime.timezone.utc)
print("T0=" + ts(t0) + " PRE=" + state() + " UP0=" + str(up()))
rc = run(["sc", "stop", "perpl-limit"]).returncode
for _ in range(30):
    time.sleep(1)
    if "STOPPED" in run(["sc", "query", "perpl-limit"]).stdout.decode("cp866", "replace").upper():
        break
t1 = datetime.datetime.now(datetime.timezone.utc)
print("STOP rc=" + str(rc) + " T=" + ts(t1))
shutil.copyfile(MARK, LIVE)
print("COP " + h(LIVE))
rc2 = run(["sc", "start", "perpl-limit"]).returncode
ok = False
for _ in range(45):
    time.sleep(1)
    if up():
        ok = True
        break
t2 = datetime.datetime.now(datetime.timezone.utc)
print("STRT rc=" + str(rc2) + " T=" + ts(t2) + " UP=" + str(ok))
if not ok:
    run(["sc", "stop", "perpl-limit"])
    time.sleep(3)
    shutil.copyfile(BAK, LIVE)
    run(["sc", "start", "perpl-limit"])
    time.sleep(5)
    print("RBACK " + h(LIVE) + " UP=" + str(up()))
else:
    print("POST=" + state() + " DEAD=" + str(round((t2 - t1).total_seconds(), 1)))
    try:
        rows = [x.rstrip() for x in open(JI, encoding="utf-8", errors="replace") if x.strip()]
        print("JL=" + str(len(rows)) + " L>" + ac(rows[-1], 78))
    except Exception as ex:
        print("JL EX " + ac(str(ex), 40))
