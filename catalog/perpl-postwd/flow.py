import subprocess
import time
from prefect import flow
B = chr(92)

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

def go(cmd, t=25):
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=t)
        return ((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace")
    except Exception as e:
        return "ERR " + type(e).__name__

@flow(name="perpl-postwd")
def perpl_postwd():
    time.sleep(50)
    r = go(["sc", "query", "perpl-engine"])
    st = "?"
    for w in ["RUNNING", "STOPPED", "START_PENDING", "STOP_PENDING"]:
        if w in r:
            st = w
    print("ENG " + st)
    p = "C:" + B + "Perpl_onprem" + B + "logs" + B + "watchdog-engine.log"
    with open(p, "r", encoding="utf-8", errors="replace") as f:
        lines = [l.rstrip() for l in f if l.strip()]
    for l in lines[-8:]:
        print("WDL " + san(l)[:210])

if __name__ == "__main__":
    perpl_postwd()
