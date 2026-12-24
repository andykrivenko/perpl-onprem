import sys
import json
import os
from prefect import flow

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

B = chr(92)
P = "C:" + B + "Perpl_onprem" + B + "docs" + B + "perpl-plan-dovodki-laptop2.md"
R = "C:" + B + "Perpl_onprem" + B + "docs" + B + "perpl-docs-registry.json"

@flow(name="perpl-debts")
def perpl_debts():
    with open(P, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    for i in range(636, 675):
        if i < len(lines):
            print("D" + str(i + 1) + " " + lines[i][:200])
    print("REG exists=" + str(os.path.exists(R)))
    if os.path.exists(R):
        print("REG size=" + str(os.path.getsize(R)))
        with open(R, "r", encoding="utf-8", errors="replace") as f:
            obj = json.load(f)
        if isinstance(obj, dict):
            print("REG keys=" + ",".join(list(obj.keys())[:10]))
            docs = obj.get("documents") or obj.get("docs") or []
        else:
            docs = obj
        print("REG count=" + str(len(docs)))
        if docs:
            print("REG sample=" + json.dumps(docs[0], ensure_ascii=False)[:400])

if __name__ == "__main__":
    perpl_debts()
