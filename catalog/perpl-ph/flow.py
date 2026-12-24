import json
from prefect import flow

PLAN = "C:/Perpl_onprem/docs/perpl-plan-dovodki-laptop2.md"

@flow
def perpl_ph():
    with open(PLAN, "r", encoding="utf-8") as f:
        p = f.read().splitlines()
    for i, ln in enumerate(p):
        if ln.startswith("## ") and not ln.startswith("### "):
            print("H " + str(i + 1) + " " + json.dumps(ln[:52], ensure_ascii=True))

if __name__ == "__main__":
    perpl_ph()
