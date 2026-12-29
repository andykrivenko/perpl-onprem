# perpl-health-check.ps1 - one live probe per stack component (debt D36).
#
# Purpose: a single health check of the whole stack, run by a human or by a
# smoke step after a service restart. Every component gets exactly one live
# probe; the verdict is the probe result, not a self-report.
#
# Components and probes:
#   services  - five stack services via Get-Service: Running + Automatic
#   engine    - TCP connect to 127.0.0.1:4096 (opencode serve)
#   keychain  - agentsecrets doctor under the pplx_svc profile, exit code only
#   form      - GET /status on 127.0.0.1:8702, present list vs expected names
#   github    - GITHUB_REPO_TOKEN from the vault: length and liveness HTTP only
#   bridge    - GET 127.0.0.1:8099/mcp, codes 200/401/403/405 mean alive
#   prefect   - GET 127.0.0.1:4200/api/health, same code set
#   ngrok     - public tunnel URL must answer 401 (closed ingress)
#
# Rules:
#   - no secret value is printed, written to the log or put into the report,
#     and no fragment of a value either: the github probe reports length and
#     the liveness verdict only, nothing else leaves the child process;
#   - the expected key set comes from the form module on disk
#     (catalog\agentsecrets-webinput\flow.py, KEY_NAMES), so no second list
#     is kept; a drift between the module and the running form is its own line;
#   - the same module names the optional keys (OPTIONAL_NAMES): a missing
#     required name is red, a missing optional name is an info line, because
#     no stack service reads those keys at start or in work;
#   - missing component is red, not skipped: an unproven stack is not healthy.
#
# Exit codes: 0 green, 1 red, 2 configuration error.
#
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\perpl-health-check.ps1
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\perpl-health-check.ps1 -SkipGithub

param(
    [string]$Root = 'C:\Perpl_onprem',
    [string[]]$ServiceNames = @('perpl-engine', 'perpl-bridge', 'perpl-worker', 'perpl-prefect', 'ngrok'),
    [int]$EnginePort = 4096,
    [string]$BridgeUrl = 'http://127.0.0.1:8099/mcp',
    [string]$PrefectUrl = 'http://127.0.0.1:4200/api/health',
    [string]$NgrokApi = 'http://127.0.0.1:4040/api/tunnels',
    [string]$FormUrl = 'http://127.0.0.1:8702',
    [string]$SvcProfile = 'C:\Users\pplx_svc',
    [switch]$SkipGithub,
    [switch]$Quiet
)

$ErrorActionPreference = 'Continue'

if ([string]::IsNullOrWhiteSpace($Root) -or -not (Test-Path $Root)) {
    Write-Output ('HEALTH config_error root_absent=' + $Root)
    exit 2
}
if ($ServiceNames.Count -lt 1) {
    Write-Output 'HEALTH config_error service_list_empty'
    exit 2
}

$logDir = Join-Path $Root 'logs'
if (-not (Test-Path $logDir)) {
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
}
$logFile = Join-Path $logDir 'perpl-health-check.log'
$asBin = Join-Path $SvcProfile '.agentsecrets\bin\agentsecrets.exe_3.4.0'
$asCliDir = Join-Path $Root 'state\ascli'
$flowFile = Join-Path $Root 'catalog\agentsecrets-webinput\flow.py'
$checks = New-Object System.Collections.ArrayList

function Write-HealthLine {
    param([string]$Name, [bool]$Ok, [string]$Detail)
    $verdict = 'red'
    if ($Ok) { $verdict = 'green' }
    $line = (Get-Date).ToString('yyyy-MM-ddTHH:mm:ss') + ' ' + $verdict + ' ' + $Name + ' ' + $Detail
    [void]$checks.Add([ordered]@{ name = $Name; green = $Ok; detail = $Detail })
    Add-Content -Path $logFile -Value $line
    if (-not $Quiet) { Write-Output ('HEALTH ' + $verdict + ' ' + $Name + ' ' + $Detail) }
}

function Get-ProcCount {
    param([string]$ProcName)
    try { return @(Get-Process -Name $ProcName -ErrorAction SilentlyContinue).Count } catch { return -1 }
}

