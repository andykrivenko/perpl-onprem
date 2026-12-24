import os
from prefect import flow

LOG = r"C:\Perpl_onprem\logs\opencode.log"
NEEDLES = ("model", "config", "deepseek", "error", "listen")


@flow(name="perpl-logpeek")
def main() -> None:
    print("SIZE " + str(os.path.getsize(LOG)))
    with open(LOG, "r", encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()
    print("LINES " + str(len(lines)))
    print("== HITS")
    for num, line in enumerate(lines, 1):
        low = line.lower()
        if any(n in low for n in NEEDLES):
            print(str(num) + ": " + line[:400])
    print("== TAIL")
    for line in lines[-25:]:
        print("  " + line[:400])
    print("DONE")


main()
