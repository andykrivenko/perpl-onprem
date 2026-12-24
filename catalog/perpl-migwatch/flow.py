import json
import os
import socket
import subprocess
import time
import urllib.request

ST = r"C:\Perpl_onprem\state"
NSSM = r"C:\Perpl_onprem\tools\nssm.exe"


def tail(p, n):
    if not os.path.exists(p):
        return "ABSENT"
    with open(p, "rb") as f:
        b = f.read().decode("utf-8", "replace")
    lines = [l for l in b.replace("\r\n", "\n").split("\n") if l.strip()]
    return " || ".join(lines[-n:])[:1400]


def run(cmd):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return ((p.stdout or "") + (p.stderr or "")).strip()
    except Exception as e:
        return "ERR " + str(e)


print("NOW|" + time.strftime("%Y-%m-%dT%H:%M:%S"))
lp = os.path.join(ST, "limit-migrate.log")
if os.path.exists(lp):
    print("LOG|size=" + str(os.path.getsize(lp)) + " mtime=" + time.strftime("%H:%M:%S", time.localtime(os.path.getmtime(lp))))
else:
    print("LOG|ABSENT")
print("LOGTAIL|" + tail(lp, 16))
for name in ["limit-migrate-report.json", "migrate.json", "migrate-ok.json", "migrate-abort.json"]:
    p = os.path.join(ST, name)
    if os.path.exists(p):
        with open(p, "rb") as f:
            txt = f.read().decode("utf-8-sig", "replace")
        print("F|" + name + " " + " ".join(txt.split())[:260])
    else:
        print("F|" + name + " ABSENT")
for svc in ["perpl-bridge", "perpl-limit"]:
    print("SVC|" + svc + "=" + run([NSSM, "status", svc])[:60])
for port in (8099, 8100):
    s = socket.socket()
    s.settimeout(2)
    try:
        s.connect(("127.0.0.1", port))
        print("PORT|" + str(port) + "=open")
    except Exception:
        print("PORT|" + str(port) + "=closed")
    finally:
        s.close()
try:
    r = urllib.request.urlopen("http://127.0.0.1:8099/__limit/health", timeout=5)
    print("HEALTH|" + str(r.status) + " " + r.read().decode("utf-8", "replace")[:260])
except Exception as e:
    print("HEALTH|err " + str(e)[:120])
print("RC 0")
