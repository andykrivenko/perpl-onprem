import subprocess, codecs
B = "C:/Perpl_onprem/state/ops/"
NL = chr(10)
fn = "operator-profile-cleanup.ps1"
raw = open(B + fn, "rb").read()
print("BOM", raw.startswith(codecs.BOM_UTF8), "SIZE", len(raw))
cmd = "$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile('" + B + fn + "',[ref]$null,[ref]$e); 'ERRC ' + $e.Count; if($e.Count -gt 0){ $e[0].Message.Substring(0,[Math]::Min(90,$e[0].Message.Length)) }"
r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True)
for l in (r.stdout.decode("cp1251", "replace") + r.stderr.decode("cp1251", "replace")).splitlines()[:4]:
    print("O|" + l.strip()[:100])
cmd2 = "$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile('" + B + fn + "',[ref]$null,[ref]$e); $e[0].Extent.StartLineNumber"
r2 = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd2], capture_output=True)
print("LINE", (r2.stdout.decode("cp1251", "replace") + r2.stderr.decode("cp1251", "replace")).strip()[:20])
