import json
from prefect import flow

KARTA = "C:/Perpl_onprem/docs/perpl-karta-rabot.md"

@flow
def perpl_kscan2():
    with open(KARTA, "r", encoding="utf-8") as f:
        k = f.read().splitlines()
    for n in (38, 44):
        print("F" + str(n) + " " + json.dumps(k[n - 1], ensure_ascii=True))
    for i in range(47, 62):
        if i < len(k):
            print("K" + str(i + 1) + " " + json.dumps(k[i][:58], ensure_ascii=True))

if __name__ == "__main__":
    perpl_kscan2()
