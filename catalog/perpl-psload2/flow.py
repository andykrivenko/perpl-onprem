import subprocess

FILES = [
    r"C:\Perpl_onprem\state\ops\as-restore-login.ps1",
    r"C:\Perpl_onprem\state\ops\as-restore-system.ps1",
]

PS_TEMPLATE = r"""
$ErrorActionPreference='Stop'
$p = '__PATH__'
Write-Output ("FILE " + $p)
$errs = $null
$tok = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($p, [ref]$tok, [ref]$errs)
Write-Output ("ERRS " + $errs.Count)
$i = 0
foreach ($e in $errs) { $i++; if ($i -le 8) { Write-Output ("E " + $e.Extent.StartLineNumber + " | " + $e.Message) } }
Write-Output ("LINES " + (Get-Content -Path $p | Measure-Object -Line).Lines)
Write-Output ("PARAMS " + (($ast.ParamBlock.Parameters | ForEach-Object { $_.Name.VariablePath.UserPath }) -join ','))
$sw = @($ast.ParamBlock.Parameters | ForEach-Object { $_.Name.VariablePath.UserPath })
Write-Output ("FUNCS " + ((($ast.FindAll({ $args[0] -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $true)) | ForEach-Object { $_.Name }) -join ','))
"""

for path in FILES:
    ps = PS_TEMPLATE.replace("__PATH__", path)
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                           capture_output=True, text=True, errors="replace", timeout=180)
        body = (r.stdout or "") + (r.stderr or "")
        for line in body.splitlines():
            print("  " + line.encode("ascii", "replace").decode("ascii")[:300])
    except Exception as e:
        print("EXC " + repr(e).encode("ascii", "replace").decode("ascii"))
print("RC 0")
