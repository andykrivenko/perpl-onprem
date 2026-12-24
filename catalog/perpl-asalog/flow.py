import subprocess

PS = r"""
$ErrorActionPreference='SilentlyContinue'
$f = 'C:\Users\pplx_svc\AppData\Local\keychain-auth\audit.log'
if (Test-Path $f) {
  $i = Get-Item $f
  Write-Output ("AUDIT size=" + $i.Length + " lw=" + $i.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss'))
  Write-Output "=== tail 30"
  Get-Content -Path $f -Tail 30 | ForEach-Object { "  T " + $_ }
  Write-Output "=== matches"
  Select-String -Path $f -Pattern 'session|login|mode|migrat|missing|denied|not found|empty' -AllMatches | Select-Object -Last 25 | ForEach-Object { "  M " + $_.LineNumber + " | " + $_.Line.Substring(0,[Math]::Min(220,$_.Line.Length)) }
} else { Write-Output "AUDIT missing" }
Write-Output "=== DONE"
"""

try:
    r = subprocess.run(["powershell","-NoProfile","-ExecutionPolicy","Bypass","-Command",PS],
                       capture_output=True, text=True, errors="replace", timeout=300)
    body = (r.stdout or "") + (r.stderr or "")
    for line in body.splitlines():
        print("  " + line.encode("ascii","replace").decode("ascii")[:320])
    print("RC " + str(r.returncode))
except Exception as e:
    print("EXC " + repr(e).encode("ascii","replace").decode("ascii"))
    print("RC 9")
