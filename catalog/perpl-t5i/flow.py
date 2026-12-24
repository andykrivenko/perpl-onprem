import json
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
def perpl_t5i():
    port = ""
    with open(LOG, "r", encoding="utf-8", errors="replace") as f:
        ls = f.read().splitlines()
    for ln in ls:
        low = ln.lower()
        if "running on" in low or "uvicorn running" in low:
            m = re.search(r":(\d{2,5})", ln)
            if m:
                port = m.group(1)
                print("BAN " + json.dumps(ln[:60], ensure_ascii=True))
                break
    if not port:
        port = "8000"
    print("PORT " + port)
    seen = {}
    for k in range(42):
        txt = run(["netstat", "-ano", "-p", "TCP"])
        for ln in txt.splitlines():
            if ":" + port not in ln or "ESTABLISHED" not in ln:
                continue
            parts = ln.split()
            if len(parts) < 5:
                continue
            seen[parts[4]] = parts[1][-20:]
        time.sleep(1)
    print("PIDS " + str(len(seen)))
    n = 0
    for pid, raddr in seen.items():
        n += 1
        if n > 6:
            break
        tl = run(["tasklist", "/fi", "PID eq " + pid, "/fo", "CSV", "/nh"], 20)
        nm = tl.split(",")[0].strip('"') if tl else "?"
        print("P " + pid + " " + nm[:16] + " " + raddr)

if __name__ == "__main__":
    perpl_t5i()
