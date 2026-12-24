import os, subprocess
ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "hb_c41.py")
src = '''import os, time, datetime
time.sleep(16)
print("NOWUTC", datetime.datetime.utcnow().strftime("%H:%M:%S"))
h = os.path.join(r"C:\Perpl_onprem", "state", "ops", "session-heartbeat.txt")
ls = open(h, "r").read().splitlines()
for l in ls[:3]:
    print("H", l[:80])
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:5]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:120])
