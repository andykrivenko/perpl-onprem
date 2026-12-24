"""Срез staging вызовом CLI с предохранителями по числу процессов и маскировкой значений."""
import os
import re
import subprocess

EXE = r"C:\Users\pplx_svc\.agentsecrets\bin\agentsecrets.exe_3.4.0"
HOME = r"C:\Users\pplx_svc"


def procs():
    p = subprocess.run(["tasklist", "/fi", "imagename eq keychain-auth.exe", "/fo", "csv", "/nh"],
                       capture_output=True, timeout=90)
    o = p.stdout.decode("cp866", "replace")
    return sum(1 for ln in o.splitlines() if "keychain-auth" in ln)


def mask(t):
    return re.sub(r"[A-Za-z0-9+/=_\-]{26,}", "<M>", t).encode("ascii", "replace").decode("ascii")


b = procs()
print("PRE=" + str(b))
env = dict(os.environ)
env["USERPROFILE"] = HOME
env["HOME"] = HOME
try:
    p = subprocess.run([EXE, "list"], capture_output=True, timeout=120, env=env)
    out = (p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace"))
    print("RC=" + str(p.returncode))
    for ln in out.splitlines()[:16]:
        if ln.strip():
            print("|" + mask(ln.strip())[:88])
except Exception as ex:
    print("EX " + str(ex)[:60])
a = procs()
print("POST=" + str(a) + " RED=" + str(a > 2))