import os, subprocess
ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([VENV, os.path.join(ROOT, "state", "ops", "hb_hist3.py")], capture_output=True, env=env)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:4]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:120])
for l in open(os.path.join(ROOT, "state", "ops", "hb_monitor.log")).read().strip().splitlines()[-1:]:
    print("H|" + "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:200])
