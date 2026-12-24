import subprocess, os, datetime

ROOT = r"C:\Perpl_onprem"
OPS = os.path.join(ROOT, "state", "ops")
HB = os.path.join(OPS, "session-heartbeat.txt")
if not os.path.isdir(OPS):
    os.makedirs(OPS)
now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
f = open(HB, "w")
f.write(now + " working")
f.close()
print("HB=%r" % open(HB, "r").read())

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)

def runps(cmd):
    o = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    return o.stdout.decode("cp1251", "replace")

out = runps("Get-ChildItem C:\Perpl_onprem\catalog -Directory -ErrorAction SilentlyContinue | ForEach-Object { $_.Name }")
lines = out.splitlines()
print("CATALOG=%d" % len(lines))
for l in lines[-12:]:
    print("C|" + cl(l))

out = runps("Get-ScheduledTask | Where-Object { $_.TaskName -match 'perpl|prefect' } | ForEach-Object { $_.TaskName + '|' + $_.State }")
print("TASKS=%d" % len(out.splitlines()))
for l in out.splitlines():
    print("T|" + cl(l))

p = os.path.join(ROOT, "bin", "start-prefect-schedules.cmd")
if os.path.isfile(p):
    b = open(p, "rb").read()
    print("SCHED_CMD_SIZE=%d" % len(b))
    for l in b.decode("latin-1").splitlines()[:10]:
        print("X|" + cl(l))
else:
    print("SCHED_CMD=missing")
