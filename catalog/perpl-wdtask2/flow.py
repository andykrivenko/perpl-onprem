import subprocess
from prefect import flow

def san(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)

@flow(name="perpl-wdtask2")
def perpl_wdtask2():
    p = subprocess.run(["schtasks", "/query", "/tn", "\\perpl-watchdog-engine", "/xml"], capture_output=True, timeout=30)
    out = ((p.stdout or b"") + (p.stderr or b"")).decode("cp866", "replace")
    for ln in out.splitlines():
        s = ln.strip()
        low = s.lower()
        if low.startswith("<command") or low.startswith("<arguments") or "interval" in low or "startboundary" in low:
            print("X " + san(s)[:250])

if __name__ == "__main__":
    perpl_wdtask2()
