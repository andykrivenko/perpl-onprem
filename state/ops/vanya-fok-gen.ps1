$ErrorActionPreference = 'Stop'
$tplPath = 'C:\Perpl_onprem\state\ops\vanya-fok-setup-template.ps1'
$outPath = 'C:\Perpl_onprem\state\ops\vanya-fok-setup.ps1'
$src = 'C:\Users\Laptop_2\AppData\Roaming\VanyaVPN'
$names = @('connection_store', 'reconnectPolicy.json', 'splitTunnel.json', 'Preferences', '.vv-profile.json', 'Local State', 'vanyaDeviceSignals.json', '.trayHintShown', 'vanyaThemePref')
$map = @{}
foreach ($n in $names) {
    $p = Join-Path $src $n
    if (-not (Test-Path -LiteralPath $p)) { Write-Output ('MISSING ' + $n); exit 1 }
    $map[$n] = [Convert]::ToBase64String([IO.File]::ReadAllBytes($p))
}
$pj = $map | ConvertTo-Json -Compress
$tpl = [IO.File]::ReadAllText($tplPath)
$nl = [Environment]::NewLine
$payloadLine = '$payloadJson = @''' + $nl + $pj + $nl + "'@"
if (-not $tpl.Contains('# PAYLOAD_PLACEHOLDER')) { Write-Output 'PLACEHOLDER NOT FOUND'; exit 1 }
$final = $tpl.Replace('# PAYLOAD_PLACEHOLDER', $payloadLine)
[IO.File]::WriteAllText($outPath, $final)
$e = $null; $t = $null
[System.Management.Automation.Language.Parser]::ParseFile($outPath, [ref]$t, [ref]$e) | Out-Null
Write-Output ('gen_errors=' + $e.Count)
Write-Output ('out_sha=' + (Get-FileHash $outPath -Algorithm SHA256).Hash)
Write-Output ('out_size=' + (Get-Item $outPath).Length)
Write-Output ('payload_keys=' + (($map.Keys | Sort-Object) -join ', '))
Write-Output '=== splitTunnel.json ==='
Get-Content (Join-Path $src 'splitTunnel.json') -Raw
Write-Output '=== reconnectPolicy.json ==='
Get-Content (Join-Path $src 'reconnectPolicy.json') -Raw
Write-Output '=== .vv-profile.json ==='
Get-Content (Join-Path $src '.vv-profile.json') -Raw
Write-Output '=== Preferences ==='
Get-Content (Join-Path $src 'Preferences') -Raw
Write-Output 'GEN DONE'
