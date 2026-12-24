import subprocess
from prefect import flow

NSSM = "C:/Perpl_onprem/tools/nssm.exe"
SVC = ["perpl-bridge", "perpl-engine", "perpl-limit", "perpl-prefect", "perpl-worker"]

def g(sv, k):
    try:
        r = subprocess.run([NSSM, "get", sv, k], capture_output=True, text=True, timeout=25, errors="replace")
        return ((r.stdout or "") + (r.stderr or "")).strip()
    except Exception:
        return "ERR"

@flow
def perpl_t5h():
    for sv in SVC:
        out = g(sv, "AppStdout")
        prm = g(sv, "AppParameters")
        print("S " + sv + " OUT=" + out[-34:] + " PRM=" + prm[:44])

if __name__ == "__main__":
    perpl_t5h()
