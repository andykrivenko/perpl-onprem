import subprocess
from prefect import flow

NSSM = "C:/Perpl_onprem/releases/nssm/nssm.exe"

def run(args, t=40):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=t, errors="replace")
        return (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return "ERR " + type(e).__name__

@flow
def perpl_t5e():
    txt = run(["sc", "query", "state=", "all"])
    names = []
    for ln in txt.splitlines():
        ln = ln.strip()
        if ln.startswith("SERVICE_NAME:"):
            nm = ln.split(":", 1)[1].strip()
            low = nm.lower()
            if "perpl" in low or low.startswith("as-") or "as_" in low:
                names.append(nm)
    print("SN " + str(len(names)))
    for nm in names[:12]:
        print("S " + nm[:40])
    for nm in names:
        low = nm.lower()
        if "as-api" in low or "as_api" in low:
            prm = run([NSSM, "get", nm, "AppParameters"])
            print("PRM " + nm[:22] + " " + prm.strip()[:60])

if __name__ == "__main__":
    perpl_t5e()
