# perpl-api-read 1.0.2
# Read-only reader of the Prefect API on perpl-prefect (127.0.0.1:4200/api).
# Default mode (no arguments) prints the full report: deployments with ids,
# paths and entrypoints, run counters by state, and RUNNING runs created since
# 2026-12-24 so orphaned runs can be found by name.
# The runner always passes empty args; verb mode exists for manual use only.
# Verbs: health, deployments, counts, running, all (default).
# Allowed endpoints are a fixed table. No writable call, no state change.
# This script never prints the auth string; only its length is reported.
# Auth scheme is HTTP Basic over the env auth string (Prefect form admin:pass);
# the string is base64-encoded into the header and never printed.

$ErrorActionPreference = 'Continue'

$script:Fail = 0
$script:Tok = ''
$script:Base = ''
$script:DeployCount = -1
$script:CountOk = -1
$script:RunCount = -1

# Report lines must reach stdout, so the Show-* functions never return values:
# a returned value would be captured by the caller together with every line the
# function emitted, and the lines would vanish into the SUMMARY row.

function Get-AuthToken {
    $t = $env:PREFECT_API_AUTH_STRING
    if (-not $t) { $t = $env:PREFECT_SERVER_API_AUTH_STRING }
    return [string]$t
}

function Mask-Text {
    param([string]$Text)
    if (-not $Text) { return '' }
    if ($script:Tok.Length -ge 8) { return $Text.Replace($script:Tok, '***') }
    return $Text
}

function ConvertTo-UtcStamp {
    param($Value)
    if ($Value -is [datetime]) { return $Value.ToUniversalTime() }
    $parsed = [datetime]::MinValue
    $ok = [datetime]::TryParse([string]$Value, [Globalization.CultureInfo]::InvariantCulture, [Globalization.DateTimeStyles]::AdjustToUniversal, [ref]$parsed)
    if ($ok) { return $parsed }
    return [datetime]::MinValue
}

function Format-Stamp {
    param($Value)
    $stamp = ConvertTo-UtcStamp $Value
    if ($stamp -eq [datetime]::MinValue) { return [string]$Value }
    return $stamp.ToString('yyyy-MM-ddTHH:mm:ssZ')
}

function Invoke-Api {
    param(
        [string]$Method,
        [string]$Path,
        $Body = $null
    )
    $url = $script:Base + $Path
    $b64 = [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes([string]$script:Tok))
    $hdr = @{ 'Authorization' = ('Basic ' + $b64) }
    $q = @{
        Uri             = $url
        Method          = $Method
        Headers         = $hdr
        UseBasicParsing = $true
        TimeoutSec      = 30
    }
    if ($Body -ne $null) {
        $q['Body'] = ConvertTo-Json -InputObject $Body -Depth 12 -Compress
        $q['ContentType'] = 'application/json'
    }
    try {
        $data = Invoke-RestMethod @q
        return @{ ok = $true; code = 200; data = $data }
    } catch {
        $code = 0
        try {
            if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
        } catch { $code = 0 }
        $msg = Mask-Text ([string]$_.Exception.Message)
        return @{ ok = $false; code = $code; err = $msg }
    }
}

function Show-Health {
    $r = Invoke-Api -Method 'GET' -Path '/health'
    if ($r.ok) {
        Write-Output ('HEALTH code=200 public=yes')
        return
    }
    Write-Output ('HEALTH code=' + $r.code + ' public=no')
    return
}

function Show-Deployments {
    $tries = @(
        @{ M = 'GET'; P = '/deployments'; B = $null },
        @{ M = 'POST'; P = '/deployments/filter'; B = @{ deployments = @{}; limit = 200; sort = 'NAME_ASC' } },
        @{ M = 'POST'; P = '/deployments/filter'; B = @{ limit = 200; sort = 'NAME_ASC' } }
    )
    foreach ($t in $tries) {
        $r = Invoke-Api -Method $t.M -Path $t.P -Body $t.B
        if ($r.ok) {
            $items = @($r.data)
            Write-Output ('ENDPOINT deployments ' + $t.M + ' ' + $t.P + ' rows=' + $items.Count)
            foreach ($d in $items) {
                Write-Output ('DEP id=' + [string]$d.id + ' name=' + [string]$d.name + ' pool=' + [string]$d.work_pool_name + ' entrypoint=' + [string]$d.entrypoint + ' path=' + [string]$d.path + ' paused=' + [string]$d.paused)
            }
            $script:DeployCount = $items.Count
            return
        }
        Write-Output ('TRYFAIL deployments ' + $t.M + ' ' + $t.P + ' code=' + $r.code)
    }
    $script:Fail++
    Write-Output 'DEPLOYMENTS unavailable'
    return
}

