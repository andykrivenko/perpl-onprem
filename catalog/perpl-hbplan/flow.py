import datetime
import shutil
import time
from prefect import flow

B = chr(92)
HB = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "session-heartbeat.txt"
PL = "C:" + B + "Perpl_onprem" + B + "docs" + B + "perpl-plan-dovodki-laptop2.md"

@flow(name="perpl-hbplan")
def perpl_hbplan():
    with open(HB, "r", encoding="utf-8", errors="replace") as f:
        old = f.read().strip()
    print("HB_OLD " + old[:200])
    ts = time.strftime("%Y%m%d-%H%M%S")
    shutil.copy2(HB, HB + ".bak-" + ts)
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    parts = old.split(" ", 1)
    rest = parts[1] if len(parts) > 1 else "status=working"
    new = now + " " + rest
    with open(HB, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(new + chr(10))
    with open(HB, "r", encoding="utf-8") as f:
        chk = f.read().strip()
    print("HB_NEW " + chk[:200])
    print("HB_STAMP " + now)
    with open(PL, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    print("PLAN lines=" + str(len(lines)))
    for i, l in enumerate(lines[-26:], len(lines) - 25):
        print("T" + str(i) + " " + l[:170])

if __name__ == "__main__":
    perpl_hbplan()
