import os, sys, subprocess, datetime, hashlib

ROOT = r"C:\Perpl_onprem"
HB = os.path.join(ROOT, "state", "ops", "session-heartbeat.txt")
SCH = os.path.join(ROOT, "tools", "prefect-schedules.py")
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")

now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
f = open(HB, "w")
f.write(now + " working\nagent=" + now + " status=diag\n")
f.close()

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:150]

def runps(cmd):
    o = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    return o.stdout.decode("cp1251", "replace")

q = "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*prefect-schedules.py*' } | ForEach-Object { [string]$_.ProcessId + '~' + $_.CreationDate + '~' + $_.Name }"
print("PROCS")
for l in runps(q).strip().splitlines()[:8]:
    print("P|" + cl(l))

env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c2 = subprocess.run([VENV, SCH, "--check"], capture_output=True, env=env)
print("CHECK_RC=%d" % c2.returncode)
for l in c2.stdout.decode("cp1251", "replace").strip().splitlines()[-4:]:
    print("K|" + cl(l))
for l in c2.stderr.decode("cp1251", "replace").strip().splitlines()[-2:]:
    print("KE|" + cl(l))
print("HB=%r" % open(HB, "r").read())
