import subprocess
import os
import time
from prefect import flow
B = chr(92)
P = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "operator-engine-switch.ps1"
H = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "session-heartbeat.txt"

def san(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)

@flow(name="perpl-errchk")
def perpl_errchk():
    ps = "$e=$null; $t=$null; [void][System.Management.Automation.Language.Parser]::ParseFile('" + P + "', [ref]$t, [ref]$e); foreach($x in $e){ Write-Output ('E line=' + $x.Extent.StartLineNumber + ' msg=' + $x.Message) }"
    p = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=60)
    out = ((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace")
    for l in out.splitlines()[:4]:
        print("PS " + san(l)[:220])
    if os.path.exists(H):
        st = os.stat(H)
        print("HB age_min=" + str(int((time.time() - st.st_mtime) / 60)) + " size=" + str(st.st_size))
        with open(H, "r", encoding="utf-8", errors="replace") as f:
            print("HB content=" + san(f.read())[:200])
    else:
        print("HB missing")

if __name__ == "__main__":
    perpl_errchk()
