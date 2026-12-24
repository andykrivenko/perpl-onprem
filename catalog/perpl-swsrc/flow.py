from prefect import flow
B = chr(92)

def san(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)

@flow(name="perpl-swsrc")
def perpl_swsrc():
    p = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "operator-engine-switch.ps1"
    with open(p, "r", encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    print("TOTAL " + str(len(lines)))
    for i, l in enumerate(lines, 1):
        t = san(l.rstrip())[:150]
        print(str(i) + "|" + t)

if __name__ == "__main__":
    perpl_swsrc()
