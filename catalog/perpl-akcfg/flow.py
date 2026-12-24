import subprocess

PS = r"""
$ErrorActionPreference='SilentlyContinue'
Write-Output "=== A dir keychain-auth roaming"
Get-ChildItem -Path 'C:\Users\pplx_svc\AppData\Roaming\keychain-auth' -Force -Recurse -File -ErrorAction SilentlyContinue | Select-Object -First 30 | ForEach-Object { "F " + $_.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss') + " | " + $_.Length + " | " + $_.FullName }
Write-Output "=== B config content"
$c = 'C:\Users\pplx_svc\AppData\Roaming\keychain-auth\config.json'
if (Test-Path $c) { $t = Get-Content -Path $c -Raw; Write-Output ("CFGLEN " + $t.Length); Write-Output $t } else { Write-Output "CFG missing" }
Write-Output "=== C service events"
Get-WinEvent -FilterHashtable @{LogName='System'; StartTime=(Get-Date).AddHours(-3)} -ErrorAction SilentlyContinue | Where-Object { $_.Message -match 'AgentSecretsKeychain' } | Select-Object -First 12 | ForEach-Object { "EV " + $_.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss') + " | " + $_.Id + " | " + ($_.Message -replace '\s+',' ').Substring(0,[Math]::Min(200,($_.Message -replace '\s+',' ').Length)) }
Write-Output "=== D done"
"""

try:
    r = subprocess.run(["powershell","-NoProfile","-ExecutionPolicy","Bypass","-Command",PS],
                       capture_output=True, text=True, errors="replace", timeout=300)
    body = (r.stdout or "") + (r.stderr or "")
    for line in body.splitlines():
        print("  " + line.encode("ascii","replace").decode("ascii")[:600])
    print("RC " + str(r.returncode))
except Exception as e:
    print("EXC " + repr(e).encode("ascii","replace").decode("ascii"))
    print("RC 9")
