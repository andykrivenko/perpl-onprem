"""Отпечаток скрипта, имена хранилища, триггеры заданий. Вывод декодируется вручную."""
import hashlib
import os
import subprocess

OPS = r"C:\Perpl_onprem\state\ops"


def ac(t, w):
    return t.encode("ascii", "replace").decode("ascii").strip()[:w]


c = os.path.join(OPS, "operator-profile-cleanup.ps1")
if os.path.exists(c):
    b = open(c, "rb").read()
    print("CLN SZ=" + str(len(b)) + " SHA=" + hashlib.sha256(b).hexdigest()[:16].upper())
else:
    print("CLN MISSING")

n = os.path.join(OPS, "store-names.txt")
if os.path.exists(n):
    rows = [x.strip() for x in open(n, encoding="utf-8", errors="replace") if x.strip()]
    print("NAMES=" + str(len(rows)))
    for r in rows[:14]:
        print("N " + ac(r, 32))
else:
    print("NAMES MISSING")

for tn in ("perpl-engine-switch", "perpl-engine-guard"):
    try:
        p = subprocess.run(["schtasks", "/query", "/tn", tn, "/fo", "list", "/v"],
                           capture_output=True, timeout=90)
        out = p.stdout.decode("cp866", "replace")
        keep = []
        for ln in out.splitlines():
            k = ln.split(":")[0].strip().lower()
            if k in ("taskname", "status", "next run time", "schedule type", "start time",
                     "last run time", "repeat: every"):
                keep.append(ac(ln, 74))
        print("T " + tn + " rc=" + str(p.returncode) + " n=" + str(len(keep)))
        for k in keep[:7]:
            print("  " + k)
        if p.returncode != 0:
            print("  ERR " + ac(out, 60))
    except Exception as ex:
        print("T " + tn + " EX " + ac(str(ex), 55))
