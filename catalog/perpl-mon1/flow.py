import json
import os
from prefect import flow

ERR = "C:/Perpl_onprem/logs/nssm-limit.err.log"
J = "C:/Perpl_onprem/state/limitguard.jsonl"
DOC = "C:/Perpl_onprem/docs/perpl-plaginy-dokumenty-tokeny.md"

@flow
def perpl_mon1():
    if os.path.exists(ERR):
        print("ERRLOG " + str(os.path.getsize(ERR)))
    else:
        print("ERRLOG missing")
    if os.path.exists(J):
        with open(J, "r", encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
        print("JN " + str(len(lines)))
        bad = 0
        for ln in lines:
            if "upstream_error" in ln:
                bad += 1
        print("UPERR " + str(bad))
        if lines:
            print("LAST " + json.dumps(lines[-1][:150], ensure_ascii=True))
    with open(DOC, "r", encoding="utf-8") as f:
        d = f.read().splitlines()
    for n in (23, 38, 49, 51):
        if n <= len(d):
            print("D" + str(n) + " " + json.dumps(d[n - 1][:78], ensure_ascii=True))

if __name__ == "__main__":
    perpl_mon1()
