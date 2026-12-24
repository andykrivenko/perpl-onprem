"""Растёт ли журнал движка, какие задачи есть по perpl, журнал планировщика."""
import datetime
import os
import subprocess

LOG = r"C:\Perpl_onprem\logs\nssm-engine.out.log"
now = datetime.datetime.now(datetime.timezone.utc)
if os.path.exists(LOG):
    m = datetime.datetime.fromtimestamp(os.path.getmtime(LOG), datetime.timezone.utc)
    rows = open(LOG, encoding="utf-8", errors="replace").read().splitlines()
    print("LOG L=" + str(len(rows)) + " age=" + str(int((now - m).total_seconds())) + "s")
    for k in ("Injecting", "No secrets found", "Re-authoriz", "SEC-403"):
        print("  " + k + "=" + str(sum(1 for r in rows if k in r)))

p = subprocess.run(["schtasks", "/query", "/fo", "csv", "/nh"], capture_output=True, timeout=150)
o = p.stdout.decode("cp866", "replace")
hits = [ln for ln in o.splitlines() if "perpl" in ln.lower()]
print("TSK rc=" + str(p.returncode) + " n=" + str(len(hits)))
for h in hits[:6]:
    print("  " + h.split(",")[0].encode("ascii", "replace").decode("ascii")[:54])

q = "*[System[(EventID=106 or EventID=140 or EventID=141)]]"
p2 = subprocess.run(["wevtutil", "qe", "Microsoft-Windows-TaskScheduler/Operational", "/q:" + q,
                     "/c:6", "/rd:true", "/f:text"], capture_output=True, timeout=150)
o2 = p2.stdout.decode("cp866", "replace")
print("EVT rc=" + str(p2.returncode) + " L=" + str(len(o2)))
for ln in o2.splitlines()[:8]:
    if ln.strip():
        print("  " + ln.strip().encode("ascii", "replace").decode("ascii")[:72])