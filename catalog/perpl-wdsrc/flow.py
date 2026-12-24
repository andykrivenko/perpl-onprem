from prefect import flow
B = chr(92)
P = "C:" + B + "Perpl_onprem" + B + "tools" + B + "watchdog-engine.ps1"
KW = ["param", "differ", "SNAPSHOT", "snapshot", "exit", "RC", "rc ", "state=", "act", "prev", "hash", "Compare"]

def san(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)

@flow(name="perpl-wdsrc")
def perpl_wdsrc():
    with open(P, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    print("TOTAL " + str(len(lines)))
    for i, l in enumerate(lines, 1):
        if i <= 14 or any(k in l for k in KW):
            print(str(i) + "|" + san(l)[:170])

if __name__ == "__main__":
    perpl_wdsrc()
