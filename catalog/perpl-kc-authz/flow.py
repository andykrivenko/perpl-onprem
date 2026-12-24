"""Выдать права и проверить."""
import subprocess

KC = "C:" + chr(92) + "Perpl_onprem" + chr(92) + "bin" + chr(92) + "keychain-auth.exe"
TARGET = "C:" + chr(92) + "Users" + chr(92) + "pplx_svc" + chr(92) + ".agentsecrets" + chr(92) + "bin" + chr(92) + "agentsecrets.exe_3.4.0"

r = subprocess.run([KC, "authorize", TARGET, "secrets"], capture_output=True)
txt = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")
print("AUTHZ rc=" + str(r.returncode) + " :: " + " ".join(txt.split())[:90].encode("ascii", "replace").decode("ascii"))

for svc in ("secrets", "agentsecrets"):
    r2 = subprocess.run([KC, "check", TARGET, svc], capture_output=True)
    t2 = ((r2.stdout or b"") + (r2.stderr or b"")).decode("utf-8", "replace")
    first = [x.strip() for x in t2.splitlines() if x.strip()]
    print("CHECK " + svc + " rc=" + str(r2.returncode) + " :: " + (first[0] if first else "").encode("ascii", "replace").decode("ascii")[:80])
