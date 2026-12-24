import subprocess

PS = r"""
$ErrorActionPreference='Stop'
$req = 'C:\Perpl_onprem\state\cleanup.json'
if (-not (Test-Path $req)) { Write-Output 'FAIL no request'; Write-Output 'RC 3'; exit 0 }
$r = Get-Content -Path $req -Raw | ConvertFrom-Json
$rel = [string]$r.target
$target = Join-Path 'C:\Perpl_onprem' $rel
if (-not (Test-Path $target)) { Write-Output ('FAIL target missing ' + $target); Write-Output 'RC 2'; exit 0 }
function BuildManifest([string]$root) {
    $lines = @()
    $bytes = 0
    foreach ($f in (Get-ChildItem -Path $root -Recurse -File -Force -ErrorAction SilentlyContinue | Sort-Object FullName)) {
        $relp = $f.FullName.Substring($root.Length).TrimStart('\')
        $h = (Get-FileHash -Path $f.FullName -Algorithm SHA256).Hash.ToLower()
        $lines += ($relp + '|' + $f.Length + '|' + $h)
        $bytes = $bytes + $f.Length
    }
    $joined = [string]::Join('||', $lines)
    $sha = [System.BitConverter]::ToString([System.Security.Cryptography.SHA256]::Create().ComputeHash([System.Text.Encoding]::UTF8.GetBytes($joined))).Replace('-','').ToLower()
    return [pscustomobject]@{ Count = $lines.Count; Bytes = $bytes; Hash = $sha }
}
$src = BuildManifest $target
Write-Output ('TARGET ' + $target)
Write-Output ('SOURCE files ' + $src.Count + ' bytes ' + $src.Bytes + ' manifest_sha256 ' + $src.Hash)
$bd = 'C:\Perpl_onprem\state\backup\removed'
if (-not (Test-Path $bd)) { New-Item -ItemType Directory -Force -Path $bd | Out-Null }
$name = ($rel -replace '[\\]', '-') + '.' + (Get-Date).ToString('yyyyMMdd-HHmmss')
$dest = Join-Path $bd $name
Copy-Item -Path $target -Destination $dest -Recurse -Force
$dst = BuildManifest $dest
Write-Output ('COPY ' + $dest + ' files ' + $dst.Count + ' bytes ' + $dst.Bytes + ' manifest_sha256 ' + $dst.Hash)
if ($src.Hash -ne $dst.Hash) { Write-Output 'FAIL copy manifest mismatch, nothing removed'; Write-Output 'RC 2'; exit 0 }
if ($src.Count -eq 0) { Write-Output 'FAIL empty target, nothing removed'; Write-Output 'RC 2'; exit 0 }
Remove-Item -Path $target -Recurse -Force
Write-Output ('REMOVED ' + (-not (Test-Path $target)))
Write-Output 'RC 0'
"""

try:
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", PS],
                       capture_output=True, text=True, errors="replace", timeout=240)
    body = (r.stdout or "") + (r.stderr or "")
    for line in body.splitlines():
        print(line.encode("ascii", "replace").decode("ascii")[:300])
except Exception as e:
    print("EXC " + repr(e).encode("ascii", "replace").decode("ascii"))

