import os
from prefect import flow

LOG = "C:/Perpl_onprem/logs/as-api.out.log"
DIRS = ["C:/Users/Laptop_2/.config/opencode", "C:/Perpl_onprem/state/engine-env", "C:/Perpl_onprem/state"]
NEEDLE = "8000"

@flow
def perpl_t5m():
    with open(LOG, "r", encoding="utf-8", errors="replace") as f:
        for ln in f.read().splitlines():
            if "running on" in ln.lower():
                print("BAN " + ln.strip()[:70].encode("ascii", "replace").decode("ascii"))
                break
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
                                if hits <= 5:
                                    print("G " + fn[:16] + " " + ln.strip()[:56].encode("ascii", "replace").decode("ascii"))
                except Exception:
                    continue
    print("GN " + str(hits))

if __name__ == "__main__":
    perpl_t5m()
