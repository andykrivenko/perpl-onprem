import json
import os
from prefect import flow

DIR = "C:/Perpl_onprem/docs"
K1 = "\u043a\u043b\u044e\u0447"
K2 = "API"

@flow
def perpl_sweep1():
    hits = 0
    for name in sorted(os.listdir(DIR)):
        if not name.endswith(".md"):
            continue
        p = os.path.join(DIR, name)
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except Exception:
            continue
        for i, ln in enumerate(lines):
            if "7.3" in ln and (K1 in ln or K2 in ln):
                hits += 1
                if hits <= 8:
                    print("S " + name + ":" + str(i + 1) + " " + json.dumps(ln[:88], ensure_ascii=True))
    print("HITS " + str(hits))

if __name__ == "__main__":
    perpl_sweep1()
