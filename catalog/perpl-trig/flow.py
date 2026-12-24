"""Триггеры трёх задач: watchdog и две svc-switch."""
import subprocess

KEYS = ("task to run", "status", "next run time", "schedule type", "start time",
        "repeat: every", "run as user")
for tn in ("perpl-watchdog", "perpl-svc-switch", "perpl-svc-switch2"):
    p = subprocess.run(["schtasks", "/query", "/tn", tn, "/fo", "list", "/v"],
                       capture_output=True, timeout=120)
    o = p.stdout.decode("cp866", "replace")
    print("T " + tn + " rc=" + str(p.returncode))
    n = 0
    for ln in o.splitlines():
        k = ln.split(":")[0].strip().lower()
        if k in KEYS and n < 6:
            print("  " + ln.strip().encode("ascii", "replace").decode("ascii")[:62])
            n += 1
