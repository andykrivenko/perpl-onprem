"""Размер и отпечаток скрипта чистки, имена хранилища, триггеры двух заданий. Без значений секретов."""
import hashlib
import os
import subprocess

OPS = r"C:\Perpl_onprem\state\ops"
CLN = os.path.join(OPS, "operator-profile-cleanup.ps1")
NAM = os.path.join(OPS, "store-names.txt")


def ac(t, w):
    return t.encode("ascii", "replace").decode("ascii").strip()[:w]


if os.path.exists(CLN):
    b = open(CLN, "rb").read()
    print("CLN SZ=" + str(len(b)) + " SHA=" + hashlib.sha256(b).hexdigest()[:16].upper())
else:
    print("CLN MISSING")

if os.path.exists(NAM):
    rows = [x.strip() for x in open(NAM, encoding="utf-8", errors="replace") if x.strip()]
    print("NAMES=" + str(len(rows)))
    for r in rows[:16]:
        print("N " + ac(r, 34))
else:
    print("NAMES MISSING")

for tn in ("perpl-engine-switch", "perpl-engine-guard"):
    try:
        p = subprocess.run(["schtasks", "/query", "/tn", tn, "/fo", "list", "/v"],
                           capture_output=True, text=True, timeout=90)
        keep = []
        for ln in p.stdout.splitlines():
            k = ln.split(":")[0].strip().lower()
            if k in ("taskname", "status", "next run time", "schedule type", "start time",
                     "start date", "last run time", "repeat: every", "task to run"):
                keep.append(ac(ln, 78))
        print("T " + tn + " rc=" + str(p.returncode) + " n=" + str(len(keep)))
        for k in keep[:8]:
            print("  " + k)
        if p.returncode != 0:
            print("  ERR " + ac(p.stderr + p.stdout, 70))
    except Exception as ex:
        print("T " + tn + " EX " + ac(str(ex), 60))