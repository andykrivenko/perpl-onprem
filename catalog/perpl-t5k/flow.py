import json
import os
import subprocess
from prefect import flow

def run(a, t=20):
    try:
        r = subprocess.run(a, capture_output=True, text=True, timeout=t, errors="replace")
        return r.stdout or ""
    except Exception:
        return ""

DIRS = ["C:/Users/Laptop_2/.config/opencode", "C:/Perpl_onprem/state/engine-env", "C:/Perpl_onprem/state"]
NEEDLE = "8000"

@flow
def perpl_t5k():
    out = run(["wmic", "process", "where", "ProcessId=17268", "get", "CommandLine"], 25)
    line = " ".join(out.split())
    print("CL " + json.dumps(line[:130], ensure_ascii=True))
    hits = 0
    for d in DIRS:
        if not os.path.isdir(d):
            continue
        for dp, dn, fns in os.walk(d):
            for fn in fns:
                if not fn.endswith((".json", ".jsonc", ".env", ".txt", ".cmd", ".ps1", ".yaml", ".yml")):
                    continue
                fp = os.path.join(dp, fn)
                try:
                    if os.path.getsize(fp) > 200000:
                        continue
                    with open(fp, "r", encoding="utf-8", errors="replace") as f:
                        for j, ln in enumerate(f.read().splitlines()):
                            if NEEDLE in ln:
                                hits += 1
                                if hits <= 6:
                                    print("G " + fn[:18] + ":" + str(j + 1) + " " + json.dumps(ln.strip()[:52], ensure_ascii=True))
                except Exception:
                    continue
    print("GN " + str(hits))

if __name__ == "__main__":
    perpl_t5k()
