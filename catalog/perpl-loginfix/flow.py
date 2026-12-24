import subprocess, hashlib, shutil, time, codecs
B = "C:/Perpl_onprem/state/ops/as-restore-login.ps1"
NL = chr(10)
raw = open(B, "rb").read()
bom = raw.startswith(codecs.BOM_UTF8)
t = raw.decode("utf-8-sig")
s0 = hashlib.sha256(raw).hexdigest().upper()
z0 = len(raw)
bak = B + ".bak-" + time.strftime("%Y%m%d-%H%M%S")
shutil.copy2(B, bak)
print("BEFORE size=" + str(z0), "sha=" + s0[:16], "bom=" + str(bom), "bak=" + bak.split("/")[-1])
anchor = "Say 'step 5 post checks'" + NL
print("ANCHOR count=" + str(t.count(anchor)))
block = ("Say 'step 4b remove user daemons spawned by login'" + NL +
         "$ud = @(Get-Daemons | Where-Object { $_.Sid -ne 'S-1-5-18' })" + NL +
         "foreach ($u in $ud) {" + NL +
         "    Say ('removing user daemon pid ' + $u.Pid + ' owner ' + $u.Owner + ' sid ' + $u.Sid)" + NL +
         "    & taskkill.exe /F /PID $u.Pid | Out-Null" + NL +
         "}" + NL +
         "if ($ud.Count -gt 0) { Start-Sleep -Seconds 2 }" + NL +
         "Say ('user daemons removed ' + $ud.Count)" + NL +
         NL)
t2 = t.replace(anchor, block + anchor)
out = t2.encode("utf-8")
if bom:
    out = codecs.BOM_UTF8 + out
open(B, "wb").write(out)
s1 = hashlib.sha256(open(B, "rb").read()).hexdigest().upper()
print("AFTER size=" + str(len(open(B, "rb").read())), "sha=" + s1[:16], "changed=" + str(s0 != s1))
cmd = "$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile('" + B + "',[ref]$null,[ref]$e); 'ERRC ' + $e.Count"
r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True)
print("PARSE", (r.stdout.decode("cp1251", "replace")).strip()[:30])
