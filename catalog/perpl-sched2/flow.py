import os, sys, subprocess, datetime, hashlib, time

ROOT = r"C:\Perpl_onprem"
HB = os.path.join(ROOT, "state", "ops", "session-heartbeat.txt")
SCH = os.path.join(ROOT, "tools", "prefect-schedules.py")
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")

now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
f = open(HB, "w")
f.write(now + " working\nagent=" + now + " status=sched-patch\n")
f.close()
print("HB=%r" % open(HB, "r").read())

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)

def runps(cmd):
    o = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    return o.stdout.decode("cp1251", "replace").strip()

src = open(SCH, "rb").read().decode("latin-1")
print("SCH_SIZE=%d SCH_SHA=%s" % (len(src), hashlib.sha256(src.encode("latin-1")).hexdigest().upper()))

if '"perpl-heartbeat"' in src:
    print("PATCH=already")
else:
    lines = src.splitlines(True)
    idx = None
    for i, l in enumerate(lines):
        if '"cred-scan"' in l:
            idx = i
    if idx is None:
        print("PATCH=fail_marker")
        raise SystemExit(2)
    eol = "\r\n" if lines[idx].endswith("\r\n") else "\n"
    newline = '    ("perpl-heartbeat", "catalog' + chr(92) + "perpl-heartbeat" + chr(92) + 'flow.py", "*/10 * * * *"),' + eol
    lines.insert(idx + 1, newline)
    out = "".join(lines)
    bak = SCH + ".bak-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    open(bak, "wb").write(src.encode("latin-1"))
    open(SCH, "wb").write(out.encode("latin-1"))
    print("BACKUP=%s" % os.path.basename(bak))
    print("PATCH=ok NEW_SIZE=%d NEW_SHA=%s" % (len(out), hashlib.sha256(out.encode("latin-1")).hexdigest().upper()))

c = subprocess.run([sys.executable, "-c", "import py_compile,sys; py_compile.compile(sys.argv[1], doraise=True); print('PY_OK')", SCH], capture_output=True)
print("PYC=%s ERR=%r" % (c.stdout.decode("cp1251", "replace").strip(), c.stderr.decode("cp1251", "replace")[-200:]))

env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c2 = subprocess.run([VENV, SCH, "--check"], capture_output=True, env=env)
print("CHECK_RC=%d" % c2.returncode)
for l in c2.stdout.decode("cp1251", "replace").strip().splitlines()[-4:]:
    print("K|" + cl(l))
for l in c2.stderr.decode("cp1251", "replace").strip().splitlines()[-2:]:
    print("KE|" + cl(l))
