import json
from prefect import flow

CHG = "C:/Perpl_onprem/docs/perpl-docs-changelog.md"
KARTA = "C:/Perpl_onprem/docs/perpl-karta-rabot.md"
PLAN = "C:/Perpl_onprem/docs/perpl-plan-dovodki-laptop2.md"

@flow
def perpl_scan9():
    with open(CHG, "r", encoding="utf-8") as f:
        cl = f.read().splitlines()
    print("CHGN " + str(len(cl)))
    for i in range(0, min(10, len(cl))):
        print("CHG " + str(i + 1) + " " + json.dumps(cl[i][:130], ensure_ascii=True))
    with open(KARTA, "r", encoding="utf-8") as f:
        k = f.read().splitlines()
    print("KN " + str(len(k)))
    for i in range(0, min(58, len(k))):
        print("K " + str(i + 1) + " " + json.dumps(k[i][:140], ensure_ascii=True))
    with open(PLAN, "r", encoding="utf-8") as f:
        p = f.read().splitlines()
    c = 0
    for i, ln in enumerate(p):
        if "7.1" in ln and c < 10:
            print("P71 " + str(i + 1) + " " + json.dumps(ln[:140], ensure_ascii=True))
            c += 1
    c = 0
    for i, ln in enumerate(p):
        if "\u0417\u0430\u0434\u0430\u0447\u0430 4" in ln and c < 6:
            print("PT4 " + str(i + 1) + " " + json.dumps(ln[:140], ensure_ascii=True))
            c += 1

if __name__ == "__main__":
    perpl_scan9()
