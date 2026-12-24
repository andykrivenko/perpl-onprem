import json
from prefect import flow

KARTA = "C:/Perpl_onprem/docs/perpl-karta-rabot.md"

@flow
def perpl_kscan():
    with open(KARTA, "r", encoding="utf-8") as f:
        k = f.read().splitlines()
    print("N " + str(len(k)))
    for i in range(27, 47):
        if i < len(k):
            print("K" + str(i + 1) + " " + json.dumps(k[i][:62], ensure_ascii=True))

if __name__ == "__main__":
    perpl_kscan()
