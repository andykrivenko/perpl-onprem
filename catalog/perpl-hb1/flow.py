import datetime
import hashlib
import json
import os
from prefect import flow

HB = "C:/Perpl_onprem/state/ops/session-heartbeat.txt"
REG = "C:/Perpl_onprem/docs/perpl-docs-registry.json"
NL = chr(10)

def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest().upper()

@flow
def perpl_hb1():
    now = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    body = now + " working" + NL + "auto_prev=" + now + NL + "agent=" + now + " status=working note=task8-docs-done-7.1-recorded" + NL
    with open(HB, "w", encoding="utf-8", newline="") as f:
        f.write(body)
    print("HB " + now)
    with open(REG, "r", encoding="utf-8") as f:
        reg = json.load(f)
    docs = reg.get("documents")
    items = docs if isinstance(docs, list) else list((docs or {}).values())
    bad = 0
    chk = 0
    for doc in items:
        if not isinstance(doc, dict):
            continue
        p = "C:/Perpl_onprem/docs/" + str(doc.get("file", ""))
        if not os.path.exists(p):
            continue
        chk += 1
        if doc.get("size") != os.path.getsize(p) or str(doc.get("sha256", "")).upper() != sha(p):
            bad += 1
            if bad <= 4:
                print("MISMATCH " + str(doc.get("file")))
    print("REGCONF checked=" + str(chk) + " bad=" + str(bad))
    print("RV " + str(reg.get("registry_version")))

if __name__ == "__main__":
    perpl_hb1()