function Test-TcpPort {
    param([int]$Port, [int]$TimeoutMs = 2000)
    $client = New-Object Net.Sockets.TcpClient
    try {
        return $client.ConnectAsync('127.0.0.1', $Port).Wait($TimeoutMs)
    } catch {
        return $false
    } finally {
        try { $client.Close() } catch { }
    }
}

function Get-HttpCode {
    param([string]$Url)
    try {
        $r = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 10 -UserAgent 'perpl-health-check/1.0'
        return [int]$r.StatusCode
    } catch {
        if ($_.Exception.Response) {
            try { return [int]$_.Exception.Response.StatusCode } catch { return -1 }
        }
        return -1
    }
}

function Get-HttpBody {
    param([string]$Url, [int]$TimeoutSec = 20)
    try {
        $r = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec $TimeoutSec -UserAgent 'perpl-health-check/1.0'
        return @{ code = [int]$r.StatusCode; body = [string]$r.Content }
    } catch {
        $code = -1
        if ($_.Exception.Response) {
            try { $code = [int]$_.Exception.Response.StatusCode } catch { $code = -1 }
        }
        return @{ code = $code; body = '' }
    }
}

# 1. Services: present, Running, Automatic.
foreach ($name in $ServiceNames) {
    $svc = Get-Service -Name $name -ErrorAction SilentlyContinue
    if (-not $svc) {
        Write-HealthLine -Name ('service:' + $name) -Ok $false -Detail 'absent'
        continue
    }
    $state = [string]$svc.Status
    $start = [string]$svc.StartType
    $ok = (($state -eq 'Running') -and ($start -eq 'Automatic'))
    Write-HealthLine -Name ('service:' + $name) -Ok $ok -Detail ('state=' + $state + ' start=' + $start)
}

# 2. Engine: the port is the fact, the process count is a reference only.
$engineOk = Test-TcpPort -Port $EnginePort
Write-HealthLine -Name 'engine' -Ok $engineOk -Detail ('tcp_' + $EnginePort + '=' + $engineOk + ' proc_opencode=' + (Get-ProcCount 'opencode'))

# 3. Keychain: agentsecrets doctor under the service profile, exit code only.
if (-not (Test-Path $asBin)) {
    Write-HealthLine -Name 'keychain' -Ok $false -Detail ('cli_absent=' + $asBin)
} else {
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $asBin
    $psi.Arguments = 'doctor'
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.CreateNoWindow = $true
    if (Test-Path $asCliDir) { $psi.WorkingDirectory = $asCliDir }
    $psi.EnvironmentVariables['USERPROFILE'] = $SvcProfile
    $psi.EnvironmentVariables['HOME'] = $SvcProfile
    $psi.EnvironmentVariables['APPDATA'] = (Join-Path $SvcProfile 'AppData\Roaming')
    $psi.EnvironmentVariables['LOCALAPPDATA'] = (Join-Path $SvcProfile 'AppData\Local')
    $rc = -1
    try {
        $p = [System.Diagnostics.Process]::Start($psi)
        $null = $p.StandardOutput.ReadToEnd()
        $null = $p.StandardError.ReadToEnd()
        $p.WaitForExit(240000) | Out-Null
        $rc = $p.ExitCode
    } catch {
        $rc = -1
    }
    Write-HealthLine -Name 'keychain' -Ok ($rc -eq 0) -Detail ('doctor_rc=' + $rc)
}

