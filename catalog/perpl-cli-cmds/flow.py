"""Имена команд CLI и подсказка по команде статуса."""
import os
import re
import subprocess

EXE = r"C:\Users\pplx_svc\.agentsecrets\bin\agentsecrets.exe_3.4.0"
env = dict(os.environ)
env["USERPROFILE"] = r"C:\Users\pplx_svc"
env["HOME"] = r"C:\Users\pplx_svc"
p = subprocess.run([EXE, "--help"], capture_output=True, timeout=120, env=env)
out = p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")
started = False
n = 0
for ln in out.splitlines():
    if "Available Commands" in ln:
        started = True
        continue
    if started:
        m = re.match(r"^\s{2}([a-z][a-z-]+)\s", ln)
        if m:
            print("C " + m.group(1))
            n += 1
        if n >= 24:
            break
