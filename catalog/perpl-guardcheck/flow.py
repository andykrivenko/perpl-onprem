import os
import shutil
import subprocess
from prefect import flow

SRC = r"C:\Perpl_onprem\bin\start-opencode.cmd"
DST = r"C:\Perpl_onprem\state\backup\start-opencode.before-vault.cmd"


def sh(args):
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    out = (((p.stdout or "") + (p.stderr or "")).strip()).encode("ascii", "replace").decode("ascii")
    return p.returncode, out


@flow(name="perpl-guardcheck")
def main() -> None:
    print("CURL " + str(sh(["curl", "--version"])[0]))
    rc, o = sh(["curl", "-s", "-o", "nul", "-w", "%{http_code}", "--max-time", "5", "http://127.0.0.1:4096/"])
    print("HEALTH rc=" + str(rc) + " code=" + o.strip()[:10])
    rc, o = sh(["sc", "query", "perpl-engine"])
    print("SC rc=" + str(rc))
    print(o[:600])
    shutil.copy2(SRC, DST)
    print("COPY sizes " + str(os.path.getsize(SRC)) + " " + str(os.path.getsize(DST)))
    with open(DST, "r", encoding="utf-8", errors="replace") as fh:
        print("BACKUP_CONTENT " + fh.read().replace("\n", " | ")[:400])
    print("DONE")


main()
