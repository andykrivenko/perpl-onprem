import json, subprocess, sys

REQ = r"C:\Perpl_onprem\state\cfgfix.json"

PS = r"""
$ErrorActionPreference='Stop'
$p = 'C:\Perpl_onprem\config\opencode.jsonc'
$bd = 'C:\Perpl_onprem\state\backup'
$req = 'C:\Perpl_onprem\state\cfgfix.json'
$old = '"model": "deepseek/deepseek-v4-pro"'
$new = '"model": "deepseek/deepseek-flash"'
if (-not (Test-Path $req)) { Write-Output 'FAIL no request file'; Write-Output 'RC 3'; exit 0 }
$r = Get-Content -Path $req -Raw | ConvertFrom-Json
$action = [string]$r.action
if (-not (Test-Path $p)) { Write-Output 'FAIL config missing'; Write-Output 'RC 2'; exit 0 }
$bytes = [System.IO.File]::ReadAllBytes($p)
$sha = (Get-FileHash -Path $p -Algorithm SHA256).Hash.ToLower()
$txt = [System.IO.File]::ReadAllText($p)
Write-Output ('BEFORE size ' + $bytes.Length + ' sha256 ' + $sha)
Write-Output ('BEFORE count_pro ' + ([regex]::Matches($txt, [regex]::Escape($old))).Count + ' count_flash ' + ([regex]::Matches($txt, [regex]::Escape($new))).Count)
if ($action -eq 'apply') {
    if (([regex]::Matches($txt, [regex]::Escape($old))).Count -ne 1) { Write-Output 'FAIL expected exactly one model line with v4-pro'; Write-Output 'RC 2'; exit 0 }
    if (-not (Test-Path $bd)) { New-Item -ItemType Directory -Force -Path $bd | Out-Null }
    $stamp = (Get-Date).ToString('yyyyMMdd-HHmmss')
    $bak = Join-Path $bd ('opencode.jsonc.' + $stamp + '.bak')
    Copy-Item -Path $p -Destination $bak -Force
    if ((Get-Item $bak).Length -ne $bytes.Length) { Write-Output 'FAIL backup size mismatch'; Write-Output 'RC 2'; exit 0 }
    Write-Output ('BACKUP ' + $bak + ' size ' + (Get-Item $bak).Length)
    $out = $txt.Replace($old, $new)
    [System.IO.File]::WriteAllText($p, $out, (New-Object System.Text.UTF8Encoding($false)))
} elseif ($action -eq 'rollback') {
    $baks = @(Get-ChildItem -Path $bd -Filter 'opencode.jsonc.*.bak' | Sort-Object LastWriteTime -Descending)
    if ($baks.Count -eq 0) { Write-Output 'FAIL no backup to roll back'; Write-Output 'RC 2'; exit 0 }
    Copy-Item -Path $baks[0].FullName -Destination $p -Force
    Write-Output ('RESTORED from ' + $baks[0].FullName)
} else {
    Write-Output ('FAIL unknown action ' + $action); Write-Output 'RC 3'; exit 0
}
$b2 = [System.IO.File]::ReadAllBytes($p)
$sha2 = (Get-FileHash -Path $p -Algorithm SHA256).Hash.ToLower()
$t2 = [System.IO.File]::ReadAllText($p)
Write-Output ('AFTER size ' + $b2.Length + ' sha256 ' + $sha2)
Write-Output ('AFTER count_pro ' + ([regex]::Matches($t2, [regex]::Escape($old))).Count + ' count_flash ' + ([regex]::Matches($t2, [regex]::Escape($new))).Count)
Write-Output ('CHANGED ' + ($sha -ne $sha2))
Write-Output 'RC 0'
"""

try:
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", PS],
                       capture_output=True, text=True, errors="replace", timeout=180)
    body = (r.stdout or "") + (r.stderr or "")
    for line in body.splitlines():
        print(line.encode("ascii", "replace").decode("ascii")[:300])
except Exception as e:
    print("EXC " + repr(e).encode("ascii", "replace").decode("ascii"))
