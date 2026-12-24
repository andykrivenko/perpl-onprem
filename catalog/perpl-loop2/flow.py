"""Все задачи с perpl и журнал планировщика за окно создания 22.12 22:20-22:53 MSK."""
import subprocess

p = subprocess.run(["schtasks", "/query", "/fo", "csv", "/nh"], capture_output=True, timeout=150)
o = p.stdout.decode("cp866", "replace")
names = []
for ln in o.splitlines():
    if "perpl" in ln.lower():
        names.append(ln.split(",")[0].strip().strip('"'))
print("N=" + str(len(names)))
print("|".join(x.encode("ascii", "replace").decode("ascii") for x in names)[:420])

q = ("*[System[(EventID=106 or EventID=140 or EventID=141) and "
     "TimeCreated[@SystemTime>='2026-12-22T19:00:00.000Z' and "
     "@SystemTime<='2026-12-22T20:15:00.000Z']]]")
p2 = subprocess.run(["wevtutil", "qe", "Microsoft-Windows-TaskScheduler/Operational", "/q:" + q,
                     "/c:8", "/rd:true", "/f:text"], capture_output=True, timeout=150)
o2 = p2.stdout.decode("cp866", "replace")
print("EVT rc=" + str(p2.returncode) + " L=" + str(len(o2)))
keep = 0
for ln in o2.splitlines():
    t = ln.strip()
    if t.startswith("Date:") or t.startswith("Event ID:") or t.startswith("Task:"):
        print("  " + t.encode("ascii", "replace").decode("ascii")[:70])
        keep += 1
        if keep > 14:
            break