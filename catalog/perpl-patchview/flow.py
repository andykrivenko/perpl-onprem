import os
from prefect import flow
B = chr(92)
F = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "operator-engine-switch.ps1"

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-patchview")
def perpl_patchview():
    t = open(F, "r", encoding="utf-8", errors="replace").read()
    lines = t.split(chr(10))
    print("TOTAL " + str(len(lines)))
    for i, l in enumerate(lines):
        if "GateVault" in l or "gate G1" in l:
            print("AT" + str(i + 1) + "|" + san(l)[:120])
    for i in range(52, 76):
        if i < len(lines):
            print("R" + str(i + 1) + "|" + san(lines[i])[:110])

if __name__ == "__main__":
    perpl_patchview()
