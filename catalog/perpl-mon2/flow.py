import json
from prefect import flow

J = "C:/Perpl_onprem/state/limitguard.jsonl"

@flow
def perpl_mon2():
    with open(J, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    c = 0
    for ln in lines:
        if "upstream_error" not in ln:
            continue
        c += 1
        try:
            o = json.loads(ln)
            s = str(o.get("ts", "")) + " | " + str(o.get("who", ""))[:24] + " | " + str(o.get("decision", "")) + " | " + str(o.get("result", ""))[:16] + " | " + str(o.get("object", ""))[:28]
        except Exception:
            s = ln[:90]
        print("U" + str(c) + " " + json.dumps(s, ensure_ascii=True))

if __name__ == "__main__":
    perpl_mon2()
