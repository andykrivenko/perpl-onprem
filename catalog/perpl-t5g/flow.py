import json
import os
import subprocess
from prefect import flow

ROOTS = ["C:/Perpl_onprem/state", "C:/Perpl_onprem/bin", "C:/Perpl_onprem/tools", "C:/Perpl_onprem/catalog"]
NEEDLE = "as-api"

def run(args, t=40):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=t, errors="replace")
        return r.stdout or ""
    except Exception:
        return ""

@flow
def perpl_t5g():
    hits = 0
    for root in ROOTS:
        for dp, dn, fns in os.walk(root):
            for fn in fns:
                if not fn.endswith((".py", ".js", ".cmd", ".ps1", ".json", ".txt")):
                    continue
                fp = os.path.join(dp, fn)
                try:
                    if os.path.getsize(fp) > 300000:
                        continue
                    with open(fp, "r", encoding="utf-8", errors="replace") as f:
                        for j, ln in enumerate(f.read().splitlines()):
                            if NEEDLE in ln:
                                hits += 1
                                if hits <= 6:
                                    print("H " + fn[:20] + ":" + str(j + 1) + " " + json.dumps(ln.strip()[:60], ensure_ascii=True))
                except Exception:
                    continue
    print("HN " + str(hits))
    txt = run(["netstat", "-ano", "-p", "TCP"])
    seen = {}
    for ln in txt.splitlines():
        if "LISTENING" not in ln:
            continue
        parts = ln.split()
        if len(parts) < 5:
            continue
        seen[parts[4]] = parts[1].split(":")[-1]
    print("LN " + str(len(seen)))
    n = 0
    for pid, port in seen.items():
        tl = run(["tasklist", "/fi", "PID eq " + pid, "/fo", "CSV", "/nh"], 20)
        nm = tl.split(",")[0].strip('"') if tl else "?"
        if "python" in nm.lower() or "node" in nm.lower():
            n += 1
            if n <= 8:
                print("L " + port + " pid" + pid + " " + nm[:18])

if __name__ == "__main__":
    perpl_t5g()
