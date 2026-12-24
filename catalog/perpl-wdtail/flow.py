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

@flow(name="perpl-wdtail")
def perpl_wdtail():
    r = go(["sc", "query", "perpl-engine"])
    st = ""
    for ln in r.splitlines():
        if "STATE" in ln:
            st = ln.strip()
    print("ENG " + san(st)[:120])
    p = "C:" + B + "Perpl_onprem" + B + "logs" + B + "watchdog-engine.log"
    with open(p, "r", encoding="utf-8", errors="replace") as f:
        lines = [l.rstrip() for l in f if l.strip()]
    for l in lines[-5:]:
        print("WDL " + san(l)[:200])

if __name__ == "__main__":
    perpl_wdtail()
