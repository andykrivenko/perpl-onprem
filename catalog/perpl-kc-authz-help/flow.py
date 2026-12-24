"""Синтаксис keychain-auth authorize."""
import subprocess

KC = "C:" + chr(92) + "Perpl_onprem" + chr(92) + "bin" + chr(92) + "keychain-auth.exe"
r = subprocess.run([KC, "authorize", "--help"], capture_output=True)
txt = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")
print("rc=" + str(r.returncode))
for ln in txt.splitlines():
    s = ln.rstrip()
    if s.strip():
        print("  " + s.encode("ascii", "replace").decode("ascii")[:78])
