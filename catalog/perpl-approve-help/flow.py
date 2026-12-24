"""Полные данные очереди и синтаксис approve."""
import subprocess

BS = chr(92)
Q = chr(34)
KC = "C:" + BS + "Perpl_onprem" + BS + "bin" + BS + "keychain-auth.exe"
r = subprocess.run([KC, "list-pending"], capture_output=True)
txt = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")
for ln in txt.splitlines():
    s = ln.strip()
    if s.startswith(("Path:", "Hash:", "Command:", "Attempted:")):
        print("  " + s.encode("ascii", "replace").decode("ascii")[:120])
r2 = subprocess.run([KC, "approve", "--help"], capture_output=True)
t2 = ((r2.stdout or b"") + (r2.stderr or b"")).decode("utf-8", "replace")
for ln in [x for x in t2.splitlines() if x.strip()][:9]:
    print("  A " + ln.strip().encode("ascii", "replace").decode("ascii")[:110])