# 4. Form 8702: present list against the expected names from the module on disk.
$form = Get-HttpBody -Url ($FormUrl + '/status') -TimeoutSec 60
if ($form.code -ne 200) {
    Write-HealthLine -Name 'form:status' -Ok $false -Detail ('http=' + $form.code)
} else {
    $present = @()
    $serverExpected = @()
    $parsed = $true
    try {
        $j = $form.body | ConvertFrom-Json
        $present = @($j.present | Where-Object { $_ })
        $serverExpected = @($j.expected | Where-Object { $_ })
    } catch {
        $parsed = $false
    }
    if (-not $parsed) {
        Write-HealthLine -Name 'form:status' -Ok $false -Detail 'http_200_unparsed'
    } else {
        $diskExpected = @()
        if (-not (Test-Path $flowFile)) {
            Write-HealthLine -Name 'form:expected_source' -Ok $false -Detail ('flow_absent=' + $flowFile)
        } else {
            $text = Get-Content -Path $flowFile -Raw
            $block = [regex]::Match($text, '(?s)KEY_NAMES\s*=\s*\[(.*?)\]')
            if (-not $block.Success) {
                Write-HealthLine -Name 'form:expected_source' -Ok $false -Detail 'key_names_block_absent'
            } else {
                foreach ($m in [regex]::Matches($block.Groups[1].Value, '"([A-Z0-9_]+)"')) {
                    $diskExpected += $m.Groups[1].Value
                }
                if ($diskExpected.Count -eq 0) {
                    Write-HealthLine -Name 'form:expected_source' -Ok $false -Detail 'key_names_empty'
                }
            }
        }
        # Optional names live in the same module: an absent optional key is an
        # info line, not a red one, because no stack service reads those keys.
        $diskOptional = @()
        if ($diskExpected.Count -gt 0) {
            $optBlock = [regex]::Match($text, '(?s)OPTIONAL_NAMES\s*=\s*\[(.*?)\]')
            if (-not $optBlock.Success) {
                Write-HealthLine -Name 'form:optional_source' -Ok $false -Detail 'optional_names_block_absent'
            } else {
                foreach ($m in [regex]::Matches($optBlock.Groups[1].Value, '"([A-Z0-9_]+)"')) {
                    $diskOptional += $m.Groups[1].Value
                }
                $strangers = @($diskOptional | Where-Object { $diskExpected -notcontains $_ })
                if ($strangers.Count -gt 0) {
                    Write-HealthLine -Name 'form:optional_source' -Ok $false -Detail ('not_in_key_names=' + ($strangers -join ','))
                }
            }
        }
        if ($diskExpected.Count -gt 0) {
            $required = @($diskExpected | Where-Object { $diskOptional -notcontains $_ })
            $missing = @($required | Where-Object { $present -notcontains $_ })
            $ok = ($missing.Count -eq 0)
            $detail = 'required=' + $required.Count + ' expected=' + $diskExpected.Count + ' present=' + $present.Count
            if (-not $ok) { $detail = $detail + ' missing=' + ($missing -join ',') }
            Write-HealthLine -Name 'form:status' -Ok $ok -Detail $detail

            $optAbsent = @($diskOptional | Where-Object { $present -notcontains $_ })
            if ($optAbsent.Count -gt 0) {
                Write-HealthLine -Name 'form:optional_absent' -Ok $true -Detail ('count=' + $optAbsent.Count + ' names=' + ($optAbsent -join ','))
            }

            $extra = @($present | Where-Object { $diskExpected -notcontains $_ })
            if ($extra.Count -gt 0) {
                Write-HealthLine -Name 'form:extra' -Ok $true -Detail ('beyond_expected=' + ($extra -join ','))
            }

            $drift = @()
            foreach ($n in $serverExpected) { if ($diskExpected -notcontains $n) { $drift += $n } }
            foreach ($n in $diskExpected) { if ($serverExpected -notcontains $n) { $drift += $n } }
            if ($drift.Count -gt 0) {
                Write-HealthLine -Name 'form:expected_drift' -Ok $false -Detail ('names=' + (($drift | Sort-Object -Unique) -join ','))
            }
        }
    }
}

