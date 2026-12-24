import sys
import json
from prefect import flow

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

B = chr(92)
R = "C:" + B + "Perpl_onprem" + B + "docs" + B + "perpl-docs-registry.json"
C = "C:" + B + "Perpl_onprem" + B + "docs" + B + "perpl-docs-changelog.md"

@flow(name="perpl-reglist")
def perpl_reglist():
    with open(R, "r", encoding="utf-8", errors="replace") as f:
        obj = json.load(f)
    for d in obj.get("documents", []):
        print("D " + str(d.get("id")) + " | " + str(d.get("version")) + " | " + str(d.get("title"))[:70] + " | rev=" + str(d.get("revised")))
    print("CHANGELOG tail:")
    with open(C, "r", encoding="utf-8", errors="replace") as f:
        lines = [l.rstrip() for l in f if l.strip()]
    for l in lines[-6:]:
        print("C " + l[:170])

if __name__ == "__main__":
    perpl_reglist()
