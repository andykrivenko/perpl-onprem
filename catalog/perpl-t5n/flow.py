import os
from prefect import flow

D = "C:/Users/Laptop_2/.config/opencode"

@flow
def perpl_t5n():
    if not os.path.isdir(D):
        print("NODIR")
    else:
        for fn in sorted(os.listdir(D))[:12]:
            print("F " + fn[:40])
        p = os.path.join(D, "opencode.json")
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                for i, ln in enumerate(f.read().splitlines()):
                    low = ln.lower()
                    if "url" in low or "base" in low or "8100" in ln or "8000" in ln or "provider" in low:
                        print("J " + str(i + 1) + " " + ln.strip()[:64].encode("ascii", "replace").decode("ascii"))

if __name__ == "__main__":
    perpl_t5n()
