import os, sys, subprocess, datetime, hashlib, time

ROOT = r"C:\Perpl_onprem"
HB = os.path.join(ROOT, "state", "ops", "session-heartbeat.txt")
SCH = os.path.join(ROOT, "tools", "prefect-schedules.py")
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
HBF = os.path.join(ROOT, "catalog", "perpl-heartbeat", "flow.py")

now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
f = open(HB, "w")
f.write(now + " working\nagent=" + now + " status=sched-fix2\n")
f.close()
print("HB=%r" % open(HB, "r").read())

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)

def runps(cmd):
    o = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    return o.stdout.decode("cp1251", "replace")

src = open(SCH, "rb").read().decode("latin-1")
lines = src.splitlines(True)
bs4 = chr(92) * 4
ok = False
for i, l in enumerate(lines):
    if "perpl-heartbeat" in l:
        eol = "\r\n" if l.endswith("\r\n") else "\n"
        lines[i] = '    ("perpl-heartbeat", "catalog' + bs4 + "perpl-heartbeat" + bs4 + 'flow.py", "*/10 * * * *"),' + eol
        ok = True
        print("OLD_LEN=%d" % len(l))
if not ok:
    print("FIX=fail_no_line")
    raise SystemExit(2)
out = "".join(lines)
open(SCH, "wb").write(out.encode("latin-1"))
print("FIX=ok SIZE=%d SHA=%s" % (len(out), hashlib.sha256(out.encode("latin-1")).hexdigest().upper()))
for l in out.splitlines():
    if "perpl-heartbeat" in l:
        print("NEWLINE=%s" % cl(l))

c = subprocess.run([sys.executable, "-c", "import py_compile,sys; py_compile.compile(sys.argv[1], doraise=True); print('PY_OK')", SCH], capture_output=True)
print("PYC=%s WARN=%s" % (c.stdout.decode("cp1251", "replace").strip(), cl(c.stderr.decode("cp1251", "replace").strip()[-90:])))

env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c2 = subprocess.run([VENV, SCH, "--check"], capture_output=True, env=env)
print("CHECK_RC=%d" % c2.returncode)
for l in c2.stdout.decode("cp1251", "replace").strip().splitlines()[-4:]:
    print("K|" + cl(l))
for l in c2.stderr.decode("cp1251", "replace").strip().splitlines()[-2:]:
    print("KE|" + cl(l))

q = "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*prefect-schedules.py*' } | ForEach-Object { [string]$_.ProcessId }"
before = runps(q).split()
print("PIDS_BEFORE=%r" % before)
for p in before:
    runps("Stop-Process -Id " + p + " -Force -ErrorAction SilentlyContinue")
time.sleep(3)
print("START=%s" % cl(runps("Start-Process -FilePath 'C:\\Perpl_onprem\\bin\\start-prefect-schedules.cmd' -WindowStyle Hidden; 'STARTED'").strip()))
time.sleep(18)
after = runps(q).split()
print("PIDS_AFTER=%r" % after)
