import os
from prefect import flow
B = chr(92)
LG = "C:" + B + "Perpl_onprem" + B + "logs" + B + "as-api.out.log"
CF = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "as-cred.tmp"

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-apilog2")
def perpl_apilog2():
    sz = os.path.getsize(LG)
    with open(LG, "rb") as fh:
        fh.seek(max(0, sz - 60000))
        t = fh.read().decode("utf-8", "replace")
    rows = [x for x in t.split(chr(10)) if "login" in x.lower()]
    for l in rows[-10:]:
        print("A|" + san(l)[:200])
    if os.path.exists(CF):
        try:
            with open(CF, "r+b") as fh:
                n = len(fh.read())
                fh.seek(0)
                fh.write(b"0" * n)
                fh.flush()
        except Exception:
            pass
        try:
            os.remove(CF)
        except Exception:
            pass
    print("WIPE deleted=" + str(not os.path.exists(CF)))

if __name__ == "__main__":
    perpl_apilog2()
