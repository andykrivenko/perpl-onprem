"""Полный список имён хранилища, срез store-probe, задания планировщика другим способом."""
import os
import subprocess

OPS = r"C:\Perpl_onprem\state\ops"
CAT = r"C:\Perpl_onprem\catalog"


def ac(t, w):
    return t.encode("ascii", "replace").decode("ascii").strip()[:w]


for f in ("store-names.txt", "store-probe.txt"):
    p = os.path.join(OPS, f)
    if os.path.exists(p):
        rows = [x.rstrip() for x in open(p, encoding="utf-8", errors="replace")]
        print(f + " L=" + str(len(rows)))
        for r in rows[:4]:
            print("  " + ac(r, 300))
    else:
        print(f + " MISSING")

try:
    d = sorted(x for x in os.listdir(CAT) if "probe" in x or "store" in x or "key" in x)
    print("CAT=" + ",".join(d)[:240])
except Exception:
    print("CAT EX")

cmd = "Get-ScheduledTask | Where-Object {$_.TaskName -like 'perpl*'} | ForEach-Object { $_.TaskName + '|' + $_.State }"
p = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, timeout=150)
out = p.stdout.decode("cp866", "replace")
print("TASKS rc=" + str(p.returncode))
for ln in out.splitlines()[:12]:
    if ln.strip():
        print("  " + ac(ln, 50))
if not out.strip():
    print("  E " + ac(p.stderr.decode("cp866", "replace"), 90))
