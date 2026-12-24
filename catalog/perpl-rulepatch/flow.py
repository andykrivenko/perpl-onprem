import hashlib
import shutil
import subprocess
import time
from prefect import flow
B = chr(92)
P = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "operator-engine-switch.ps1"
SAVE_LINE = "$script:saved = $null\n$saveFile = Join-Path $base 'state\\backup\\machine-var-deepseek.saved'"
NEW_RESTORE = "function RestoreVar {\n    if (Test-Path $saveFile) {\n        try {\n            $v = [IO.File]::ReadAllText($saveFile)\n            if (-not [string]::IsNullOrEmpty($v)) {\n                [Environment]::SetEnvironmentVariable('DEEPSEEK_API_KEY', $v, 'Machine')\n                Say ('machine variable restored from disk len=' + $v.Length)\n            }\n        } catch { Say 'machine variable restore FAILED from disk' }\n    } elseif (-not [string]::IsNullOrEmpty($script:saved)) {\n        try {\n            [Environment]::SetEnvironmentVariable('DEEPSEEK_API_KEY', $script:saved, 'Machine')\n            Say 'machine variable restored from memory'\n        } catch { Say 'machine variable restore FAILED' }\n    }\n}"
INSERT = "        Say ('saving value to disk before removal, path=' + $saveFile)\n        try { [IO.File]::WriteAllText($saveFile, $script:saved) } catch { Fail 'save-var-write' }\n        if (-not (Test-Path $saveFile)) { Fail 'save-var-missing' }\n        $back = ''\n        try { $back = [IO.File]::ReadAllText($saveFile) } catch { $back = '' }\n        if ($back.Length -ne $script:saved.Length) { Fail 'save-var-verify' }\n        Say ('saved to disk len=' + $back.Length + ' value not shown')"
ANCHOR_RM = "Say 'machine variable present, value not shown, removing'"

def sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:16]

@flow(name="perpl-rulepatch")
def perpl_rulepatch():
    ts = time.strftime("%Y%m%d-%H%M%S")
    bak = P + ".bak-" + ts
    shutil.copy2(P, bak)
    print("BACKUP " + bak.split(B)[-1] + " sha=" + sha(bak))
    with open(P, "r", encoding="utf-8", errors="replace", newline="") as f:
        txt = f.read()
    print("BEFORE sha=" + sha(P) + " len=" + str(len(txt)))
    if txt.count("$script:saved = $null") != 1:
        print("ABORT marker1 " + str(txt.count("$script:saved = $null")))
        return
    txt = txt.replace("$script:saved = $null", SAVE_LINE, 1)
    i = txt.find("function RestoreVar {")
    if i < 0:
        print("ABORT restore fn missing")
        return
    j = txt.find(chr(10) + "}" + chr(10), i)
    if j < 0:
        print("ABORT restore end missing")
        return
    txt = txt[:i] + NEW_RESTORE + txt[j + 1:]
    if txt.count(ANCHOR_RM) != 1:
        print("ABORT marker3 " + str(txt.count(ANCHOR_RM)))
        return
    txt = txt.replace(ANCHOR_RM, INSERT + chr(10) + "        " + ANCHOR_RM, 1)
    with open(P, "w", encoding="utf-8", errors="replace", newline="") as f:
        f.write(txt)
    print("AFTER sha=" + sha(P) + " len=" + str(len(open(P, "rb").read())))
    chk = subprocess.run(["powershell", "-NoProfile", "-Command", "$e=$null; $t=$null; [void][System.Management.Automation.Language.Parser]::ParseFile('" + P + "', [ref]$t, [ref]$e); Write-Output ('ERRC ' + $e.Count)"], capture_output=True, timeout=60)
    print("PARSE " + ((chk.stdout or b"") + (chk.stderr or b"")).decode("cp1251", "replace").strip()[:200])
    with open(P, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    for n, l in enumerate(lines, 1):
        if "saveFile" in l or "saved to disk" in l or "restored from disk" in l:
            print("L" + str(n) + " " + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:150])

if __name__ == "__main__":
    perpl_rulepatch()
