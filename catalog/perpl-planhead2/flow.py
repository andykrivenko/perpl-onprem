import sys
from prefect import flow

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

B = chr(92)
P = "C:" + B + "Perpl_onprem" + B + "docs" + B + "perpl-plan-dovodki-laptop2.md"

@flow(name="perpl-planhead2")
def perpl_planhead2():
    with open(P, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    for i, l in enumerate(lines, 1):
        s = l.strip()
        if s.startswith("#"):
            print("H" + str(i) + " " + s[:120])

if __name__ == "__main__":
    perpl_planhead2()
