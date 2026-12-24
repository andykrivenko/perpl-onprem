import subprocess

PS = r"""
$ErrorActionPreference='Stop'
$req = 'C:\Perpl_onprem\state\refscan.json'
if (-not (Test-Path $req)) { Write-Output 'FAIL no request'; Write-Output 'RC 3'; exit 0 }
$r = Get-Content -Path $req -Raw | ConvertFrom-Json
$pat = [string]$r.pattern
if ($pat -eq '') { Write-Output 'FAIL empty pattern'; Write-Output 'RC 3'; exit 0 }
Write-Output ('PATTERN ' + $pat)
$root = 'C:\Perpl_onprem'
$skip = @('logs','data','node_modules','.git','backup','releases','build')
$files = Get-ChildItem -Path $root -Recurse -File -Force -ErrorAction SilentlyContinue |
    Where-Object { $_.Length -lt 2000000 } |
    Where-Object { $n = $_.FullName; -not ($skip | Where-Object { $n -like ('*\' + $_ + '\*') }) }
Write-Output ('FILES SCANNED ' + $files.Count)
$hits = 0
foreach ($f in $files) {
    try {
        $m = Select-String -Path $f.FullName -Pattern ([regex]::Escape($pat)) -SimpleMatch -ErrorAction SilentlyContinue
    } catch { $m = $null }
    if ($m) {
        foreach ($x in @($m)) {
            $hits++
            if ($hits -le 40) {
                Write-Output ('HIT ' + $f.FullName + ' line ' + $x.LineNumber + ' :: ' + ($x.Line.Trim() -replace '\s+', ' ').Substring(0, [Math]::Min(160, ($x.Line.Trim() -replace '\s+', ' ').Length)))
            }
        }
    }
}
Write-Output ('HITS ' + $hits)
Write-Output 'RC 0'
"""

try:
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", PS],
                       capture_output=True, text=True, errors="replace", timeout=240)
    body = (r.stdout or "") + (r.stderr or "")
    for line in body.splitlines():
        print(line.encode("ascii", "replace").decode("ascii")[:260])
except Exception as e:
    print("EXC " + repr(e).encode("ascii", "replace").decode("ascii"))
