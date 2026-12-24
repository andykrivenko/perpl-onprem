import os, subprocess
ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "hb_wait1.py")
src = '''import os, time, datetime
h = os.path.join(r"C:\Perpl_onprem", "state", "ops", "session-heartbeat.txt")
for i in range(4):
    time.sleep(30)
    ls = open(h, "r").read().splitlines()
    print("T" + str(i), datetime.datetime.utcnow().strftime("%H:%M:%S"), "|", ls[0][:40] if ls else "EMPTY", "|", (ls[1][:40] if len(ls) > 1 else ""))
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:6]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:130])
