import json
import re
import subprocess
import time
from prefect import flow

LOG = "C:/Perpl_onprem/logs/as-api.out.log"

def run(args, t=20):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=t, errors="replace")
        return r.stdout or ""
    except Exception:
        return ""

@flow
def perpl_t5j():
    port = ""
    with open(LOG, "r", encoding="utf-8", errors="replace") as f:
        ls = f.read().splitlines()
    for ln in ls:
        low = ln.lower()
        if "running on" in low:
            m = re.search(r":(\d{2,5})", ln)
            if m:
                port = m.group(1)
                break
    if not port:
        port = "8000"
    print("PORT " + port)
    seen = {}
    for k in range(22):
        txt = run(["netstat", "-ano", "-p", "TCP"], 8)
        for ln in txt.splitlines():
            if ":" + port not in ln or "ESTABLISHED" not in ln:
                continue
            parts = ln.split()
            if len(parts) < 5:
                continue
            seen[parts[4]] = parts[1][-18:]
    print("PIDS " + str(len(seen)))
    n = 0
    for pid, raddr in seen.items():
        n += 1
        if n > 5:
            break
        tl = run(["tasklist", "/fi", "PID eq " + pid, "/fo", "CSV", "/nh"], 10)
        nm = tl.split(",")[0].strip('"') if tl else "?"
        print("P " + pid + " " + nm[:14] + " " + raddr)

if __name__ == "__main__":
    perpl_t5j()
