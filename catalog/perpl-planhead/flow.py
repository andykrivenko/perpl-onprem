from prefect import flow
B = chr(92)
P = "C:" + B + "Perpl_onprem" + B + "docs" + B + "perpl-plan-dovodki-laptop2.md"

def san(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)

@flow(name="perpl-planhead")
def perpl_planhead():
    with open(P, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    print("TOTAL " + str(len(lines)))
    for i, l in enumerate(lines, 1):
        s = l.strip()
        if s.startswith("#"):
            print("H" + str(i) + " " + san(s)[:120])

if __name__ == "__main__":
    perpl_planhead()
