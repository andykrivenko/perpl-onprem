import json
import os
from prefect import flow

DOCS = "C:/Perpl_onprem/docs"
KEY = "".join(chr(c) for c in [1082, 1083, 1102, 1095])

@flow
def perpl_key8scan2():
    n = 0
    for name in sorted(os.listdir(DOCS)):
        p = DOCS + "/" + name
        if not os.path.isfile(p) or not name.endswith(".md"):
            continue
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except Exception:
            continue
        for i, ln in enumerate(lines, 1):
            low = ln.lower()
            if "erplexity" in low and KEY in low:
                n += 1
                if n <= 40:
                    print("H " + name + ":" + str(i) + " " + json.dumps(ln.strip(), ensure_ascii=True)[:520])
            elif "d08" in low:
                print("D " + name + ":" + str(i) + " " + json.dumps(ln.strip(), ensure_ascii=True)[:520])
    print("TOTALHITS " + str(n))

if __name__ == "__main__":
    perpl_key8scan2()
