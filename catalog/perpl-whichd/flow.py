"""Какой демон обслуживает мои команды."""
import os, subprocess, time

BS = chr(92)
KC = "C:" + BS + "Perpl_onprem" + BS + "bin" + BS + "keychain-auth.exe"
SYS = "C:" + BS + "Windows" + BS + "System32" + BS + "config" + BS + "systemprofile" + BS + ".agentsecrets" + BS + "audit.db"
PRF = "C:" + BS + "Users" + BS + "pplx_svc" + BS + ".agentsecrets" + BS + "audit.db"
TARGET = "C:" + BS + "Users" + BS + "pplx_svc" + BS + ".agentsecrets" + BS + "bin" + BS + "agentsecrets.exe_3.4.0"

def age(p):
    return int(time.time() - os.path.getmtime(p)) if os.path.exists(p) else -1

print("A0 sys=" + str(age(SYS)) + " prf=" + str(age(PRF)))
r = subprocess.run([KC, "check", TARGET, "AgentSecrets"], capture_output=True)
print("CHECK rc=" + str(r.returncode))
print("A1 sys=" + str(age(SYS)) + " prf=" + str(age(PRF)))
r2 = subprocess.run([KC, "--help"], capture_output=True)
txt = ((r2.stdout or b"") + (r2.stderr or b"")).decode("utf-8", "replace")
seen = False
for ln in txt.splitlines():
    s = ln.strip()
    if s.startswith("completion"):
        seen = True
    if seen and s:
        print("  H " + s.encode("ascii", "replace").decode("ascii")[:60])
