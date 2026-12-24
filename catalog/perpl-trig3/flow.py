"""Полная команда запуска задач watchdog и svc-switch2."""
import subprocess

for tn in ("perpl-watchdog", "perpl-svc-switch2"):
    p = subprocess.run(["schtasks", "/query", "/tn", tn, "/fo", "list", "/v"],
                       capture_output=True, timeout=120)
    o = p.stdout.decode("cp866", "replace")
    print("T " + tn)
    for ln in o.splitlines():
        if "powershell" in ln.lower() or ".ps1" in ln.lower() or ".cmd" in ln.lower():
            print("  " + ln.strip().encode("ascii", "replace").decode("ascii")[:150])
            break
