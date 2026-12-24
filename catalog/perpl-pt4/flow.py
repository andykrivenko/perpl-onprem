import json
from prefect import flow

PLAN = "C:/Perpl_onprem/docs/perpl-plan-dovodki-laptop2.md"
T4 = "\u0417\u0430\u0434\u0430\u0447\u0430 4"

@flow
def perpl_pt4():
    with open(PLAN, "r", encoding="utf-8") as f:
        p = f.read().splitlines()
    c = 0
    for i, ln in enumerate(p):
        if T4 in ln and c < 5:
            print("T4 " + str(i + 1) + " " + json.dumps(ln[:70], ensure_ascii=True))
            c += 1
    c = 0
    for i, ln in enumerate(p):
        if ln.startswith("#### ") and c < 6:
            print("H4 " + str(i + 1) + " " + json.dumps(ln[:50], ensure_ascii=True))
            c += 1
    print("N " + str(len(p)))

if __name__ == "__main__":
    perpl_pt4()
