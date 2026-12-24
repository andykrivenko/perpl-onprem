import os, sys, subprocess, datetime, hashlib

ROOT = r"C:\Perpl_onprem"
HB = os.path.join(ROOT, "state", "ops", "session-heartbeat.txt")
SCH = os.path.join(ROOT, "tools", "prefect-schedules.py")

now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
f = open(HB, "w")
f.write(now + " working\nagent=" + now + " status=verify\n")
f.close()
print("HB=%r" % open(HB, "r").read())

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)

def runps(cmd):
    o = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    return o.stdout.decode("cp1251", "replace").strip()

src = open(SCH, "rb").read().decode("latin-1")
print("SCH_SIZE=%d SCH_SHA=%s" % (len(src), hashlib.sha256(src.encode("latin-1")).hexdigest().upper()))
for l in src.splitlines():
    if "perpl-heartbeat" in l:
        print("LINE=%r" % l)

print("FLOWFILE=%s" % os.path.isfile(os.path.join(ROOT, "catalog", "perpl-heartbeat", "flow.py")))
print("S3=%s" % os.path.isfile(os.path.join(ROOT, "catalog", "perpl-sched3", "flow.py")))
print("BAKS=%r" % sorted([x for x in os.listdir(os.path.join(ROOT, "tools")) if "prefect-schedules.py.bak" in x])[-3:])

q = "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*prefect-schedules.py*' } | ForEach-Object { [string]$_.ProcessId + '|' + $_.CreationDate }"
print("PIDS=%r" % cl(runps(q)).split("|")[:4])
