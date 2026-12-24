import os, subprocess

ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "hb_next.py")
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:6]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:170])
print("HB=%r" % open(os.path.join(ROOT, "state", "ops", "session-heartbeat.txt"), "r").read())
