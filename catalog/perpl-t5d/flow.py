import json
import os
import re
import subprocess
import time
from prefect import flow

LOG = "C:/Perpl_onprem/logs/as-api.out.log"

def run(args, t=30):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=t, errors="replace")
        return r.stdout or ""
    except Exception:
        return ""

@flow
def perpl_t5d():
    port = ""
    with open(LOG, "r", encoding="utf-8", errors="replace") as f:
        head = f.read().splitlines()[:80]
    for ln in head:
        if "running on" in ln.lower():
            m = re.search(r":(\d{2,5})", ln)
            if m:
                port = m.group(1)
                break
    print("PORT " + (port if port else "none"))
    if not port:
        return
    seen = {}
    for k in range(40):
        txt = run(["netstat", "-ano", "-p", "TCP"])
        for ln in txt.splitlines():
            if ":" + port not in ln:
                continue
            parts = ln.split()
            if len(parts) < 5:
                continue
            if parts[3] != "ESTABLISHED":
                continue
            seen[parts[4]] = parts[1][:40]
        time.sleep(1)
    print("PIDS " + str(len(seen)))
    n = 0
    for pid, raddr in seen.items():
        n += 1
        if n > 6:
            break
        tl = run(["tasklist", "/fi", "PID eq " + pid, "/fo", "CSV", "/nh"], 20)
        nm = tl.split(",")[0].strip('"') if tl else "?"
        print("P " + pid + " " + nm[:22] + " " + raddr[-22:])

if __name__ == "__main__":
    perpl_t5d()
