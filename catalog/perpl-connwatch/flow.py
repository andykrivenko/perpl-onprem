import subprocess

PS = r"""$ErrorActionPreference='SilentlyContinue'
$out = 'C:\Perpl_onprem\state\connwatch2.txt'
Set-Content -Path $out -Value ('START ' + (Get-Date).ToString('s'))
$seen = @{}
for ($i=0; $i -lt 250; $i++) {
  Get-NetTCPConnection -RemotePort 8000 -ErrorAction SilentlyContinue | ForEach-Object {
    $k = [string]$_.OwningProcess
    if ($_.OwningProcess -gt 0 -and $k -ne '4' -and -not $seen.ContainsKey($k)) {
      $seen[$k] = 1
      $p = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $k) -ErrorAction SilentlyContinue
      $line = 'HIT ' + $k + ' state=' + $_.State
      if ($p) { $line = $line + ' name=' + $p.Name + ' cmd=' + $p.CommandLine } else { $line = $line + ' gone' }
      Add-Content -Path $out -Value $line
    }
  }
  Start-Sleep -Milliseconds 150
}
Add-Content -Path $out -Value ('END seen=' + $seen.Count)
"""

r = subprocess.run(["powershell","-NoProfile","-ExecutionPolicy","Bypass","-Command",PS],
                   capture_output=True, text=True, errors="replace", timeout=400)
print("RC " + str(r.returncode))
