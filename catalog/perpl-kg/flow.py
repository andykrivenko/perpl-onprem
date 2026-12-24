import json
from prefect import flow

KARTA = "C:/Perpl_onprem/docs/perpl-karta-rabot.md"

@flow
def perpl_kg():
    with open(KARTA, "r", encoding="utf-8") as f:
        k = f.read().splitlines()
    for i in range(84, 96):
        if i < len(k):
            print("K" + str(i + 1) + " " + json.dumps(k[i][:118], ensure_ascii=True))

if __name__ == "__main__":
    perpl_kg()
