import os, subprocess
ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "find_scr.py")
src = '''import os
names = ["as-restore-login.ps1", "as-restore-system.ps1", "operator-engine-switch.ps1", "operator-profile-cleanup.ps1"]
base = r"C:\Perpl_onprem"
for dp, dn, fn in os.walk(base):
    if "\\node_modules" in dp or "\\releases" in dp or "\\.git" in dp:
        continue
    for f in fn:
        if f in names:
            p = os.path.join(dp, f)
            try:
                sz = os.path.getsize(p)
            except Exception:
                sz = -1
            print("F", p.replace(base, "."), sz)
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:12]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:170])
