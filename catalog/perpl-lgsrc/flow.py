import json
from prefect import flow

BASE = "C:/Perpl_onprem/state/params/baseline.json"
SRC = "C:/Perpl_onprem/tools/mcp-limit.js"

@flow
def perpl_lgsrc():
    with open(BASE, "r", encoding="utf-8") as f:
        d = json.load(f)
    lg = d.get("limitguard", {})
    for k in ["requests_per_minute", "burst", "call_bytes", "concurrent", "mode"]:
        print("BASE " + k + " = " + json.dumps(lg.get(k), ensure_ascii=True))
    print("BASEVER " + str(d.get("version")))
    with open(SRC, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    print("LINES " + str(len(lines)))
    for i, ln in enumerate(lines, 1):
        print("L" + str(i) + " " + json.dumps(ln, ensure_ascii=True))

if __name__ == "__main__":
    perpl_lgsrc()
