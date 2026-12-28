# perpl-api-read 1.0.1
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
        return 1
    }
    Write-Output ('HEALTH code=' + $r.code + ' public=no')
    return 0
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
            return $items.Count
        }
        Write-Output ('TRYFAIL deployments ' + $t.M + ' ' + $t.P + ' code=' + $r.code)
    }
    $script:Fail++
    Write-Output 'DEPLOYMENTS unavailable'
    return -1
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
    return $ok
}

function Show-Running {
    $body = @{ flow_runs = @{ state = @{ type = @{ any_ = @('RUNNING') } } }; limit = 200; sort = 'START_TIME_DESC' }
    $r = Invoke-Api -Method 'POST' -Path '/flow_runs/filter' -Body $body
    if (-not $r.ok) {
        $script:Fail++
        Write-Output ('RUNNING unavailable code=' + $r.code)
        return -1
    }
    $items = @($r.data)
    Write-Output ('RUNNING total=' + $items.Count)
    $n = 0
    foreach ($f in $items) {
        $created = [string]$f.created
        if ($created -ge '2026-12-24T00:00:00') {
            $n++
            Write-Output ('RUN name=' + [string]$f.name + ' id=' + [string]$f.id + ' created=' + $created + ' start=' + [string]$f.start_time + ' state=' + [string]$f.state.name + ' deployment=' + [string]$f.deployment_id + ' pool=' + [string]$f.work_pool_name)
        }
    }
    Write-Output ('RUNNING since=2026-12-24 n=' + $n)
    return $n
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

$deployCount = -1
$runCount = -1
$countOk = -1

if ($verb -eq 'all' -or $verb -eq 'health') { [void](Show-Health) }
if ($verb -eq 'all' -or $verb -eq 'deployments') { $deployCount = Show-Deployments }
if ($verb -eq 'all' -or $verb -eq 'counts') { $countOk = Show-Counts }
if ($verb -eq 'all' -or $verb -eq 'running') { $runCount = Show-Running }

$ok = 0
if ($script:Fail -eq 0) { $ok = 1 }
Write-Output ('SUMMARY deployments=' + $deployCount + ' counts_ok=' + $countOk + ' running_since=' + $runCount)
Write-Output ('RESULT ok=' + $ok + ' fails=' + $script:Fail)

if ($script:Fail -gt 0) { exit 3 }
exit 0
