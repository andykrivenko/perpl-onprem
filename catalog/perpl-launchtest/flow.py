import os
import subprocess
import time
import urllib.error
import urllib.request
from prefect import flow

OUTER = r"C:\Perpl_onprem\state\engine-env\test-outer.cmd"
LOG = r"C:\Perpl_onprem\logs\opencode-test.log"
REPORT = r"C:\Perpl_onprem\state\ops\launchtest-report.txt"


def probe(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return "http_" + str(r.status)
    except urllib.error.HTTPError as e:
        return "http_" + str(e.code)
    except Exception as e:
        return "err_" + type(e).__name__


@flow(name="perpl-launchtest")
def main() -> None:
    if os.path.exists(LOG):
        os.remove(LOG)
    lines = []
    p = subprocess.Popen(["cmd", "/c", OUTER], cwd=r"C:\Perpl_onprem\state\engine-env",
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    lines.append("STARTED pid=" + str(p.pid))
    result = "no_answer"
    for i in range(12):
        time.sleep(5)
        result = probe("http://127.0.0.1:4097/")
        lines.append("try " + str(i + 1) + " " + result)
        if result.startswith("http_"):
            break
    lines.append("PORT_RESULT=" + result)
    lines.append("WRAPPER_ALIVE=" + str(p.poll() is None))
    if os.path.exists(LOG):
        with open(LOG, "r", encoding="utf-8", errors="replace") as fh:
            tail = fh.read().strip().splitlines()[-12:]
        lines.append("LOG_LINES=" + str(len(tail)))
        for ln in tail:
            lines.append("  " + ln[:300].encode("ascii", "replace").decode("ascii"))
    else:
        lines.append("LOG_MISSING")
    kill = subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=60)
    lines.append("KILL rc=" + str(kill.returncode))
    time.sleep(3)
    lines.append("PORT_AFTER_KILL=" + probe("http://127.0.0.1:4097/"))
    with open(REPORT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    print("REPORT WRITTEN")
    print("DONE")


main()
