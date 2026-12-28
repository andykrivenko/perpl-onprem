$ErrorActionPreference = 'Stop'
$p = 'C:\Perpl_onprem\docs\perpl-as-restore-login.ps1'
$src = [IO.File]::ReadAllText($p)
$bak = $p + '.bak-v3-20261228'
if (-not (Test-Path $bak)) { [IO.File]::WriteAllText($bak, $src) }
Write-Output ('BAK=' + $bak)
$block = @'
$drc = 0
Say 'step 4 probe: doctor check-only before login'
$g = $cli + ' doctor --check-only'
if ($cli -match '\s') { $g = '"' + $cli + '" doctor --check-only' }
Say ('launch via cmd.exe: ' + $g)
$LASTEXITCODE = $null
& cmd.exe /c $g
if ($null -ne $LASTEXITCODE) { $drc = [int]$LASTEXITCODE }
Say ('doctor check-only exit code ' + $drc)
if ($drc -eq 0) {
    Say 'step 4 login skipped: doctor check-only clean'
    Say 'step 4 live probe: secrets list from the same context'
    $g = $cli + ' secrets list'
    if ($cli -match '\s') { $g = '"' + $cli + '" secrets list' }
    $plog = 'C:\Perpl_onprem\logs\as-secrets-probe.log'
    $oldP = $env:USERPROFILE
    try {
        $env:USERPROFILE = $ServiceProfile
        $LASTEXITCODE = $null
        & cmd.exe /c ($g + ' 1> "' + $plog + '" 2>&1')
        if ($null -eq $LASTEXITCODE) { $lrc = 98 } else { $lrc = [int]$LASTEXITCODE }
    } finally {
        $env:USERPROFILE = $oldP
    }
    Say ('secrets list exit code ' + $lrc)
    if ($lrc -ne 0) { Fail ('secrets-list-exit-' + $lrc) 3 }
    $ltxt = ''
    if (Test-Path $plog) { $ltxt = ([IO.File]::ReadAllText($plog)).ToLower() }
    if ($ltxt.Contains('keychain') -or $ltxt.Contains('authoriz') -or $ltxt.Contains('authoris')) { Fail 'secrets-list-keychain-text' 3 }
    Say 'step 4 live probe passed: secrets list works without login'
} else {
    if ($env:PERPL_ALLOW_INTERACTIVE_LOGIN -ne '1') { Fail 'login-required-interactive-forbidden' 3 }
    Say 'step 4 interactive login allowed by environment'
'@
$a1 = "Say 'step 4 login with service profile home'"
$a2 = "Say 'step 5 post checks'"
$c1 = ([regex]::Matches($src, [regex]::Escape($a1))).Count
$c2 = ([regex]::Matches($src, [regex]::Escape($a2))).Count
Write-Output ('ANCHOR1=' + $c1)
Write-Output ('ANCHOR2=' + $c2)
if ($c1 -ne 1 -or $c2 -ne 1) { Write-Output 'ABORT=anchor-count'; exit 1 }
$out = $src.Replace($a1, $block + $a1)
$close = "}" + [Environment]::NewLine
$out = $out.Replace($a2, $close + $a2)
[IO.File]::WriteAllText($p, $out)
$new = [IO.File]::ReadAllText($p)
Write-Output ('SIZE=' + $new.Length)
$sha = [Security.Cryptography.SHA256]::Create()
$bytes = [Text.Encoding]::UTF8.GetBytes($new)
Write-Output ('SHA=' + ([BitConverter]::ToString($sha.ComputeHash($bytes))).Replace('-','').ToLower())
Write-Output ('LOGIN_LINE=' + ([regex]::Matches($new, [regex]::Escape($a1))).Count)
