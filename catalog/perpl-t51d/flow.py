import os
from prefect import flow

P = "C:/Perpl_onprem/bin/start-opencode.cmd"

@flow
def perpl_t51d():
    print("SZ " + str(os.path.getsize(P)))
    with open(P, "r", encoding="utf-8", errors="replace") as f:
        ls = f.read().splitlines()
    print("N " + str(len(ls)))
    n = 0
    for i, ln in enumerate(ls):
        low = ln.lower()
        if "8000" in ln or "base" in low or "url" in low or "model" in low or "config" in low:
            n += 1
            if n <= 12:
                print("G " + str(i + 1) + " " + ln.strip()[:62].encode("ascii", "replace").decode("ascii"))

if __name__ == "__main__":
    perpl_t51d()
