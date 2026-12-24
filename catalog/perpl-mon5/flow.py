import datetime
import json
import os
from prefect import flow

HB = "C:/Perpl_onprem/state/ops/session-heartbeat.txt"
ERR = "C:/Perpl_onprem/logs/nssm-limit.err.log"
J = "C:/Perpl_onprem/state/limitguard.jsonl"
NL = chr(10)

@flow
def perpl_mon5():
    now = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    body = now + " working" + NL + "auto_prev=" + now + NL + "agent=" + now + " status=working note=task6-package-done-5.1-read" + NL
    with open(HB, "w", encoding="utf-8", newline="") as f:
        f.write(body)
    print("HB " + now)
    print("ERR " + str(os.path.getsize(ERR) if os.path.exists(ERR) else -1))
    with open(J, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    print("JN " + str(len(lines)))
    try:
        last = json.loads(lines[-1])
        print("LAST " + str(last.get("ts")) + " " + str(last.get("decision")) + " " + str(last.get("result")))
    except Exception:
        print("LAST fail")

if __name__ == "__main__":
    perpl_mon5()
