import hashlib
import subprocess
from prefect import flow
B = chr(92)
P = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "operator-engine-switch.ps1"

def sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:16]

@flow(name="perpl-bracefix")
def perpl_bracefix():
    print("BEFORE sha=" + sha(P))
    with open(P, "r", encoding="utf-8", errors="replace", newline="") as f:
        txt = f.read()
    if txt.count(chr(10) + "}}" + chr(10)) != 1:
        print("ABORT count=" + str(txt.count(chr(10) + "}}" + chr(10))))
        return
    txt = txt.replace(chr(10) + "}}" + chr(10), chr(10) + "}" + chr(10), 1)
    with open(P, "w", encoding="utf-8", errors="replace", newline="") as f:
        f.write(txt)
    print("AFTER sha=" + sha(P))
    chk = subprocess.run(["powershell", "-NoProfile", "-Command", "$e=$null; $t=$null; [void][System.Management.Automation.Language.Parser]::ParseFile('" + P + "', [ref]$t, [ref]$e); Write-Output ('ERRC ' + $e.Count)"], capture_output=True, timeout=60)
    print("PARSE " + ((chk.stdout or b"") + (chk.stderr or b"")).decode("cp1251", "replace").strip()[:120])
    with open(P, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    for i in range(63, 82):
        if i < len(lines):
            print(str(i + 1) + "|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in lines[i])[:140])

if __name__ == "__main__":
    perpl_bracefix()
