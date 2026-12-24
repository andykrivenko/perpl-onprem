import hashlib
import subprocess
from prefect import flow
B = chr(92)

def sha(p):
    try:
        with open(p, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()[:16]
    except Exception as e:
        return "ERR"

def line2(p):
    try:
        with open(p, "r", encoding="cp1251", errors="replace") as f:
            ls = f.read().splitlines()
        return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in ls[1])[:120] if len(ls) > 1 else "?"
    except Exception as e:
        return "ERR"

@flow(name="perpl-statechk")
def perpl_statechk():
    start = "C:" + B + "Perpl_onprem" + B + "bin" + B + "start-opencode.cmd"
    vault = "C:" + B + "Perpl_onprem" + B + "state" + B + "backup" + B + "start-opencode.vault.cmd"
    print("START sha=" + sha(start) + " line2=" + line2(start))
    print("VAULT sha=" + sha(vault) + " line2=" + line2(vault))
    r = subprocess.run(["sc", "query", "perpl-engine"], capture_output=True, timeout=20)
    t = ((r.stdout or b"") + (r.stderr or b"")).decode("cp1251", "replace")
    st = "?"
    for w in ["RUNNING", "STOPPED", "START_PENDING", "STOP_PENDING"]:
        if w in t:
            st = w
    print("ENG " + st)
    lg = "C:" + B + "Perpl_onprem" + B + "logs" + B + "engine-switch.log"
    with open(lg, "r", encoding="cp1251", errors="replace") as f:
        ls = [l.rstrip() for l in f if l.strip()]
    for l in ls[-8:]:
        print("SW " + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:170])

if __name__ == "__main__":
    perpl_statechk()
