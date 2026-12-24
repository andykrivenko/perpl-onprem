import subprocess, os
from prefect import flow
B = chr(92)
TARGET = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "operator-engine-switch.ps1"
CHK = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "parse-check.ps1"

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-parsecheck")
def perpl_parsecheck():
    body = "$e=$null" + chr(10)
    body += "$null=[System.Management.Automation.Language.Parser]::ParseFile('" + TARGET + "',[ref]$null,[ref]$e)" + chr(10)
    body += "Write-Output ('ERRC ' + $e.Count)" + chr(10)
    with open(CHK, "w", encoding="ascii", newline=chr(10)) as fh:
        fh.write(body)
    p = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", CHK], capture_output=True, timeout=35)
    o = ((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace")
    print("CHECK " + san(o)[:300])
    try:
        os.remove(CHK)
    except Exception:
        pass
    print("CLEAN deleted=" + str(not os.path.exists(CHK)))

if __name__ == "__main__":
    perpl_parsecheck()
