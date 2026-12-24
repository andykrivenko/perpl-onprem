import subprocess
from prefect import flow
B = chr(92)
G = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "engine-switch-guard.cmd"

@flow(name="perpl-guardsrc")
def perpl_guardsrc():
    with open(G, "r", encoding="cp1251", errors="replace") as f:
        for i, l in enumerate(f, 1):
            t = "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l.rstrip())[:160]
            if t:
                print("G" + str(i) + "|" + t)
    p = subprocess.run(["cmd.exe", "/c", '"' + G + '"', "switch"], capture_output=True, timeout=60)
    out = ((p.stdout or b"") + (p.stderr or b"")).decode("cp866", "replace")
    msg = " ".join(out.split())
    print("RC " + str(p.returncode))
    try:
        print("MSG " + msg.encode("ascii", "backslashreplace").decode("ascii")[:300])
    except Exception:
        print("MSG unreadable")

if __name__ == "__main__":
    perpl_guardsrc()
