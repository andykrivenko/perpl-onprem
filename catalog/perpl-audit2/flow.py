import os, time
from prefect import flow
B = chr(92)
AUD = "C:" + B + "Users" + B + "pplx_svc" + B + "AppData" + B + "Local" + B + "keychain-auth" + B + "audit.log"
DOT = "C:" + B + "Perpl_onprem" + B + ".env"

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-audit2")
def perpl_audit2():
    sz = os.path.getsize(AUD)
    with open(AUD, "rb") as fh:
        fh.seek(max(0, sz - 300000))
        t = fh.read().decode("utf-8", "replace")
    rows = [x for x in t.split(chr(10)) if x.strip()]
    acc = sum(1 for r in rows if '"accepted"' in r.lower())
    gr = sum(1 for r in rows if '"granted"' in r.lower())
    rej = sum(1 for r in rows if '"denied"' in r.lower())
    print("AUDIT size=" + str(sz) + " accepted=" + str(acc) + " granted=" + str(gr) + " denied=" + str(rej))
    tail = [r for r in rows if ('"accepted"' in r.lower()) or ('"granted"' in r.lower())][-4:]
    for r in tail:
        print("A|" + san(r)[:200])
    if os.path.exists(DOT):
        st = os.stat(DOT)
        print("DOTENV present size=" + str(st.st_size) + " mtime=" + time.strftime("%m-%d %H:%M:%S", time.gmtime(st.st_mtime)) + "Z")
    else:
        print("DOTENV absent")

if __name__ == "__main__":
    perpl_audit2()
