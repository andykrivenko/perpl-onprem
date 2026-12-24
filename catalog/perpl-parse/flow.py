import os, subprocess

BASE = r"C:\Perpl_onprem"
def say(t):
    print(str(t).encode("ascii", "replace").decode("ascii")[:1500])

for name in ("limit-migrate.ps1",):
    path = os.path.join(BASE, "state", "ops", name)
    ps = ("$errs=$null; $tok=$null; "
          "[System.Management.Automation.Language.Parser]::ParseFile('" + path + "',[ref]$tok,[ref]$errs) | Out-Null; "
          "if($errs.Count -eq 0){ 'PARSE OK " + name + "' } else { $errs | ForEach-Object { 'ERR line=' + $_.Extent.StartLineNumber + ' id=' + $_.ErrorId + ' msg=' + ($_.Message -replace '[^ -~]','?') } }")
    p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                       capture_output=True, text=True, timeout=120)
    say(((p.stdout or "") + (p.stderr or "")).strip())
print("RC 0")