# 5. GitHub token: liveness and a fingerprint that is not a value.
if (-not $SkipGithub) {
    if (-not (Test-Path $asBin)) {
        Write-HealthLine -Name 'github_token' -Ok $false -Detail ('cli_absent=' + $asBin)
    } else {
        $childText = @'
$t = $env:GITHUB_REPO_TOKEN
if ([string]::IsNullOrEmpty($t)) { Write-Output 'NO_TOKEN'; exit 0 }
$len = $t.Length
$code = -3
try {
    $h = @{ Authorization = ('Bearer ' + $t); 'User-Agent' = 'perpl-health-check/1.0' }
    $r = Invoke-WebRequest -Uri 'https://api.github.com/user' -UseBasicParsing -TimeoutSec 15 -Headers $h
    $code = [int]$r.StatusCode
} catch {
    if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode } else { $code = -3 }
}
Write-Output ('LEN=' + $len + ' HTTP=' + $code)
'@
        # Inline child script: no temp file and no quoting of a path, so the
        # probe cannot fail on a space in a profile name. The vault binary has
        # a versioned name (agentsecrets.exe_3.4.0) and Windows PowerShell 5.1
        # refuses to start such a file with the call operator, so the wrapper is
        # started through cmd.exe, where the quoted path works as a whole.
        $b64 = [Convert]::ToBase64String([System.Text.Encoding]::Unicode.GetBytes($childText))
        $out = ''
        $wrapRc = -1
        try {
            $line = '"' + $asBin + '" env -- powershell -NoProfile -NonInteractive -EncodedCommand ' + $b64
            $out = (& cmd.exe /d /s /c $line 2>&1 | Out-String).Trim()
            $wrapRc = $LASTEXITCODE
        } catch {
            $out = 'CHILD_ERROR'
        }
        $line = ''
        foreach ($l in $out.Split("`n")) {
            if ($l.Trim().StartsWith('LEN=') -or $l.Trim().StartsWith('NO_TOKEN')) { $line = $l.Trim() }
        }
        if ($line -eq 'NO_TOKEN') {
            Write-HealthLine -Name 'github_token' -Ok $false -Detail 'absent_in_vault'
        } elseif ($line -eq '') {
            Write-HealthLine -Name 'github_token' -Ok $false -Detail ('probe_no_answer rc=' + $wrapRc)
        } else {
            $code = -3
            $m = [regex]::Match($line, 'HTTP=(-?\d+)')
            if ($m.Success) { $code = [int]$m.Groups[1].Value }
            $ok = ($code -eq 200)
            $state = 'unknown'
            if ($code -eq 200) { $state = 'alive' } elseif ($code -eq 401) { $state = 'dead' }
            Write-HealthLine -Name 'github_token' -Ok $ok -Detail ($line.Replace('HTTP=', 'state=' + $state + ' http='))
        }
    }
}

# 6. Bridge: codes 200/401/403/405 mean the listener is alive.
$bridgeCode = Get-HttpCode -Url $BridgeUrl
$bridgeOk = ($bridgeCode -in @(200, 401, 403, 405))
Write-HealthLine -Name 'bridge' -Ok $bridgeOk -Detail ('http=' + $bridgeCode)

# 7. Prefect API: same code set as the bridge.
$prefectCode = Get-HttpCode -Url $PrefectUrl
$prefectOk = ($prefectCode -in @(200, 401, 403, 405))
Write-HealthLine -Name 'prefect' -Ok $prefectOk -Detail ('http=' + $prefectCode)

# 8. ngrok: public ingress must be closed, so the public URL answers 401.
$tunnelUrl = ''
try {
    $tr = Invoke-WebRequest -Uri $NgrokApi -UseBasicParsing -TimeoutSec 5
    $tunnels = @(($tr.Content | ConvertFrom-Json).tunnels)
    foreach ($t in $tunnels) {
        if ($t.public_url -and -not $tunnelUrl) { $tunnelUrl = [string]$t.public_url }
    }
    if (-not $tunnelUrl -and $tunnels.Count -gt 0) { $tunnelUrl = [string]$tunnels[0].public_url }
} catch {
    $tunnelUrl = ''
}
if ($tunnelUrl -eq '') {
    Write-HealthLine -Name 'ngrok' -Ok $false -Detail 'no_tunnel'
} else {
    $pubCode = Get-HttpCode -Url $tunnelUrl
    Write-HealthLine -Name 'ngrok' -Ok ($pubCode -eq 401) -Detail ('public_http=' + $pubCode + ' tunnels=' + $tunnels.Count)
}

# Summary: one machine-readable line and the exit code.
$red = @($checks | Where-Object { -not $_.green })
$green = ($red.Count -eq 0)
$summary = [ordered]@{
    ts = (Get-Date).ToUniversalTime().ToString('o')
    green = $green
    checks = $checks
    red = @($red | ForEach-Object { $_.name })
}
Add-Content -Path $logFile -Value ('HEALTH summary ' + ($summary | ConvertTo-Json -Depth 5 -Compress))
Write-Output ('HEALTH summary green=' + $green + ' checks=' + $checks.Count + ' red=' + $red.Count)
if ($green) { exit 0 }
exit 1
