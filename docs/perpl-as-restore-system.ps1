<#
.SYNOPSIS
    Perpl_onprem - fallback: run the vault login in the SYSTEM context through PsExec.
.DESCRIPTION
    This is the second variant, used only if the doctor-then-login sequence does
    not put the session into the service account store. The login runs in the
    SYSTEM context, so the CLI talks to the SYSTEM daemon without a restart
    window in the middle of the login.

    Sequence:
      0. checks: elevation, login script present, credential store path present;
      1. PsTools package: download only if PsExec64.exe is not present yet,
         unpack into the tools folder, report size and SHA256 of the package;
      2. verification: Authenticode signature of PsExec64.exe must be Valid and
         the signer must be Microsoft Corporation; an optional expected SHA256 of
         the executable can be pinned with -ExpectedSha256. A failed check stops
         the script before any launch;
      3. launch: psexec -s -i runs the login script in the SYSTEM context with
         -SkipDoctor, so nothing restarts the daemon while the login works;
         the operator types email and password in that console window;
      4. post checks: exactly one daemon and it belongs to SYSTEM; a fresh record
         in the system profile credential store; audit log times reported;
      5. summary line LOGIN OK or LOGIN FAIL <reason>.
    No secret is stored in this script.
    Requires an elevated PowerShell.
#>
[CmdletBinding()]
param(
    [string]$WorkDir = 'C:\Perpl_onprem\state\tools\pstools',
    [string]$Url = 'https://download.sysinternals.com/files/PSTools.zip',
    [string]$ExpectedSha256 = '',
    [string]$LoginScript = 'C:\Perpl_onprem\state\ops\as-restore-login.ps1',
    [string]$LogPath = 'C:\Perpl_onprem\logs\as-restore-system.log',
    [string]$ServiceName = 'AgentSecretsKeychain',
    [string]$SystemStore = 'C:\Windows\System32\config\systemprofile\AppData\Local\Microsoft\Credentials',
    [string]$SignerMustContain = 'Microsoft Corporation'
)

$ErrorActionPreference = 'Stop'

function Say([string]$m) {
    $line = (Get-Date).ToString('yyyy-MM-dd HH:mm:ss') + ' ' + $m
    Write-Host $m
    try { Add-Content -Path $LogPath -Value $line -Encoding UTF8 } catch { }
}

function Fail([string]$m, [int]$c) {
    Say ('LOGIN FAIL ' + $m)
    exit $c
}

function Get-Daemons {
    $res = @()
    foreach ($p in Get-CimInstance Win32_Process -Filter "Name='keychain-auth.exe'") {
        $owner = 'unknown'
        try {
            $o = Invoke-CimMethod -InputObject $p -MethodName GetOwner
            if ($o.User) { $owner = $o.Domain + '\' + $o.User }
        } catch { }
        $res += [pscustomobject]@{ Pid = [int]$p.ProcessId; Owner = $owner }
    }
    return $res
}

Say 'step 0 checks'
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Fail 'elevation-required' 5
}
if (-not (Test-Path $LoginScript)) { Fail 'login-script-missing' 2 }
$svc = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
if (-not $svc) { Fail 'service-missing' 2 }
Say ('service status ' + $svc.Status)
Say ('login script ' + $LoginScript)
Say ('system store ' + $SystemStore)

Say 'step 1 PsTools package'
if (-not (Test-Path $WorkDir)) { New-Item -ItemType Directory -Force -Path $WorkDir | Out-Null }
$exe = Join-Path $WorkDir 'PsExec64.exe'
$zip = Join-Path $WorkDir 'PSTools.zip'
if (Test-Path $exe) {
    Say ('PsExec64.exe already present ' + (Get-Item $exe).Length + ' bytes')
} else {
    if (-not (Test-Path $zip)) {
        Say ('download ' + $Url)
        try {
            Invoke-WebRequest -Uri $Url -OutFile $zip -UseBasicParsing -TimeoutSec 300
        } catch {
            Fail ('download-failed ' + $_.Exception.Message + ' ; if there is no internet, put PSTools.zip into ' + $WorkDir + ' by hand and run the script again, it picks the package up from there') 2
        }
    } else {
        Say 'package already downloaded'
    }
    $zi = Get-Item $zip
    $zh = (Get-FileHash -Path $zip -Algorithm SHA256).Hash.ToLower()
    Say ('package ' + $zi.Length + ' bytes sha256 ' + $zh)
    Say 'unpack'
    try {
        Expand-Archive -Path $zip -DestinationPath $WorkDir -Force
    } catch {
        Fail ('unpack-failed ' + $_.Exception.Message) 2
    }
    if (-not (Test-Path $exe)) { Fail 'psexec-missing-after-unpack' 2 }
    Say ('PsExec64.exe ' + (Get-Item $exe).Length + ' bytes')
}

