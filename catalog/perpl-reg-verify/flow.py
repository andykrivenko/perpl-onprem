"""Приёмка шага 3: список имён секретов под профилем службы."""
import os, subprocess

HOME = r"C:\Users\pplx_svc"
TARGET = HOME + r"\.agentsecrets\bin\agentsecrets.exe_3.4.0"
env = dict(os.environ)
env["USERPROFILE"] = HOME
env["APPDATA"] = HOME + r"\AppData\Roaming"
env["LOCALAPPDATA"] = HOME + r"\AppData\Local"

r = subprocess.run([TARGET, "secrets", "list"], capture_output=True, env=env)
out = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")
print("rc=" + str(r.returncode) + " len=" + str(len(out)))
names = []
for ln in out.splitlines():
    s = ln.strip()
    if not s:
        continue
    tok = s.split()[0].split("=")[0]
    if tok.count("_") >= 1 and tok.upper() == tok and len(tok) > 3:
        names.append(tok)
    else:
        print("  msg " + s.encode("ascii", "replace").decode("ascii")[:60])
print("NAMES n=" + str(len(names)))
print("  " + ",".join(names).encode("ascii", "replace").decode("ascii")[:150])
