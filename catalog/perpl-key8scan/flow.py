import json
import os
from prefect import flow

DOCS = "C:/Perpl_onprem/docs"
PAT = "PERPLEXITY_API_KEY"

@flow
def perpl_key8scan():
    hits = 0
    for name in sorted(os.listdir(DOCS)):
        p = DOCS + "/" + name
        if not os.path.isfile(p) or not (name.endswith(".md") or name.endswith(".json")):
            continue
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except Exception:
            continue
        for i, ln in enumerate(lines, 1):
            if PAT in ln:
                hits += 1
                print("H " + name + ":" + str(i) + " " + json.dumps(ln.strip(), ensure_ascii=True)[:600])
    print("TOTALHITS " + str(hits))

if __name__ == "__main__":
    perpl_key8scan()
