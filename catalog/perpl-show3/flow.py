import os, subprocess
ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "show3.py")
src = '''import io
B = "C:" + chr(92) + "Perpl_onprem" + chr(92) + "state" + chr(92) + "ops" + chr(92)
p1 = B + "as-restore-login.ps1"
p2 = B + "as-restore-system.ps1"
a = io.open(p1, "r", encoding="utf-8", errors="replace").read().splitlines()
b = io.open(p2, "r", encoding="utf-8", errors="replace").read().splitlines()
print("A1")
for i in list(range(140, 176)) + list(range(196, 216)):
    if i <= len(a):
        print("L" + str(i) + ":" + a[i-1].rstrip()[:105])
print("B1")
for i in list(range(50, 66)) + list(range(155, 172)):
    if i <= len(b):
        print("M" + str(i) + ":" + b[i-1].rstrip()[:105])
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:80]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:120])