function Show-Counts {
    $ok = 0
    foreach ($ty in @('PENDING', 'RUNNING', 'SCHEDULED', 'COMPLETED', 'FAILED', 'CRASHED')) {
        $body = @{ flow_runs = @{ state = @{ type = @{ any_ = @($ty) } } } }
        $r = Invoke-Api -Method 'POST' -Path '/flow_runs/count' -Body $body
        if ($r.ok -and $r.data -ne $null) {
            Write-Output ('COUNT type=' + $ty + ' n=' + [string]$r.data + ' src=count')
            $ok++
        } else {
            Write-Output ('COUNT type=' + $ty + ' na code=' + $r.code)
        }
    }
    if ($ok -eq 0) { $script:Fail++ }
    $script:CountOk = $ok
    return
}

function Show-Running {
    $body = @{ flow_runs = @{ state = @{ type = @{ any_ = @('RUNNING') } } }; limit = 200; sort = 'START_TIME_DESC' }
    $r = Invoke-Api -Method 'POST' -Path '/flow_runs/filter' -Body $body
    if (-not $r.ok) {
        $script:Fail++
        Write-Output ('RUNNING unavailable code=' + $r.code)
        return
    }
    $items = @($r.data)
    Write-Output ('RUNNING total=' + $items.Count)
    $n = 0
    $cut = [datetime]::SpecifyKind([datetime]::ParseExact('2026-12-24T00:00:00', 'yyyy-MM-ddTHH:mm:ss', [Globalization.CultureInfo]::InvariantCulture), [DateTimeKind]::Utc)
    foreach ($f in $items) {
        # created comes back as a parsed DateTime, not as text: compare stamps,
        # never strings, otherwise every run looks older than the cut-off date.
        if ((ConvertTo-UtcStamp $f.created) -ge $cut) {
            $n++
            Write-Output ('RUN name=' + [string]$f.name + ' id=' + [string]$f.id + ' created=' + (Format-Stamp $f.created) + ' start=' + (Format-Stamp $f.start_time) + ' state=' + [string]$f.state.name + ' deployment=' + [string]$f.deployment_id + ' pool=' + [string]$f.work_pool_name)
        }
    }
    Write-Output ('RUNNING since=2026-12-24 n=' + $n)
    $script:RunCount = $n
    return
}

$tok = Get-AuthToken
if (-not $tok) {
    Write-Output 'AUTH missing=1 code=2'
    exit 2
}
$script:Tok = $tok

$apiUrl = $env:PREFECT_API_URL
if (-not $apiUrl) { $apiUrl = 'http://127.0.0.1:4200/api' }
$script:Base = $apiUrl.TrimEnd('/')

Write-Output ('API url=' + $script:Base + ' auth_len=' + $script:Tok.Length)

$verb = 'all'
if ($args.Count -gt 0) { $verb = [string]$args[0] }
$allowed = @('all', 'health', 'deployments', 'counts', 'running')
if ($allowed -notcontains $verb) {
    Write-Output ('REJECT-ALLOWLIST verb=' + $verb + ' code=4')
    exit 4
}

if ($verb -eq 'all' -or $verb -eq 'health') { Show-Health }
if ($verb -eq 'all' -or $verb -eq 'deployments') { Show-Deployments }
if ($verb -eq 'all' -or $verb -eq 'counts') { Show-Counts }
if ($verb -eq 'all' -or $verb -eq 'running') { Show-Running }

$ok = 0
if ($script:Fail -eq 0) { $ok = 1 }
Write-Output ('SUMMARY deployments=' + $script:DeployCount + ' counts_ok=' + $script:CountOk + ' running_since=' + $script:RunCount)
Write-Output ('RESULT ok=' + $ok + ' fails=' + $script:Fail)

if ($script:Fail -gt 0) { exit 3 }
exit 0
