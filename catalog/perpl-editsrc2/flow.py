from prefect import flow
B = chr(92)
P = "C:" + B + "Perpl_onprem" + B + "catalog" + B + "perpl-params-edit" + B + "flow.py"

def san(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)

@flow(name="perpl-editsrc2")
def perpl_editsrc2():
    with open(P, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    print("TOTAL " + str(len(lines)))
    for i, l in enumerate(lines, 1):
        if i >= 45:
            print(str(i) + "|" + san(l)[:150])

if __name__ == "__main__":
    perpl_editsrc2()
