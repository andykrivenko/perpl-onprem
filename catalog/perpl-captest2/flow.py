import datetime
import os
import subprocess
import time
from prefect import flow

OUT = r"C:\Perpl_onprem\state\ops\cap-test.txt"
TARGET = r"C:\Perpl_onprem\state\ops\cap-test.cmd"


def sh(args):
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    return p.returncode, (((p.stdout or "") + (p.stderr or "")).strip()).encode("ascii", "replace").decode("ascii")


@flow(name="perpl-captest3")
def main() -> None:
    if os.path.exists(OUT):
        os.remove(OUT)
    when = (datetime.datetime.now() + datetime.timedelta(minutes=5)).strftime("%H:%M")
    print("CREATE " + str(sh(["schtasks", "/create", "/tn", "PerplCapTest", "/tr", TARGET,
                             "/sc", "once", "/st", when, "/f"]))[0:120])
    print("RUN " + str(sh(["schtasks", "/run", "/tn", "PerplCapTest"]))[0:120])
    time.sleep(15)
    print("FILE_EXISTS " + str(os.path.exists(OUT)))
    rc, o = sh(["schtasks", "/query", "/tn", "PerplCapTest", "/v", "/fo", "LIST"])
    print("QUERY rc=" + str(rc))
    print(o[:2500])
    print("DELETE " + str(sh(["schtasks", "/delete", "/tn", "PerplCapTest", "/f"]))[0:120])
    print("DONE")


main()