Say 'step 2 verification of the executable'
$h = (Get-FileHash -Path $exe -Algorithm SHA256).Hash.ToLower()
Say ('PsExec64.exe sha256 ' + $h)
if ($ExpectedSha256 -ne '') {
    if ($h -ne $ExpectedSha256.ToLower()) { Fail 'hash-mismatch' 4 }
    Say 'pinned hash matches'
} else {
    Say 'no pinned hash given, relying on the vendor signature below'
}
$sig = Get-AuthenticodeSignature -FilePath $exe
Say ('signature status ' + $sig.Status)
if ($sig.SignerCertificate) {
    Say ('signer ' + $sig.SignerCertificate.Subject)
    Say ('thumbprint ' + $sig.SignerCertificate.Thumbprint)
}
if ($sig.Status -ne 'Valid') { Fail 'signature-not-valid' 4 }
if (-not $sig.SignerCertificate) { Fail 'signer-absent' 4 }
if ($sig.SignerCertificate.Subject -notlike ('*' + $SignerMustContain + '*')) { Fail 'signer-not-microsoft' 4 }
Say 'verification passed'

Say 'step 3a session where the login window must appear'
$sessionId = (Get-Process -Id $PID).SessionId
Say ('this process runs in session ' + $sessionId)
$sessionOk = $false
$qlines = @()
try { $qlines = @(& query.exe session 2>$null) } catch { $qlines = @() }
if ($qlines.Count -gt 0) {
    $sid = $sessionId.ToString()
    foreach ($line in $qlines) {
        $parts = @((($line -replace '\s+', ' ').Trim()) -split ' ')
        if (($parts -contains 'Active') -and ($parts -contains $sid)) { $sessionOk = $true }
    }
    if (-not $sessionOk) { Fail ('active-session-not-found ' + $sid) 5 }
    Say ('session list confirms an active session ' + $sid)
} else {
    Say 'session list is unavailable, trusting the session of this process'
}
Say 'step 3b login in the SYSTEM context'
Say 'a console window will open; enter your AgentSecrets email and password there'
Say 'the password is not displayed and is not written to any log'
$loginStart = Get-Date
$psexecArgs = @('-accepteula', '-s', '-i', $sessionId.ToString(), 'powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $LoginScript, '-SkipDoctor')
Say ('launch: psexec -s -i ' + $sessionId + ' powershell -NoProfile -ExecutionPolicy Bypass -File ' + $LoginScript + ' -SkipDoctor')
$LASTEXITCODE = $null
& $exe @psexecArgs
if ($null -eq $LASTEXITCODE) { Fail 'psexec-not-launched' 3 }
$rc = [int]$LASTEXITCODE
Say ('psexec exit code ' + $rc)
if ($rc -ne 0) { Fail ('login-script-exit-' + $rc) 3 }

Say 'step 4 post checks'
$d = @(Get-Daemons)
Say ('daemon count ' + $d.Count)
foreach ($x in $d) { Say ('pid ' + $x.Pid + ' owner ' + $x.Owner) }
if ($d.Count -ne 1) { Fail 'daemon-not-sole-after-login' 8 }
if ($d[0].Owner -notlike '*\SYSTEM') { Fail 'daemon-owner-not-system' 8 }

$fresh = $null
if (Test-Path $SystemStore) {
    $fresh = Get-ChildItem -Path $SystemStore -File -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
}
if ($null -eq $fresh) { Fail 'system-store-empty' 8 }
Say ('system store newest ' + $fresh.Name + ' ' + $fresh.Length + ' bytes ' + $fresh.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss'))
if ($fresh.LastWriteTime -lt $loginStart) { Fail 'system-store-not-written' 8 }
Say 'post check passed: session record is in the system profile store'

foreach ($p in @(
    'C:\Windows\System32\config\systemprofile\AppData\Local\keychain-auth\audit.log',
    'C:\Users\pplx_svc\AppData\Local\keychain-auth\audit.log')) {
    if (Test-Path $p) {
        Say ('audit ' + $p + ' ' + (Get-Item $p).LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss'))
    } else {
        Say ('audit ' + $p + ' absent')
    }
}

Say 'step 5 summary'
Say 'LOGIN OK'
exit 0
