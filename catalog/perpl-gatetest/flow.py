import os
import subprocess
from prefect import flow
B = chr(92)
OV = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "gate-cwd-override.txt"
PR = "C:" + B + "Perpl_onprem" + B + "bin" + B + "prefect-run.cmd"
BAD = "C:" + B + "Perpl_onprem" + B + "state" + B + "engine-env"

def run_gate():
    p = subprocess.run(["cmd.exe", "/c", PR, "flow", "perpl-vault-gate"], capture_output=True, timeout=120)
    out = ((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace")
    return [l.strip() for l in out.splitlines() if l.strip().startswith("GATE")]

@flow(name="perpl-gatetest")
def perpl_gatetest():
    with open(OV, "w", encoding="ascii", newline="") as f:
        f.write(BAD)
    try:
        for l in run_gate():
            print("BAD " + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:200])
    finally:
        if os.path.exists(OV):
            os.remove(OV)
    for l in run_gate():
        print("RESTORED " + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:200])

if __name__ == "__main__":
    perpl_gatetest()
