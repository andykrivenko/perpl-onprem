# perpl-s0-snapshot 1.0.0
# S0 snapshot for the Perpl_onprem stabilization plan: read-only fixation of node state.
# Writes only under C:\Perpl_onprem\state\s0\<UTC date>\ ; no service, task, ngrok or config changes.
# Text outputs are UTF-8 without BOM; this file itself is pure ASCII.
# Exit codes: 0 captured and verified, 3 verification mismatch, 4 fatal error.

$ErrorActionPreference = 'Stop'
$Root = 'C:\Perpl_onprem'
$Day = (Get-Date).ToUniversalTime().ToString('yyyy-MM-dd')
$Snap = Join-Path (Join-Path $Root 'state\s0') $Day
$TaskRoot = 'C:\Windows\System32\Tasks'
$SvcNames = @('perpl-engine','perpl-bridge','perpl-limit','perpl-prefect','perpl-worker','ngrok','AgentSecretsPostgres','AgentSecretsAPI','AgentSecretsOpaque','AgentSecretsKeychain')
$ReqBins = @('nssm.exe','node.exe','prefect.exe','perpl-vault.cmd','runner.js')

function NowUtc { (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ') }

function Write-Utf8 {
    param([string]$Path, [string]$Text)
    $enc = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, $Text, $enc)
}

function Get-Sha([string]$Path) { (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToUpper() }

$Entries = New-Object System.Collections.ArrayList
$Refusals = New-Object System.Collections.ArrayList
$Slices = [ordered]@{}

function Add-Entry {
    param([string]$Slice, [string]$Full, [string]$Source, [string]$Command)
    $fi = Get-Item -LiteralPath $Full
    [void]$Entries.Add([pscustomobject]@{
        slice       = $Slice
        file        = $Full
        relative    = $Full.Substring($Snap.Length + 1)
        source      = $Source
        command     = $Command
        captured_at = (NowUtc)
        size        = $fi.Length
        sha256      = (Get-Sha $Full)
    })
}

function Add-Refusal {
    param([string]$Slice, [string]$File, [string]$Reason)
    [void]$Refusals.Add([pscustomobject]@{ slice = $Slice; file = $File; reason = $Reason; captured_at = (NowUtc) })
}

function Get-Tag {
    param([string]$Text, [string]$Tag)
    $m = [regex]::Match($Text, '<' + $Tag + '>([^<]*)</' + $Tag + '>')
    if ($m.Success) { return $m.Groups[1].Value }
    return ''
}

function Get-CimSafe([string]$Filter) {
    try { return (Get-CimInstance Win32_Service -Filter $Filter -ErrorAction Stop) } catch { return $null }
}

try {
    foreach ($d in @('api','services','processes','tasks','tasks\xml','binaries','configs')) {
        $p = Join-Path $Snap $d
        if (-not (Test-Path -LiteralPath $p)) { [void](New-Item -ItemType Directory -Path $p -Force) }
    }
    $existing = Join-Path $Snap 'manifest.json'
    if (Test-Path -LiteralPath $existing) {
        Write-Output ('S0-SNAPSHOT REFUSED existing snapshot is never overwritten: ' + $existing)
        exit 4
    }

    # Slice services: sc qc, sc queryex, and Win32_Service summary for ten known services.
    $svcDir = Join-Path $Snap 'services'
    $svcRows = New-Object System.Collections.ArrayList
    foreach ($n in $SvcNames) {
        $qc = Join-Path $svcDir ($n + '-qc.txt')
        Write-Utf8 $qc ((& sc.exe qc $n 2>&1 | Out-String))
        Add-Entry 'services' $qc ('sc.exe qc ' + $n) ('sc.exe qc ' + $n)
        $qe = Join-Path $svcDir ($n + '-queryex.txt')
        Write-Utf8 $qe ((& sc.exe queryex $n 2>&1 | Out-String))
        Add-Entry 'services' $qe ('sc.exe queryex ' + $n) ('sc.exe queryex ' + $n)
        $w = Get-CimSafe ("Name='" + $n + "'")
        if ($null -eq $w) {
            [void]$svcRows.Add([pscustomobject]@{ name = $n; state = 'ABSENT'; start_mode = ''; account = ''; pid = ''; path = '' })
        } else {
            [void]$svcRows.Add([pscustomobject]@{ name = $w.Name; state = $w.State; start_mode = $w.StartMode; account = $w.StartName; pid = $w.ProcessId; path = $w.PathName })
        }
    }
    $svcSum = Join-Path $svcDir 'summary.csv'
    $svcCsv = ($svcRows | ConvertTo-Csv -NoTypeInformation) -join "`r`n"
    Write-Utf8 $svcSum ($svcCsv + "`r`n")
    Add-Entry 'services' $svcSum 'Win32_Service' 'Get-CimInstance Win32_Service -Filter Name=<service>'
    $Slices['services'] = 'OK'

    # Slice processes: full process list with best-effort owner.
    $procDir = Join-Path $Snap 'processes'
    $procRows = New-Object System.Collections.ArrayList
    foreach ($p in (Get-CimInstance Win32_Process)) {
        $own = 'UNKNOWN'
        try {
            $o = Invoke-CimMethod -InputObject $p -MethodName GetOwner -ErrorAction Stop
            if ($o.User) { $own = $o.Domain + '\' + $o.User } else { $own = 'NONE' }
        } catch { $own = 'REFUSED' }
        [void]$procRows.Add([pscustomobject]@{
            pid = $p.ProcessId; ppid = $p.ParentProcessId; name = $p.Name; path = $p.ExecutablePath
            cmdline = $p.CommandLine; created = $p.CreationDate; owner = $own
        })
    }
    $procCsv = Join-Path $procDir 'processes.csv'
    Write-Utf8 $procCsv ((($procRows | ConvertTo-Csv -NoTypeInformation) -join "`r`n") + "`r`n")
    Add-Entry 'processes' $procCsv 'Win32_Process' 'Get-CimInstance Win32_Process'
    $Slices['processes'] = 'OK'

    # Slice tasks: read every task file as XML source of truth; refusals recorded, never skipped silently.
    $taskDir = Join-Path $Snap 'tasks'
    $xmlDir = Join-Path $taskDir 'xml'
    $taskRows = New-Object System.Collections.ArrayList
    $taskFiles = $null
    try {
        $taskFiles = @(Get-ChildItem -LiteralPath $TaskRoot -Recurse -File -Force -ErrorAction Stop)
    } catch {
        Add-Refusal 'tasks' $TaskRoot ('enumeration failed: ' + $_.Exception.Message)
        $taskFiles = $null
    }
    $copied = 0
    $refused = 0
    if ($null -ne $taskFiles) {
        foreach ($f in $taskFiles) {
            $rel = $f.FullName.Substring($TaskRoot.Length).TrimStart('\')
            $safe = ($rel -replace '\\', '__')
            $dst = Join-Path $xmlDir $safe
            try {
                Copy-Item -LiteralPath $f.FullName -Destination $dst -Force -ErrorAction Stop
                Add-Entry 'tasks' $dst ('copy of ' + $f.FullName) ('Get-ChildItem ' + $TaskRoot + ' -Recurse -File; Copy-Item')
                $copied = $copied + 1
                $raw = ''
                try { $raw = Get-Content -LiteralPath $f.FullName -Raw -ErrorAction Stop } catch { $raw = '' }
                $trig = ''
                $tm = [regex]::Matches($raw, '<([A-Za-z]+Trigger)>')
                if ($tm.Count -gt 0) {
                    $names = @()
                    foreach ($m in $tm) { if ($names -notcontains $m.Groups[1].Value) { $names += $m.Groups[1].Value } }
                    $trig = ($names -join '+')
                }
                [void]$taskRows.Add([pscustomobject]@{
                    task_path = $f.FullName.Substring($TaskRoot.Length)
                    task_name = $f.Name
                    copied_to = $safe
                    enabled = (Get-Tag $raw 'Enabled')
                    trigger_types = $trig
                    action_command = (Get-Tag $raw 'Command')
                    action_arguments = (Get-Tag $raw 'Arguments')
                    principal_user = (Get-Tag $raw 'UserId')
                    logon_type = (Get-Tag $raw 'LogonType')
                    run_level = (Get-Tag $raw 'RunLevel')
                    parse = $(if ($raw.Length -gt 0) { 'REGEX_FIELDS' } else { 'RAW_ONLY' })
                })
            } catch {
                $refused = $refused + 1
                Add-Refusal 'tasks' $f.FullName ('read refused: ' + $_.Exception.Message)
            }
        }
    }
    $taskCsv = Join-Path $taskDir 'tasks.csv'
    Write-Utf8 $taskCsv ((($taskRows | ConvertTo-Csv -NoTypeInformation) -join "`r`n") + "`r`n")
    Add-Entry 'tasks' $taskCsv 'task XML copies' ('parse of ' + $TaskRoot)
    $taskManifest = Join-Path $taskDir 'manifest.csv'
    $taskCount = 0
    if ($null -ne $taskFiles) { $taskCount = $taskFiles.Count }
    $tmRows = @([pscustomobject]@{ metric = 'tree_files'; value = $taskCount },
                [pscustomobject]@{ metric = 'copied'; value = $copied },
                [pscustomobject]@{ metric = 'refused'; value = $refused })
    Write-Utf8 $taskManifest ((($tmRows | ConvertTo-Csv -NoTypeInformation) -join "`r`n") + "`r`n")
    Add-Entry 'tasks' $taskManifest 'task tree counters' ('count against ' + $TaskRoot)
    $accounted = $copied + $refused
    if ($refused -gt 0 -or $null -eq $taskFiles -or $accounted -ne $taskCount) { $Slices['tasks'] = 'INCOMPLETE' } else { $Slices['tasks'] = 'OK' }

    # Slice binaries: hashes of the binaries and wrappers that run the stack today.
    $binDir = Join-Path $Snap 'binaries'
    $binRows = New-Object System.Collections.ArrayList
    $binRoot = Join-Path $Root 'bin'
    $binFiles = @()
    if (Test-Path -LiteralPath $binRoot) {
        $binFiles += @(Get-ChildItem -LiteralPath $binRoot -File -Force -ErrorAction SilentlyContinue)
    }
    $runnerJs = Join-Path $Root 'state\runner\runner.js'
    if (Test-Path -LiteralPath $runnerJs) { $binFiles += @(Get-Item -LiteralPath $runnerJs) }
    $missingReq = @()
    foreach ($f in $binFiles) {
        $fv = ''
        $pv = ''
        try { $vi = [System.Diagnostics.FileVersionInfo]::GetVersionInfo($f.FullName); $fv = $vi.FileVersion; $pv = $vi.ProductVersion } catch { $fv = ''; $pv = '' }
        $req = 'no'
        if ($ReqBins -contains $f.Name) { $req = 'yes' }
        [void]$binRows.Add([pscustomobject]@{ path = $f.FullName; name = $f.Name; size = $f.Length; sha256 = (Get-Sha $f.FullName); file_version = $fv; product_version = $pv; required = $req })
    }
    foreach ($r in $ReqBins) {
        $hit = @($binRows | Where-Object { $_.name -eq $r })
        if ($hit.Count -eq 0) { $missingReq += $r }
    }
    $binCsv = Join-Path $binDir 'binaries.csv'
    Write-Utf8 $binCsv ((($binRows | ConvertTo-Csv -NoTypeInformation) -join "`r`n") + "`r`n")
    Add-Entry 'binaries' $binCsv 'files of bin and runner.js' 'Get-FileHash -Algorithm SHA256'
    $reqCsv = Join-Path $binDir 'required.csv'
    $reqRows = @()
    foreach ($r in $ReqBins) {
        $hit = @($binRows | Where-Object { $_.name -eq $r })
        $state = 'MISSING'
        $sha = ''
        if ($hit.Count -gt 0) { $state = 'PRESENT'; $sha = $hit[0].sha256 }
        $reqRows += [pscustomobject]@{ name = $r; state = $state; sha256 = $sha }
    }
    Write-Utf8 $reqCsv ((($reqRows | ConvertTo-Csv -NoTypeInformation) -join "`r`n") + "`r`n")
    Add-Entry 'binaries' $reqCsv 'required binaries' ('presence of ' + ($ReqBins -join ','))
    if ($missingReq.Count -gt 0) { $Slices['binaries'] = 'INCOMPLETE' } else { $Slices['binaries'] = 'OK' }

    # Slice configs: service parameters from the registry, config tree as hashes only, no file contents.
    $cfgDir = Join-Path $Snap 'configs'
    foreach ($n in $SvcNames) {
        $rp = 'HKLM\SYSTEM\CurrentControlSet\Services\' + $n
        $txt = (& reg.exe query $rp 2>&1 | Out-String)
        $txt = $txt + (& reg.exe query ($rp + '\Parameters') 2>&1 | Out-String)
        $dst = Join-Path $cfgDir ('reg-' + $n + '.txt')
        Write-Utf8 $dst $txt
        Add-Entry 'configs' $dst ('reg query ' + $rp) ('reg query ' + $rp + ' and \Parameters')
    }
    $cfgRows = New-Object System.Collections.ArrayList
    $cfgRoot = Join-Path $Root 'config'
    if (Test-Path -LiteralPath $cfgRoot) {
        foreach ($f in @(Get-ChildItem -LiteralPath $cfgRoot -Recurse -File -Force -ErrorAction SilentlyContinue)) {
            [void]$cfgRows.Add([pscustomobject]@{ path = $f.FullName; size = $f.Length; sha256 = (Get-Sha $f.FullName) })
        }
    } else {
        Add-Refusal 'configs' $cfgRoot 'config directory not found'
    }
    $cfgCsv = Join-Path $cfgDir 'config-tree.csv'
    Write-Utf8 $cfgCsv ((($cfgRows | ConvertTo-Csv -NoTypeInformation) -join "`r`n") + "`r`n")
    Add-Entry 'configs' $cfgCsv 'config tree hashes' ('Get-ChildItem ' + $cfgRoot + ' -Recurse -File; Get-FileHash')
    if (Test-Path -LiteralPath $cfgRoot) { $Slices['configs'] = 'OK' } else { $Slices['configs'] = 'INCOMPLETE' }

    # Slice api: source is the perpl-api-read runner result; never a separate HTTP client.
    $apiDir = Join-Path $Snap 'api'
    $apiStatus = 'UNKNOWN'
    $apiReason = ''
    $apiSource = ''
    $apiJob = ''
    $apiExit = ''
    $apiStart = ''
    $apiFinish = ''
    $doneDir = Join-Path $Root 'state\runner\done'
    $picked = $null
    $pickedText = ''
    if (Test-Path -LiteralPath $doneDir) {
        foreach ($c in @(Get-ChildItem -LiteralPath $doneDir -File -Filter 'result-*.json' -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending)) {
            $t = ''
            try { $t = Get-Content -LiteralPath $c.FullName -Raw -ErrorAction Stop } catch { continue }
            if ($t -match 'api-read') { $picked = $c; $pickedText = $t; break }
        }
    }
    if ($null -eq $picked) {
        $apiReason = 'no api-read result found under state\runner\done'
    } else {
        $dst = Join-Path $apiDir ($picked.Name)
        Copy-Item -LiteralPath $picked.FullName -Destination $dst -Force
        Add-Entry 'api' $dst ('copy of ' + $picked.FullName) 'perpl-api-read runner result'
        $apiSource = $picked.FullName
        $j = $null
        try { $j = $pickedText | ConvertFrom-Json } catch { $j = $null }
        if ($null -ne $j) {
            foreach ($k in @('job_id','exit_code','started_at','finished_at','status')) {
                $v = ''
                try { $v = [string]$j.$k } catch { $v = '' }
                if ($k -eq 'job_id') { $apiJob = $v }
                if ($k -eq 'exit_code') { $apiExit = $v }
                if ($k -eq 'started_at') { $apiStart = $v }
                if ($k -eq 'finished_at') { $apiFinish = $v }
            }
        }
        $depLines = @(($pickedText -split "`n") | Where-Object { $_ -match 'DEPLOYMENT' })
        $depDst = Join-Path $apiDir 'deployments-lines.txt'
        Write-Utf8 $depDst (($depLines -join "`n") + "`n")
        Add-Entry 'api' $depDst 'DEPLOYMENT lines of result' 'line filter on api-read result'
        if ($apiExit -eq '0' -and $depLines.Count -gt 0) { $apiStatus = 'OK' } else {
            if ($apiExit -eq '') { $apiReason = 'result parsed without exit_code' } elseif ($apiExit -ne '0') { $apiReason = 'api-read exit_code ' + $apiExit } else { $apiReason = 'no DEPLOYMENT lines in result' }
        }
    }
    $srcJson = Join-Path $apiDir 'source.json'
    $srcObj = [pscustomobject]@{ status = $apiStatus; reason = $apiReason; result_file = $apiSource; job_id = $apiJob; exit_code = $apiExit; started_at = $apiStart; finished_at = $apiFinish; captured_at = (NowUtc) }
    Write-Utf8 $srcJson ($srcObj | ConvertTo-Json -Depth 3)
    Add-Entry 'api' $srcJson 'api slice status' 'derived from api-read result'
    $Slices['api'] = $apiStatus

    # Manifest and verification: every produced file is re-read and re-hashed.
    $manifest = Join-Path $Snap 'manifest.json'
    $manObj = [pscustomobject]@{
        snapshot = $Snap
        captured_at = (NowUtc)
        day_utc = $Day
        slices = $Slices
        counts = [pscustomobject]@{ entries = $Entries.Count; refusals = $Refusals.Count; task_tree_files = $taskCount; task_copied = $copied; task_refused = $refused }
        refusals = $Refusals
        entries = $Entries
    }
    Write-Utf8 $manifest ($manObj | ConvertTo-Json -Depth 6)
    $manSha = Get-Sha $manifest
    $manSize = (Get-Item -LiteralPath $manifest).Length
    $manShaFile = Join-Path $Snap 'manifest.sha256'
    Write-Utf8 $manShaFile ($manSha + '  manifest.json  ' + $manSize + "`n")

    $ok = 0
    $bad = 0
    $badList = New-Object System.Collections.ArrayList
    foreach ($e in $Entries) {
        $good = $false
        try {
            $cur = Get-Sha $e.file
            $cs = (Get-Item -LiteralPath $e.file).Length
            if ($cur -eq $e.sha256 -and $cs -eq $e.size) { $good = $true }
        } catch { $good = $false }
        if ($good) { $ok = $ok + 1 } else { $bad = $bad + 1; [void]$badList.Add($e.relative) }
    }
    $verify = Join-Path $Snap 'verify.txt'
    $vt = 'S0-VERIFY files=' + $Entries.Count + ' ok=' + $ok + ' mismatch=' + $bad + "`n"
    $vt = $vt + 'manifest.json sha256=' + $manSha + ' size=' + $manSize + "`n"
    $vt = $vt + 'api=' + $apiStatus + ' reason=' + $apiReason + "`n"
    $vt = $vt + 'tasks tree_files=' + $taskCount + ' copied=' + $copied + ' refused=' + $refused + ' accounted=' + $accounted + ' equal=' + $($accounted -eq $taskCount) + "`n"
    if ($bad -gt 0) { foreach ($b in $badList) { $vt = $vt + 'MISMATCH ' + $b + "`n" } }
    Write-Utf8 $verify $vt

    $line = 'S0-SNAPSHOT root=' + $Snap + ' files=' + $Entries.Count + ' ok=' + $ok + ' mismatch=' + $bad
    $line = $line + ' api=' + $apiStatus + ' tasks_refused=' + $refused + ' status=' + $(if ($bad -eq 0) { 'OK' } else { 'MISMATCH' })
    Write-Output $line
    if ($bad -gt 0) { exit 3 }
    exit 0
} catch {
    Write-Output ('S0-SNAPSHOT FAILED ' + $_.Exception.Message)
    exit 4
}
