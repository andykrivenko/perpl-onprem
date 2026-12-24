import json
from prefect import flow

MAP = "C:/Perpl_onprem/docs/perpl-karta-rabot.md"

@flow
def perpl_mapsee():
    with open(MAP, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    print("LINES " + str(len(lines)))
    for i, l in enumerate(lines, 1):
        if "D09" in l or "ерсия" in l:
            print("HIT " + str(i) + " " + json.dumps(l, ensure_ascii=True))

if __name__ == "__main__":
    perpl_mapsee()
