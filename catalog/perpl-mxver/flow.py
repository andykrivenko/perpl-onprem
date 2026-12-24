import json
from prefect import flow

MX = "C:/Perpl_onprem/docs/perpl-matrica-zavisimostei-sluzhb.md"

@flow
def perpl_mxver():
    with open(MX, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    for i, l in enumerate(lines, 1):
        if "ерсия" in l or l.startswith("## 1") or "mcp-proxy" in l:
            print("K " + str(i) + " " + json.dumps(l, ensure_ascii=True))

if __name__ == "__main__":
    perpl_mxver()
