import os, sys, subprocess, datetime, hashlib

ROOT = r"C:\Perpl_onprem"
HB = os.path.join(ROOT, "state", "ops", "session-heartbeat.txt")
SCH = os.path.join(ROOT, "tools", "prefect-schedules.py")

now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
f = open(HB, "w")
f.write(now + " working\nagent=" + now + " status=verify2\n")
f.close()
print("HB=%r" % open(HB, "r").read())

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)

def runps(cmd):
    o = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    return o.stdout.decode("cp1251", "replace")

src = open(SCH, "rb").read().decode("latin-1")
print("SCH_SIZE=%d SCH_SHA=%s" % (len(src), hashlib.sha256(src.encode("latin-1")).hexdigest().upper()))
for l in src.splitlines():
    if "perpl-heartbeat" in l:
        print("BYTES=%s" % cl("|".join(str(ord(ch)) for ch in l[-18:])))
print("S4=%s" % os.path.isfile(os.path.join(ROOT, "catalog", "perpl-sched4", "flow.py")))
q = "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*prefect-schedules.py*' } | ForEach-Object { [string]$_.ProcessId }"
print("PIDS=%r" % runps(q).split())
