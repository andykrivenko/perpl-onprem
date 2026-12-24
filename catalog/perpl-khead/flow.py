import json
from prefect import flow

KARTA = "C:/Perpl_onprem/docs/perpl-karta-rabot.md"

@flow
def perpl_khead():
    with open(KARTA, "r", encoding="utf-8") as f:
        k = f.read().splitlines()
    for i, ln in enumerate(k):
        if ln.startswith("#"):
            print("H" + str(i + 1) + " " + json.dumps(ln[:60], ensure_ascii=True))
    print("N " + str(len(k)))

if __name__ == "__main__":
    perpl_khead()
