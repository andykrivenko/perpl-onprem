"""Безопасный срез config.json профиля и число процессов keychain-auth."""
import json
import os
import subprocess

CFG = r"C:\Users\pplx_svc\.agentsecrets\config.json"
SEC = ("token", "key", "secret", "password", "bearer", "auth")

d = json.load(open(CFG, encoding="utf-8", errors="replace"))
print("KEYS=" + ",".join(list(d.keys())[:12]).encode("ascii", "replace").decode("ascii")[:110])
for k, v in d.items():
    kl = k.lower()
    if any(s in kl for s in SEC):
        print("S " + k[:20] + " len=" + str(len(str(v))))
    elif isinstance(v, (str, int, bool)) or v is None:
        print("V " + k[:20] + "=" + str(v).encode("ascii", "replace").decode("ascii")[:40])
    else:
        print("C " + k[:20] + " " + type(v).__name__ + "=" + str(len(v)))

p = subprocess.run(["tasklist", "/fi", "imagename eq keychain-auth.exe", "/fo", "csv", "/nh"],
                   capture_output=True, timeout=90)
out = p.stdout.decode("cp866", "replace")
n = sum(1 for ln in out.splitlines() if "keychain-auth" in ln)
print("PROC=" + str(n))