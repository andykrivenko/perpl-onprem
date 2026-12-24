import os, subprocess
ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "grep_owner.py")
src = '''import os
base = r"C:\Perpl_onprem\state\ops"
files = ["as-restore-login.ps1", "as-restore-system.ps1", "operator-engine-switch.ps1", "operator-profile-cleanup.ps1"]
keys = ["SYSTEM", "Owner", "OwnerSid", "NT AUTHORITY", "GetOwner"]
for f in files:
    p = os.path.join(base, f)
    print("==", f)
    for i, l in enumerate(open(p, "r", errors="replace").read().splitlines(), 1):
        if any(k in l for k in keys):
            print(str(i) + ":" + l.strip()[:120])
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:70]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:140])
