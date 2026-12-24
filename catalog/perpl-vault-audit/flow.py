import os, json
from prefect import flow
B = chr(92)
AUD = "C:" + B + "Users" + B + "pplx_svc" + B + "AppData" + B + "Local" + B + "keychain-auth" + B + "audit.log"

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-vault-audit")
def perpl_vault_audit():
    if not os.path.exists(AUD):
        print("RESULT no-audit")
        return "no"
    sz = os.path.getsize(AUD)
    with open(AUD, "rb") as fh:
        fh.seek(max(0, sz - 200000))
        t = fh.read().decode("utf-8", "replace")
    rows = [x for x in t.split(chr(10)) if x.strip()]
    acc = 0
    gr = 0
    keep = []
    for r in rows:
        low = r.lower()
        if '"accepted"' in low:
            acc += 1
        if '"granted"' in low:
            gr += 1
        if ("accepted" in low) or ("granted" in low):
            keep.append(r)
    print("AUDIT size=" + str(sz) + " rows=" + str(len(rows)) + " accepted=" + str(acc) + " granted=" + str(gr))
    for r in keep[-6:]:
        try:
            d = json.loads(r)
            brief = str(d.get("ts", "")) + " " + str(d.get("action", d.get("event", ""))) + " " + str(d.get("result", "")) + " " + str(d.get("binary", ""))[:40]
        except Exception:
            brief = r
        print("A|" + san(brief)[:170])

if __name__ == "__main__":
    perpl_vault_audit()
