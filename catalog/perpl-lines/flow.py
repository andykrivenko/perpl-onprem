from prefect import flow
B = chr(92)
P = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "operator-engine-switch.ps1"

def san(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)

@flow(name="perpl-lines")
def perpl_lines():
    with open(P, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    for i in range(58, 92):
        if i < len(lines):
            print(str(i + 1) + "|" + san(lines[i])[:160])

if __name__ == "__main__":
    perpl_lines()
