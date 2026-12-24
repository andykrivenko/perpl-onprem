import sys
import json
import os
from prefect import flow

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

B = chr(92)
R = "C:" + B + "Perpl_onprem" + B + "docs" + B + "perpl-docs-registry.json"

@flow(name="perpl-reg")
def perpl_reg():
    with open(R, "r", encoding="utf-8", errors="replace") as f:
        obj = json.load(f)
    print("TOP " + str(type(obj).__name__))
    if isinstance(obj, dict):
        print("KEYS " + ",".join(list(obj.keys())[:12]))
        for k in list(obj.keys())[:12]:
            v = obj[k]
            if isinstance(v, list):
                print("LIST " + k + " len=" + str(len(v)))
                if v:
                    print("SAMPLE " + json.dumps(v[0], ensure_ascii=False)[:300])
            else:
                print("VAL " + k + " = " + str(v)[:100])

if __name__ == "__main__":
    perpl_reg()
