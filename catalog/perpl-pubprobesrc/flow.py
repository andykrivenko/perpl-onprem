import json
from prefect import flow

SRC = "C:/Perpl_onprem/catalog/perpl-public-probe/flow.py"

@flow
def perpl_pubprobesrc():
    with open(SRC, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    print("LINES " + str(len(lines)))
    for i, ln in enumerate(lines, 1):
        print("P" + str(i) + " " + json.dumps(ln, ensure_ascii=True))

if __name__ == "__main__":
    perpl_pubprobesrc()
