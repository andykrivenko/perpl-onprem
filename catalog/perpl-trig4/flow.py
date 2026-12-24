"""Полный путь скрипта watchdog и что он делает с хранилищем."""
import os
import re
import subprocess

p = subprocess.run(["schtasks", "/query", "/tn", "perpl-watchdog", "/fo", "list", "/v"],
                   capture_output=True, timeout=120)
o = p.stdout.decode("cp866", "replace")
path = ""
for ln in o.splitlines():
    if "powershell" in ln.lower() and ".ps1" in ln.lower():
        m = re.search(r'"([^"]+\.ps1)"', ln)
        if m:
            path = m.group(1)
        else:
            m = re.search(r"(\S+\.ps1)", ln)
            path = m.group(1) if m else ""
        break
print("W=" + path.encode("ascii", "replace").decode("ascii")[:120])
if path and os.path.exists(path):
    s = open(path, encoding="utf-8", errors="replace").read()
    print("SZ=" + str(len(s)) + " L=" + str(len(s.splitlines())))
    n = 0
    for ln in s.splitlines():
        low = ln.lower()
        if any(k in low for k in ("keychain", "agentsecrets", "start-service", "start-process",
                                  "restart", "stop-service", "perpl-eng", "nssm")):
            print("  " + ln.strip().encode("ascii", "replace").decode("ascii")[:92])
            n += 1
            if n > 7:
                break
else:
    print("NF")
