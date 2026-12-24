import subprocess
import sys
from prefect import flow

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

RUN = "C:/Perpl_onprem/bin/prefect-run.cmd"

@flow(name="perpl-viewchk")
def perpl_viewchk():
    r = subprocess.run([RUN, "flow", "perpl-params-view"], capture_output=True)
    out = r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
    hits = 0
    for line in out.splitlines():
        if ("\u0432\u0438\u0442\u0440\u0438\u043d\u0430" in line) or ("live_updates" in line) or ("Finished in state" in line):
            print(line.strip()[:300])
            hits += 1
    print("LINES " + str(hits) + " HAS_LIVE " + str("live_updates" in out))

if __name__ == "__main__":
    perpl_viewchk()
