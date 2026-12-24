import subprocess
from prefect import flow
B = chr(92)
G = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "engine-switch-guard.cmd"

def san(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)

@flow(name="perpl-guardsw")
def perpl_guardsw():
    cmd = ["cmd.exe", "/c", '"' + G + '"', "switch"]
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=90)
        out = ((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace")
        print("RC " + str(p.returncode))
        print("OUT " + san(out)[-400:])
    except Exception as e:
        print("ERR " + type(e).__name__)

if __name__ == "__main__":
    perpl_guardsw()
