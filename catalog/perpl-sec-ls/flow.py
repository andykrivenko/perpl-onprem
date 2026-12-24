"""Состав секретов текущей среды с предохранителями и маскировкой."""
import os
import re
import subprocess

EXE = r"C:\Users\pplx_svc\.agentsecrets\bin\agentsecrets.exe_3.4.0"
env = dict(os.environ)
env["USERPROFILE"] = r"C:\Users\pplx_svc"
env["HOME"] = r"C:\Users\pplx_svc"


def go(a):
    p = subprocess.run([EXE] + a, capture_output=True, timeout=120, env=env)
    return p.returncode, p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")


def procs():
    p = subprocess.run(["tasklist", "/fi", "imagename eq keychain-auth.exe", "/fo", "csv", "/nh"],
                       capture_output=True, timeout=90)
    o = p.stdout.decode("cp866", "replace")
    return sum(1 for ln in o.splitlines() if "keychain-auth" in ln)


def mask(t):
    return re.sub(r"[A-Za-z0-9+/=_\-]{26,}", "<M>", t).encode("ascii", "replace").decode("ascii")


rc, h = go(["secrets", "--help"])
st = False
subs = []
for ln in h.splitlines():
    if "Available Commands" in ln:
        st = True
        continue
    if st:
        m = re.match(r"^\s{2}([a-z][a-z-]+)\s", ln)
        if m:
            subs.append(m.group(1))
print("SUB=" + ",".join(subs[:9]))
t = "ls" if "ls" in subs else ("list" if "list" in subs else "")
print("T=" + t)
if t:
    b = procs()
    rc2, o = go(["secrets", t])
    print("RC=" + str(rc2) + " PRE=" + str(b))
    for ln in o.splitlines()[:13]:
        if ln.strip():
            print("|" + mask(ln.strip())[:84])
    a = procs()
    print("POST=" + str(a) + " RED=" + str(a > 2))
