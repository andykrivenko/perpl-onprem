import os, subprocess
ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "show2.py")
src = '''import io
p = "C:" + chr(92) + "Perpl_onprem" + chr(92) + "state" + chr(92) + "ops" + chr(92) + "as-restore-login.ps1"
data = io.open(p, "r", encoding="utf-8", errors="replace").read()
ls = data.splitlines()
print("LINES", len(ls))
for i in range(52, 80):
    print(str(i) + ":" + ls[i-1].rstrip()[:110])
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
out = c.stdout.decode("cp1251", "replace").strip().splitlines()
for l in out[:34]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:125])
err = c.stderr.decode("cp1251", "replace").strip().splitlines()[-3:]
for l in err:
    print("E|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:125])
