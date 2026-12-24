"""Кто обслужил вызов: свежесть аудита трёх профилей и триггеры двух заданий."""
import datetime
import os
import subprocess

AUD = [
    ("pplx_svc", r"C:\Users\pplx_svc\AppData\Local\keychain-auth\audit.log"),
    ("laptop_2", r"C:\Users\Laptop_2\AppData\Local\keychain-auth\audit.log"),
    ("system", r"C:\Windows\System32\config\systemprofile\AppData\Local\keychain-auth\audit.log"),
]
now = datetime.datetime.now(datetime.timezone.utc)
for tag, p in AUD:
    if os.path.exists(p):
        m = datetime.datetime.fromtimestamp(os.path.getmtime(p), datetime.timezone.utc)
        print("A " + tag + " age=" + str(int((now - m).total_seconds())) + "s sz=" + str(os.path.getsize(p)))
    else:
        print("A " + tag + " MISSING")

p = subprocess.run(["schtasks", "/query", "/fo", "csv", "/nh"], capture_output=True, timeout=150)
o = p.stdout.decode("cp866", "replace")
print("ST rc=" + str(p.returncode))
n = 0
for ln in o.splitlines():
    if "perpl-engine" in ln.lower():
        print("  " + ln.encode("ascii", "replace").decode("ascii")[:80])
        n += 1
        if n > 5:
            break
print("MATCH=" + str(n))
