import os
from prefect import flow

SMALL = ["C:/Perpl_onprem/config", "C:/Perpl_onprem/bootstrap", "C:/Perpl_onprem/installer",
         "C:/Perpl_onprem/server", "C:/Perpl_onprem/roles", "C:/Perpl_onprem/instructions",
         "C:/Perpl_onprem/manifests", "C:/Perpl_onprem/plans", "C:/Perpl_onprem/build"]
NEEDLE = "8000"

@flow
def perpl_t51i():
    hits = 0
    for d in SMALL:
        if not os.path.isdir(d):
            continue
        for fn in os.listdir(d):
            p = os.path.join(d, fn)
            if not os.path.isfile(p) or os.path.getsize(p) > 300000:
                continue
            try:
                with open(p, "r", encoding="utf-8", errors="replace") as f:
                    for i, ln in enumerate(f.read().splitlines()):
                        if NEEDLE in ln:
                            hits += 1
                            if hits <= 6:
                                print("G " + fn[:18] + ":" + str(i + 1) + " " + ln.strip()[:52].encode("ascii", "replace").decode("ascii"))
            except Exception:
                continue
    print("HN " + str(hits))
    n = 0
    for d in ("C:/Perpl_onprem/catalog", "C:/Perpl_onprem/state/ops"):
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if "repolist" in fn.lower():
                n += 1
                if n <= 6:
                    p = os.path.join(d, fn)
                    print("R " + fn[:30] + " " + str(os.path.getsize(p) if os.path.isfile(p) else -1))
    print("RN " + str(n))

if __name__ == "__main__":
    perpl_t51i()
