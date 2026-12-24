import json
import os
import re
import subprocess
from prefect import flow

PLAN = "C:/Perpl_onprem/docs/perpl-plan-dovodki-laptop2.md"
LOG = "C:/Perpl_onprem/logs/as-api.out.log"

@flow
def perpl_t5c():
    with open(PLAN, "r", encoding="utf-8") as f:
        p = f.read().splitlines()
    print("P171 " + json.dumps(p[170][:120], ensure_ascii=True))
    print("P400 " + json.dumps(p[399][:120], ensure_ascii=True))
    with open(LOG, "r", encoding="utf-8", errors="replace") as f:
        ls = f.read().splitlines()
    port = ""
    for ln in ls[:60]:
        if "running on" in ln.lower() or "uvicorn" in ln.lower():
            m = re.search(r":(\d{2,5})", ln)
            if m:
                port = m.group(1)
                print("PORT " + port + " " + json.dumps(ln[:50], ensure_ascii=True))
                break
    if not port:
        print("PORT none")
    try:
        r = subprocess.run(["schtasks", "/query", "/fo", "CSV", "/nh"], capture_output=True, text=True, timeout=60, errors="replace")
        names = []
        for ln in (r.stdout or "").splitlines():
            parts = ln.split(",")
            if len(parts) > 1:
                nm = parts[0].strip('"')
                low = nm.lower()
                if any(k in low for k in ("perpl", "probe", "monitor", "watch")):
                    names.append(nm)
        print("TASKN " + str(len(names)))
        for nm in names[:12]:
            print("T " + nm[:46])

if __name__ == "__main__":
    perpl_t5c()
