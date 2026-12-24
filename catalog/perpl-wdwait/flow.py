import time
from prefect import flow
B = chr(92)

def san(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)

@flow(name="perpl-wdwait")
def perpl_wdwait():
    time.sleep(55)
    p = "C:" + B + "Perpl_onprem" + B + "logs" + B + "watchdog-engine.log"
    with open(p, "r", encoding="utf-8", errors="replace") as f:
        lines = [l.rstrip() for l in f if l.strip()]
    for l in lines[-8:]:
        print("WDL " + san(l)[:210])

if __name__ == "__main__":
    perpl_wdwait()
