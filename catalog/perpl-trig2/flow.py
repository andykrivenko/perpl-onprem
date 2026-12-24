"""Строки со значениями по трём задачам: пути, времена, интервалы."""
import re
import subprocess

for tn in ("perpl-watchdog", "perpl-svc-switch2"):
    p = subprocess.run(["schtasks", "/query", "/tn", tn, "/fo", "list", "/v"],
                       capture_output=True, timeout=120)
    o = p.stdout.decode("cp866", "replace")
    print("T " + tn + " l=" + str(len(o.splitlines())))
    n = 0
    for ln in o.splitlines():
        v = ln.split(":", 1)
        if len(v) < 2:
            continue
        val = v[1].strip()
        if not val:
            continue
        if re.search(r"[0-9]|\\|PT|P1D|P1H|N/A", val) and n < 9:
            print("  " + val.encode("ascii", "replace").decode("ascii")[:56])
            n += 1
