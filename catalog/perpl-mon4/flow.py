import json
import os
from prefect import flow

ERR = "C:/Perpl_onprem/logs/nssm-limit.err.log"
OUTF = "C:/Perpl_onprem/logs/nssm-limit.out.log"
J = "C:/Perpl_onprem/state/limitguard.jsonl"

@flow
def perpl_mon4():
    print("ERR " + str(os.path.getsize(ERR) if os.path.exists(ERR) else -1))
    if os.path.exists(OUTF):
        with open(OUTF, "r", encoding="utf-8", errors="replace") as f:
            o = f.read().splitlines()
        tail = o[-1][:90] if o else ""
        print("OUTTAIL " + json.dumps(tail, ensure_ascii=True))
    with open(J, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    print("JN " + str(len(lines)))
    try:
        last = json.loads(lines[-1])
        print("LASTTS " + str(last.get("ts")) + " " + str(last.get("who"))[:18] + " " + str(last.get("decision")))
    except Exception:
        print("LASTTS parse-fail")

if __name__ == "__main__":
    perpl_mon4()
