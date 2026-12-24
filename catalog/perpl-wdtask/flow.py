import subprocess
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

@flow(name="perpl-wdtask")
def perpl_wdtask():
    t = go(["schtasks", "/query", "/fo", "csv", "/nh"])
    hits = []
    for ln in t.splitlines():
        low = ln.lower()
        if "watch" in low or "engine" in low:
            hits.append(ln)
    print("TASKS " + san(" ;; ".join(hits[:6]))[:600])
    p = "C:" + B + "Perpl_onprem" + B + "logs" + B + "watchdog-engine.log"
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            lines = [l.rstrip() for l in f if l.strip()]
        tail = lines[-6:]
        for l in tail:
            print("WDL " + san(l)[:220])
    except Exception as e:
        print("WDL ERR " + type(e).__name__)

if __name__ == "__main__":
    perpl_wdtask()
