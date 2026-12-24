import os, subprocess
ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "mon_tail.py")
src = '''import os, datetime
print("NOWUTC", datetime.datetime.utcnow().strftime("%H:%M:%S"))
p = os.path.join(r"C:\Perpl_onprem", "state", "ops", "hb_monitor.log")
if os.path.exists(p):
    ls = open(p, "r", errors="replace").read().splitlines()
    print("LINES", len(ls))
    for l in ls[-8:]:
        print("L", l[:110])
else:
    print("NOLOG")
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:14]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:130])
