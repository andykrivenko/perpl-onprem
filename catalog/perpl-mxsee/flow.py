import json
from prefect import flow

MX = "C:/Perpl_onprem/docs/perpl-matrica-zavisimostei-sluzhb.md"

@flow
def perpl_mxsee():
    with open(MX, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    print("LINES " + str(len(lines)))
    for i, l in enumerate(lines, 1):
        if l.startswith("#") or l.startswith("1а"):
            print("H " + str(i) + " " + json.dumps(l, ensure_ascii=True))
    for i, l in enumerate(lines[-6:], len(lines) - 5):
        print("T " + str(i) + " " + json.dumps(l, ensure_ascii=True))

if __name__ == "__main__":
    perpl_mxsee()
