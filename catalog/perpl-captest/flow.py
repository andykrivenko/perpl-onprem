import datetime
import os
import subprocess
import time
from prefect import flow

OUT = r"C:\Perpl_onprem\state\ops\cap-test.txt"


def sh(args):
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    return p.returncode, (((p.stdout or "") + (p.stderr or "")).strip()).encode("ascii", "replace").decode("ascii")


@flow(name="perpl-captest")
def main() -> None:
    if os.path.exists(OUT):
        os.remove(OUT)
    when = (datetime.datetime.now() + datetime.timedelta(minutes=5)).strftime("%H:%M")
    rc, o = sh(["schtasks", "/create", "/tn", "PerplCapTest", "/tr",
                r"cmd /c echo ok > C:\Perpl_onprem\state\ops\cap-test.txt", "/sc", "once", "/st", when, "/f"])
    print("CREATE rc=" + str(rc) + " " + o[:400])
    rc, o = sh(["schtasks", "/run", "/tn", "PerplCapTest"])
    print("RUN rc=" + str(rc) + " " + o[:300])
    time.sleep(10)
    print("FILE_EXISTS " + str(os.path.exists(OUT)))
    rc, o = sh(["schtasks", "/delete", "/tn", "PerplCapTest", "/f"])
    print("DELETE rc=" + str(rc) + " " + o[:300])
    print("DONE")


main()
