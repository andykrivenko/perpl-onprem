import hashlib
import json
import os
from prefect import flow

B = chr(92)
BASE = "C:" + B + "Perpl_onprem" + B + "docs"
DOC = BASE + B + "perpl-karta-rabot.md"
REG = BASE + B + "perpl-docs-registry.json"
CHG = BASE + B + "perpl-docs-changelog.md"

@flow(name="perpl-kartachk")
def perpl_kartachk():
    print("DOC exists=" + str(os.path.exists(DOC)))
    if os.path.exists(DOC):
        with open(DOC, "rb") as f:
            b = f.read()
        print("DOC size=" + str(len(b)) + " sha=" + hashlib.sha256(b).hexdigest()[:16])
        with open(DOC, "r", encoding="utf-8", errors="replace") as f:
            t = f.read()
        print("DOC lines=" + str(len(t.splitlines())) + " hasD20=" + str("D20" in t) + " hasL7=" + str("L7 /" in t))
    with open(REG, "r", encoding="utf-8") as f:
        reg = json.load(f)
    print("REG ver=" + str(reg.get("registry_version")) + " gen=" + str(reg.get("generated")) + " docs=" + str(len(reg.get("documents", []))))
    ids = [d.get("id") for d in reg.get("documents", [])]
    print("REG has_karta=" + str("perpl-karta-rabot" in ids))
    with open(CHG, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    print("CHG lines=" + str(len(lines)))
    for l in lines[:8]:
        print("C " + l[:120])

if __name__ == "__main__":
    perpl_kartachk()
