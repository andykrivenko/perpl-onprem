import subprocess

PS = r"""
$ErrorActionPreference='Stop'
$p = 'C:\Perpl_onprem\state\ops\as-login-service-profile.ps1'
$errs = $null
$tok = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($p, [ref]$tok, [ref]$errs)
Write-Output ("ERRS " + $errs.Count)
$i = 0
foreach ($e in $errs) { $i++; if ($i -le 5) { Write-Output ("E " + $e.Extent.StartLineNumber + " | " + $e.Message) } }
Write-Output ("LINES " + (Get-Content -Path $p | Measure-Object -Line).Lines)
Write-Output ("PARAMS " + (($ast.ParamBlock.Parameters | ForEach-Object { $_.Name.VariablePath.UserPath }) -join ','))
Write-Output "RC 0"
"""

try:
    r = subprocess.run(["powershell","-NoProfile","-ExecutionPolicy","Bypass","-Command",PS],
                       capture_output=True, text=True, errors="replace", timeout=180)
    body = (r.stdout or "") + (r.stderr or "")
    for line in body.splitlines():
        print("  " + line.encode("ascii","replace").decode("ascii")[:300])
except Exception as e:
    print("EXC " + repr(e).encode("ascii","replace").decode("ascii"))
    print("RC 9")
