import sys
from prefect import flow

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

B = chr(92)
C = "C:" + B + "Perpl_onprem" + B + "docs" + B + "perpl-docs-changelog.md"

@flow(name="perpl-chghead")
def perpl_chghead():
    with open(C, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    print("TOTAL " + str(len(lines)))
    for i, l in enumerate(lines[:10], 1):
        print("C" + str(i) + " " + l[:150])

if __name__ == "__main__":
    perpl_chghead()
