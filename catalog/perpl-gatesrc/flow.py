from prefect import flow
B = chr(92)
P = "C:" + B + "Perpl_onprem" + B + "catalog" + B + "perpl-vault-gate" + B + "flow.py"

def san(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)

@flow(name="perpl-gatesrc")
def perpl_gatesrc():
    with open(P, "r", encoding="utf-8", errors="replace") as f:
        for i, l in enumerate(f.read().splitlines(), 1):
            print(str(i) + "|" + san(l)[:170])

if __name__ == "__main__":
    perpl_gatesrc()
