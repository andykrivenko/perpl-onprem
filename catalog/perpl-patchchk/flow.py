import hashlib, os, subprocess
B = chr(92)
f = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "operator-engine-switch.ps1"
raw = open(f, "rb").read()
print("SIZE " + str(len(raw)))
print("SHA " + hashlib.sha256(raw).hexdigest()[:16].upper())
t = raw.decode("utf-8", "replace")
print("GATEVOC " + str(t.count("GateVault")))
print("HASFN " + str("function GateVault" in t))
bk = f + ".bak-20261224-1005"
print("BAK " + str(os.path.exists(bk)) + " " + (str(os.path.getsize(bk)) if os.path.exists(bk) else "-"))
p = subprocess.run('powershell -NoProfile -Command "$e=$null; $null=[System.Management.Automation.Language.Parser]::ParseFile('' + f + '',[ref]$null,[ref]$e); $e.Count"', shell=True, capture_output=True)
o = ((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace")
print("PARSE " + " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in o).split())[:200])
