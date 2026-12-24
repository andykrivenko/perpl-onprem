import json
import subprocess
from prefect import flow

NSSM = "C:/Perpl_onprem/tools/nssm.exe"
DOC = "C:/Perpl_onprem/docs/perpl-paket-repozitoriya-6-1.md"

def g(sv, k):
    try:
        r = subprocess.run([NSSM, "get", sv, k], capture_output=True, text=True, timeout=25, errors="replace")
        return ((r.stdout or "") + (r.stderr or "")).strip()
    except Exception:
        return "ERR"

@flow
def perpl_t51c():
    env = g("perpl-engine", "AppEnvironmentExtra")
    flat = " ".join(env.split())
    print("ENV " + flat[:300].encode("ascii", "replace").decode("ascii"))
    prm = g("perpl-engine", "AppParameters")
    print("PRM " + " ".join(prm.split())[:120].encode("ascii", "replace").decode("ascii"))
    with open(DOC, "r", encoding="utf-8", errors="replace") as f:
        ls = f.read().splitlines()
    for i in range(6, 20):
        if i < len(ls):
            print("D " + str(i + 1) + " " + json.dumps(ls[i][:66], ensure_ascii=True))

if __name__ == "__main__":
    perpl_t51c()
