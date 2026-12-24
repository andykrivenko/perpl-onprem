import os, subprocess
ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "show_login.py")
src = '''import os
p = r"C:\Perpl_onprem\state\ops\as-restore-login.ps1"
ls = open(p, "r", errors="replace").read().splitlines()
for i in list(range(50, 82)) + list(range(140, 215)):
    if i <= len(ls):
        print(str(i) + ":" + ls[i-1].rstrip()[:110])
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:110]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:125])
