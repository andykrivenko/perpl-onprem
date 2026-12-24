import os
from prefect import flow
B = chr(92)
LG = "C:" + B + "Perpl_onprem" + B + "logs" + B + "as-api.out.log"

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-apilog")
def perpl_apilog():
    sz = os.path.getsize(LG)
    with open(LG, "rb") as fh:
        fh.seek(max(0, sz - 400000))
        t = fh.read().decode("utf-8", "replace")
    rows = t.split(chr(10))
    keep = []
    for l in rows:
        low = l.lower()
        if ("login" in low) or ("401" in low) or ("credential" in low) or ("auth" in low):
            keep.append(l)
    print("MATCH " + str(len(keep)) + " size=" + str(sz))
    for l in keep[-14:]:
        print("A|" + san(l)[:180])

if __name__ == "__main__":
    perpl_apilog()
