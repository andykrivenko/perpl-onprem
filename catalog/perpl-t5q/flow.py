import os
from prefect import flow

D = "C:/Perpl_onprem/state/engine-env"

@flow
def perpl_t5q():
    if not os.path.isdir(D):
        print("NODIR")
        return
    fns = sorted(os.listdir(D))[:10]
    print("N " + str(len(os.listdir(D))))
    for fn in fns:
        print("F " + fn[:34])
    for fn in os.listdir(D):
        fp = os.path.join(D, fn)
        if not os.path.isfile(fp) or os.path.getsize(fp) > 100000:
            continue
        try:
            with open(fp, "r", encoding="utf-8", errors="replace") as f:
                for i, ln in enumerate(f.read().splitlines()):
                    if "8000" in ln or "v1" in ln.lower():
                        print("G " + fn[:16] + " " + ln.strip()[:52].encode("ascii", "replace").decode("ascii"))
                        break
        except Exception:
            continue

if __name__ == "__main__":
    perpl_t5q()
