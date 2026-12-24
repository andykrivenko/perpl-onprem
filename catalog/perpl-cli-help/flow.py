"""Список команд CLI хранилища из справки."""
import os
import subprocess

EXE = r"C:\Users\pplx_svc\.agentsecrets\bin\agentsecrets.exe_3.4.0"
env = dict(os.environ)
env["USERPROFILE"] = r"C:\Users\pplx_svc"
env["HOME"] = r"C:\Users\pplx_svc"
p = subprocess.run([EXE, "--help"], capture_output=True, timeout=120, env=env)
out = p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")
print("RC=" + str(p.returncode))
for ln in out.splitlines()[:26]:
    if ln.strip():
        print("|" + ln.strip().encode("ascii", "replace").decode("ascii")[:74])
