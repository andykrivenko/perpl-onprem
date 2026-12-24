import subprocess, json

PS = r"""
$ErrorActionPreference='SilentlyContinue'
Write-Output "=== A keychain exe locations"
Get-ChildItem -Path 'C:\Users\pplx_svc\.agentsecrets\bin','C:\Program Files\AgentSecrets','C:\ProgramData\AgentSecrets' -Filter 'keychain-auth*.exe' -Recurse -ErrorAction SilentlyContinue | ForEach-Object { "EXE " + $_.FullName + " | " + $_.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss') }
Write-Output "=== B keychain-auth status"
$exe = (Get-ChildItem -Path 'C:\Users\pplx_svc\.agentsecrets\bin' -Filter 'keychain-auth*.exe' -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1).FullName
if ($exe) { $out = & $exe status 2>&1 | Out-String; Write-Output ("STATUS[" + $exe + "] " + $out) } else { Write-Output "STATUS no exe found" }
Write-Output "=== C recent writes in service profile"
Get-ChildItem -Path 'C:\Users\pplx_svc\.agentsecrets' -Recurse -Force -File -ErrorAction SilentlyContinue | Where-Object { $_.LastWriteTime -gt (Get-Date '2026-12-22 17:45') } | Sort-Object LastWriteTime | Select-Object -First 40 | ForEach-Object { "W " + $_.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss') + " | " + $_.FullName + " | " + $_.Length }
Write-Output "=== D programdata keychain files"
Get-ChildItem -Path 'C:\ProgramData' -Force -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'keychain|agentsecrets' } | ForEach-Object { "DIR " + $_.FullName }
Get-ChildItem -Path 'C:\ProgramData' -Recurse -Force -File -ErrorAction SilentlyContinue -Include '*keychain*' | Where-Object { $_.LastWriteTime -gt (Get-Date '2026-12-22 17:45') } | Select-Object -First 20 | ForEach-Object { "PC " + $_.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss') + " | " + $_.FullName }
Write-Output "=== E service config"
$q = & sc.exe qc AgentSecretsKeychain 2>&1 | Out-String
Write-Output ("QC " + $q)
$qs = & sc.exe queryex AgentSecretsKeychain 2>&1 | Out-String
Write-Output ("QUERYEX " + $qs)
Write-Output "=== F nssm params"
$p = Get-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Services\AgentSecretsKeychain\Parameters' -ErrorAction SilentlyContinue
if ($p) { $p.PSObject.Properties | Where-Object { $_.Name -notmatch '^PS' } | ForEach-Object { "NSSM " + $_.Name + " = " + ($_.Value -join ';') } } else { Write-Output "NSSM none" }
Write-Output "=== G as-api log tails"
foreach ($f in @('C:\Perpl_onprem\logs\as-api.err.log','C:\Perpl_onprem\logs\as-api.out.log')) { Write-Output ("FILE " + $f); if (Test-Path $f) { Get-Content -Path $f -Tail 15 | ForEach-Object { "L " + $_ } } else { Write-Output "L missing" } }
Write-Output "=== H keychain process cmdlines"
Get-CimInstance Win32_Process -Filter "Name='keychain-auth.exe'" | ForEach-Object { "KP pid=" + $_.ProcessId + " start=" + $_.CreationDate + " cmd=" + $_.CommandLine }
Write-Output "=== DONE"
"""

try:
    r = subprocess.run(["powershell","-NoProfile","-ExecutionPolicy","Bypass","-Command",PS],
                       capture_output=True, text=True, errors="replace", timeout=300)
    body = (r.stdout or "") + (r.stderr or "")
    for line in body.splitlines():
        print("  " + line.encode("ascii","replace").decode("ascii")[:400])
    print("RC " + str(r.returncode))
except Exception as e:
    print("EXC " + repr(e).encode("ascii","replace").decode("ascii"))
    print("RC 9")
