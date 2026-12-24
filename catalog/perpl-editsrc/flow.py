import os
from prefect import flow
B = chr(92)

def san(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)

@flow(name="perpl-editsrc")
def perpl_editsrc():
    p = "C:" + B + "Perpl_onprem" + B + "catalog" + B + "perpl-params-edit" + B + "flow.py"
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            for i, l in enumerate(f.read().splitlines()[:45], 1):
                print("E" + str(i) + "|" + san(l)[:150])
    except Exception as e:
        print("E ERR " + type(e).__name__)
    d = "C:" + B + "Perpl_onprem" + B + "docs"
    try:
        for f in sorted(os.listdir(d)):
            lf = f.lower()
            if "param" in lf or "invent" in lf or "baseline" in lf:
                print("DOC " + san(f)[:110] + " size=" + str(os.path.getsize(d + B + f)))
    except Exception as e:
        print("DOC ERR " + type(e).__name__)

if __name__ == "__main__":
    perpl_editsrc()
