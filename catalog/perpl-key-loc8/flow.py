"""Только чтение перед подменой ограничителя: отпечатки трёх файлов, синтаксис нового, счётчики, время."""
import datetime
import hashlib
import json
import os
import subprocess

ROOT = r"C:\Perpl_onprem"
LIVE = os.path.join(ROOT, "tools", "mcp-limit.js")
MARK = os.path.join(ROOT, "tools", "mcp-limit-mark.js")
BAK = os.path.join(ROOT, "state", "backup", "mcp-limit.js.20261222T215249.swap.bak")
ST = os.path.join(ROOT, "state", "limit-state.json")


def ac(t, w):
    return t.encode("ascii", "replace").decode("ascii").strip()[:w]


def fh(label, p):
    if not os.path.exists(p):
        print(label + " MISSING")
        return
    b = open(p, "rb").read()
    print(label + " SZ=" + str(len(b)) + " SHA=" + hashlib.sha256(b).hexdigest()[:16].upper())


fh("LIVE", LIVE)
fh("BAK", BAK)
fh("MARK", MARK)

try:
    p = subprocess.run(["node", "--check", MARK], capture_output=True, timeout=90)
    print("CHK rc=" + str(p.returncode) + " " + ac(p.stderr.decode("cp866", "replace") + p.stdout.decode("cp866", "replace"), 80))
except Exception as ex:
    print("CHK EX " + ac(str(ex), 60))

if os.path.exists(ST):
    try:
        d = json.load(open(ST, encoding="utf-8", errors="replace"))
        print("STKEYS=" + ",".join(list(d.keys())[:10])[:120])
        tot = d.get("total_requests", d.get("requests", None))
        print("STTOT=" + str(tot))
    except Exception as ex:
        print("ST EX " + ac(str(ex), 60))
else:
    print("ST MISSING")

print("NOW=" + datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
