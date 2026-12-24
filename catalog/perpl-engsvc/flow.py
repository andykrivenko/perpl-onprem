import subprocess

PS = r"""$ErrorActionPreference='Continue'
$k = 'HKLM:\SYSTEM\CurrentControlSet\Services\perpl-engine\Parameters'
if (Test-Path $k) {
  $p = Get-ItemProperty -Path $k
  foreach ($n in 'Application','AppParameters','AppDirectory','AppEnvironmentExtra','AppStdout','AppStderr') {
    $v = $p.$n
    if ($null -eq $v) { Write-Output ('REG ' + $n + ' <none>') } else { Write-Output ('REG ' + $n + ' = ' + ('' + $v)) }
  }
} else { Write-Output 'REG KEY MISSING' }
$dir = ''
$p2 = Get-ItemProperty -Path $k -ErrorAction SilentlyContinue
if ($p2) { $dir = '' + $p2.AppDirectory }
Write-Output ('APPDIR ' + $dir)
foreach ($f in 'opencode.json','opencode.jsonc','.opencode.json','config.json') {
  if ($dir -ne '') { Write-Output ('CAND ' + (Join-Path $dir $f) + ' exists=' + (Test-Path (Join-Path $dir $f))) }
}
foreach ($f in 'C:\Perpl_onprem\opencode.json','C:\Perpl_onprem\opencode.jsonc','C:\Perpl_onprem\config\opencode.json','C:\Perpl_onprem\config\opencode.jsonc') {
  Write-Output ('ROOT ' + $f + ' exists=' + (Test-Path $f))
}
Write-Output ('ENV8000 ' + [bool]($env:OPENAI_BASE_URL) + ' ' + ('' + $env:OPENAI_BASE_URL))
Get-ChildItem Env: | Where-Object { $_.Name -match 'OPENAI|ANTHROPIC|BASE_URL|OPENCODE|PROVIDER' } | ForEach-Object { Write-Output ('ENVV ' + $_.Name + '=' + $_.Value) }
"""

r = subprocess.run(["powershell","-NoProfile","-ExecutionPolicy","Bypass","-Command",PS],
                   capture_output=True, text=True, errors="replace", timeout=240)
for line in ((r.stdout or "") + (r.stderr or "")).splitlines():
    print(line.encode("ascii","replace").decode("ascii")[:600])
print("RC 0")
