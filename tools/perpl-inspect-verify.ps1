# perpl-inspect-verify.ps1 - INSPECT verifier for the Perpl_onprem stack (step 18).
#
# Purpose: read the live node and compare it with the release passport (step 17)
# and the node profile. Read-only by design: the only verbs used are Get-*,
# Test-Path and ConvertFrom-Json. No program under verification is started, no
# network call is made, nothing is written. The report goes to stdout only.
#
# Layers are reported separately, as the architect required:
#   ARTIFACT - passport layer: size and sha256 of shipped files.
#   NODE     - profile layer: services, ports, paths, tasks, profile validity.
#
# States: PASS, FAIL, UNKNOWN, STALE, INCOMPLETE. UNKNOWN, STALE and INCOMPLETE
# are never counted as PASS.
#
# Exit codes (architect's decision of 30.12.2026):
#   0 - everything compared, no discrepancy;
#   1 - a discrepancy was found, or the check refused to run (bad input);
#   2 - no discrepancy, but part of the checks cannot be compared (UNKNOWN),
#       the profile is stale (STALE) or incomplete (INCOMPLETE).
#
# Version checks stay UNKNOWN: the version of an installed program can only be
# read by executing it, and INSPECT forbids execution. This is a passport debt,
# not a verifier fault.
#
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\perpl-inspect-verify.ps1
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\perpl-inspect-verify.ps1 -Passport docs\perpl-pasport-reliza.json -Root C:\Perpl_onprem

# Parameters are deliberately untyped: the hermetic tests dot-source this file,
# and a typed top-level variable would coerce the caller's own values when the
# same name is reused. Names are still fixed by the contract.
param(
    $Passport = '',
    $Profile = '',
    $Root = 'C:\Perpl_onprem',
    $Now = (Get-Date)
)

$ErrorActionPreference = 'Stop'
$script:VerifierVersion = '1.0.2'

function Join-WinPath([string]$Base, [string]$Rel) {
    # Windows-style join that does not depend on the host separator: the live
    # node is Windows, while the hermetic tests build the same keys on any host.
    if ($Base.EndsWith('\')) { return $Base + $Rel }
    return $Base + '\' + $Rel
}

function Get-InspectText($Value) {
    if ($null -eq $Value) { return '-' }
    $s = [string]$Value
    if ($s -eq '') { return '-' }
    return $s
}

function New-InspectLine([string]$Layer, [string]$Id, [string]$State, $Expected, $Observed, $Reason, [string]$Kind = 'check') {
    return [pscustomobject]@{
        Kind     = $Kind
        Layer    = $Layer
        Id       = $Id
        State    = $State
        Expected = Get-InspectText $Expected
        Observed = Get-InspectText $Observed
        Reason   = Get-InspectText $Reason
    }
}

function ConvertTo-InspectDate($Value) {
    # ConvertFrom-Json turns an ISO timestamp into a DateTime, so the report has
    # to format it back instead of printing the host locale.
    if ($null -eq $Value) { return $null }
    if ($Value -is [datetime]) { return $Value }
    try {
        return [datetime]::Parse([string]$Value, [System.Globalization.CultureInfo]::InvariantCulture)
    } catch {
        return $null
    }
}

function Format-InspectDate($Value) {
    $parsed = ConvertTo-InspectDate $Value
    if ($null -eq $parsed) { return (Get-InspectText $Value) }
    return $parsed.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
}

function Get-InspectMapValue($Map, [string]$Key) {
    # Works for both a live hashtable and a JSON-parsed object, so the hermetic
    # tests can feed the comparison a plain JSON state.
    if ($null -eq $Map) { return $null }
    if ($Map -is [System.Collections.IDictionary]) {
        if ($Map.Contains($Key)) { return $Map[$Key] }
        return $null
    }
    $prop = $Map.PSObject.Properties[$Key]
    if ($null -eq $prop) { return $null }
    return $prop.Value
}

function Get-InspectArtifactPlan($Passport, [string]$InstallRoot) {
    # Maps passport artifacts to what can honestly be compared by reading.
    # Only the four artifacts whose passport size and sha256 describe an
    # installed file get a path. Everything else stays UNKNOWN with a named
    # reason: a guessed path would be a second source of truth.
    $plan = @()
    foreach ($a in @($Passport.artifacts)) {
        $name = [string]$a.name
        $path = $null
        $mode = 'none'
        $reason = ''
        switch ($name) {
            'node' {
                if ($null -ne $a.version -and ([string]$a.version) -ne '') {
                    $path = Join-WinPath $InstallRoot ('releases\node\node-v' + [string]$a.version + '-win-x64\node.exe')
                    $mode = 'file'
                } else {
                    $reason = 'passport has no version, so the install path is unknown'
                }
            }
            'nssm' {
                $path = Join-WinPath $InstallRoot 'releases\nssm\nssm.exe'
                $mode = 'file'
            }
            'opencode' {
                $path = Join-WinPath $InstallRoot 'releases\opencode\opencode.exe'
                $mode = 'file'
            }
            'ngrok' {
                $path = Join-WinPath $InstallRoot 'ngrok\ngrok.exe'
                $mode = 'file'
            }
            'agentsecrets-cli' {
                $reason = 'passport has no size or sha256 for this artifact; the base binary fingerprint belongs to the node, not the passport'
            }
            'prefect' {
                $reason = 'passport has no size or sha256 for this artifact; the install source fingerprint lives in install_sources'
            }
            'keychain-auth' {
                $reason = 'passport pair describes agentsecrets-svc\keychain-auth.exe inside the package; module 06 compares it against the package inventory, so this reader has no separate installed path'
            }
            default {
                $reason = 'passport has no size or sha256 for this artifact'
            }
        }
        $plan += [pscustomobject]@{ Name = $name; Path = $path; Mode = $mode; Reason = $reason }
    }
    return $plan
}

function Get-InspectFileState([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        return @{ Exists = $false }
    }
    $item = Get-Item -LiteralPath $Path
    return @{
        Exists = $true
        Length = $item.Length
        Sha256 = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash
    }
}

function Get-InspectServiceState([string]$Name) {
    try {
        $cim = Get-CimInstance -ClassName Win32_Service -Filter ("Name='" + $Name.Replace("'", "''") + "'")
    } catch {
        return $null
    }
    if ($null -eq $cim) { return @{ Present = $false } }
    $sid = $null
    try {
        $sid = (New-Object System.Security.Principal.NTAccount([string]$cim.StartName)).Translate([System.Security.Principal.SecurityIdentifier]).Value
    } catch {
        $sid = $null
    }
    return @{ Present = $true; StartMode = [string]$cim.StartMode; AccountSid = $sid }
}

function Get-InspectLiveState($Passport, $ProfileNode, [string]$InstallRoot) {
    # Every call here is a read. Missing permission yields an empty answer and
    # the comparison reports UNKNOWN, never PASS.
    $state = @{
        Services  = @{}
        Listeners = @()
        Tasks     = @{}
        Files     = @{}
        Paths     = @{}
    }

    foreach ($p in @(Get-InspectArtifactPlan $Passport $InstallRoot)) {
        if ($p.Mode -eq 'file') { $state.Files[$p.Path] = Get-InspectFileState $p.Path }
    }

    if ($null -eq $ProfileNode) { return $state }

    if ($null -ne $ProfileNode.paths) {
        foreach ($prop in $ProfileNode.paths.PSObject.Properties) {
            $state.Paths[[string]$prop.Value] = [bool](Test-Path -LiteralPath ([string]$prop.Value))
        }
    }

    if ($null -ne $ProfileNode.service_map) {
        foreach ($s in @($ProfileNode.service_map)) {
            $name = [string]$s.service_name
            $st = Get-InspectServiceState $name
            if ($null -eq $st) { $st = @{ Present = $false; Unreadable = $true } }
            $state.Services[$name] = $st
        }
    }

    try {
        foreach ($c in @(Get-NetTCPConnection -State Listen -ErrorAction Stop)) {
            $state.Listeners += [pscustomobject]@{ Port = [int]$c.LocalPort; Protocol = 'tcp'; Address = [string]$c.LocalAddress }
        }
    } catch {
        $state.Listeners = @()
    }
    try {
        foreach ($u in @(Get-NetUDPEndpoint -ErrorAction Stop)) {
            $state.Listeners += [pscustomobject]@{ Port = [int]$u.LocalPort; Protocol = 'udp'; Address = [string]$u.LocalAddress }
        }
    } catch {
        $state.Listeners = @()
    }

    if ($null -ne $ProfileNode.task_allowlist) {
        foreach ($t in @($ProfileNode.task_allowlist)) {
            $key = [string]$t.task_path + '|' + [string]$t.task_name
            $present = $false
            try {
                $found = Get-ScheduledTask -TaskPath ([string]$t.task_path) -TaskName ([string]$t.task_name) -ErrorAction Stop
                if ($null -ne $found) { $present = $true }
            } catch {
                $present = $false
            }
            $state.Tasks[$key] = @{ Present = $present }
        }
    }

    return $state
}

function Test-InspectLoopback([string]$Address) {
    if ($Address -eq '::1') { return $true }
    if ($Address -like '127.*') { return $true }
    if ($Address -eq '0:0:0:0:0:0:0:1') { return $true }
    return $false
}

function Invoke-InspectCompare {
    # Pure comparison: takes the documents and a state map, returns report
    # lines, counts and the verdict. It never reads the live node itself, so
    # the hermetic tests can feed it a synthetic state.
    param(
        $Passport,
        $ProfileNode,
        $State,
        [string]$InstallRoot,
        [datetime]$At,
        [string]$PassportPath,
        [string]$PassportSha,
        [string]$ProfilePath
    )

    $lines = @()

    # ---- ARTIFACT layer -------------------------------------------------
    foreach ($p in @(Get-InspectArtifactPlan $Passport $InstallRoot)) {
        $a = $null
        foreach ($candidate in @($Passport.artifacts)) {
            if ([string]$candidate.name -eq $p.Name) { $a = $candidate; break }
        }
        if ($null -eq $a) { continue }

        $hasSize = ($null -ne $a.size_bytes)
        $hasHash = ($null -ne $a.sha256 -and ([string]$a.sha256) -ne '')
        if ($p.Mode -ne 'file' -or -not $hasSize -or -not $hasHash) {
            $reason = $p.Reason
            if ($p.Mode -eq 'file' -and -not $hasSize) { $reason = 'passport has no size for this artifact' }
            if ($p.Mode -eq 'file' -and -not $hasHash) { $reason = 'passport has no sha256 for this artifact' }
            $lines += New-InspectLine 'ARTIFACT' ('artifact:' + $p.Name) 'UNKNOWN' 'size and sha256 from passport' 'not compared' $reason 'debt'
            continue
        }

        $file = Get-InspectMapValue $State.Files $p.Path
        if ($null -eq $file -or -not $file.Exists) {
            $lines += New-InspectLine 'ARTIFACT' ('artifact:' + $p.Name + ':size') 'FAIL' ([string]$a.size_bytes) 'file absent' $p.Path
            $lines += New-InspectLine 'ARTIFACT' ('artifact:' + $p.Name + ':sha256') 'FAIL' ([string]$a.sha256) 'file absent' $p.Path
            continue
        }

        $sizeState = 'FAIL'
        if ([long]$file.Length -eq [long]$a.size_bytes) { $sizeState = 'PASS' }
        $lines += New-InspectLine 'ARTIFACT' ('artifact:' + $p.Name + ':size') $sizeState ([string]$a.size_bytes) ([string]$file.Length) $p.Path

        $hashState = 'FAIL'
        if ([string]$file.Sha256 -eq [string]$a.sha256) { $hashState = 'PASS' }
        $lines += New-InspectLine 'ARTIFACT' ('artifact:' + $p.Name + ':sha256') $hashState ([string]$a.sha256) ([string]$file.Sha256) $p.Path
    }

    $lines += New-InspectLine 'ARTIFACT' 'artifact:versions' 'UNKNOWN' 'version of each installed program' 'not compared' 'reading a version requires executing the program; INSPECT forbids execution of verified programs' 'debt'

    # ---- NODE layer -----------------------------------------------------
    if ($null -eq $ProfileNode) {
        $reason = 'node profile absent'
        if ($ProfilePath) { $reason = 'node profile absent: ' + $ProfilePath }
        $lines += New-InspectLine 'NODE' 'profile:source' 'UNKNOWN' 'node profile' 'absent' $reason
    } else {
        $missing = @()
        foreach ($field in @('host_id', 'service_map', 'paths', 'ports', 'task_allowlist', 'valid_until', 'owner_approval')) {
            if ($null -eq $ProfileNode.$field) { $missing += $field }
        }
        if ($missing.Count -gt 0) {
            $lines += New-InspectLine 'NODE' 'profile:source' 'INCOMPLETE' 'required profile fields' 'absent' ('profile misses: ' + ($missing -join ', '))
        } else {
            $gate = 'PASS'
            $gateReason = ''
            $validUntil = ConvertTo-InspectDate $ProfileNode.valid_until
            if ($null -eq $validUntil) {
                $gate = 'INCOMPLETE'
                $gateReason = 'profile valid_until is not a readable date'
            } elseif ($At -gt $validUntil) {
                $gate = 'STALE'
                $gateReason = 'profile expired at ' + (Format-InspectDate $validUntil)
            }
            if ($gate -eq 'PASS') {
                $lines += New-InspectLine 'NODE' 'profile:valid_until' 'PASS' 'later than report time' (Format-InspectDate $ProfileNode.valid_until) ''
            } else {
                $lines += New-InspectLine 'NODE' 'profile:valid_until' $gate 'later than report time' (Format-InspectDate $ProfileNode.valid_until) $gateReason
            }

            $approval = $null
            if ($null -ne $ProfileNode.owner_approval) { $approval = [string]$ProfileNode.owner_approval.status }
            if ($approval -eq 'APPROVED') {
                $lines += New-InspectLine 'NODE' 'profile:owner_approval' 'PASS' 'APPROVED' 'APPROVED' ''
            } else {
                $lines += New-InspectLine 'NODE' 'profile:owner_approval' 'INCOMPLETE' 'APPROVED' (Get-InspectText $approval) 'profile has no owner approval'
            }

            if ($gate -ne 'PASS' -or $approval -ne 'APPROVED') {
                $blockState = 'INCOMPLETE'
                $blockReason = 'profile is not usable for comparison'
                if ($gate -eq 'STALE') { $blockState = 'STALE'; $blockReason = 'profile expired at ' + (Format-InspectDate $ProfileNode.valid_until) }
                if ($approval -ne 'APPROVED') { $blockState = 'INCOMPLETE'; $blockReason = 'profile has no owner approval' }
                $lines += New-InspectLine 'NODE' 'node:layer' $blockState 'services, ports, paths and tasks compared' 'not compared' $blockReason
            } else {
                foreach ($s in @($ProfileNode.service_map)) {
                    $name = [string]$s.service_name
                    $st = Get-InspectMapValue $State.Services $name
                    if ($null -eq $st) {
                        $lines += New-InspectLine 'NODE' ('service:' + $name + ':startup') 'UNKNOWN' ('autostart=' + [string]$s.autostart) 'not read' 'service state was not collected'
                        $lines += New-InspectLine 'NODE' ('service:' + $name + ':account') 'UNKNOWN' ([string]$s.account_sid) 'not read' 'service state was not collected'
                        continue
                    }
                    if (-not $st.Present) {
                        if ($null -ne $st.Unreadable -and [bool]$st.Unreadable) {
                            $lines += New-InspectLine 'NODE' ('service:' + $name + ':startup') 'UNKNOWN' ('autostart=' + [string]$s.autostart) 'not readable' 'service state is not readable by reading'
                            $lines += New-InspectLine 'NODE' ('service:' + $name + ':account') 'UNKNOWN' ([string]$s.account_sid) 'not readable' 'service state is not readable by reading'
                        } else {
                            $lines += New-InspectLine 'NODE' ('service:' + $name + ':startup') 'FAIL' ('autostart=' + [string]$s.autostart) 'service absent' 'service from profile is not installed'
                            $lines += New-InspectLine 'NODE' ('service:' + $name + ':account') 'FAIL' ([string]$s.account_sid) 'service absent' 'service from profile is not installed'
                        }
                        continue
                    }
                    $wantAuto = [bool]$s.autostart
                    $isAuto = ([string]$st.StartMode -eq 'Auto')
                    $startState = 'FAIL'
                    if ($wantAuto -eq $isAuto) { $startState = 'PASS' }
                    $lines += New-InspectLine 'NODE' ('service:' + $name + ':startup') $startState ('autostart=' + [string]$wantAuto) ('start_mode=' + [string]$st.StartMode) ''
                    if ($null -eq $st.AccountSid -or [string]$st.AccountSid -eq '') {
                        $lines += New-InspectLine 'NODE' ('service:' + $name + ':account') 'UNKNOWN' ([string]$s.account_sid) 'not readable' 'service account SID is not readable by reading'
                    } else {
                        $accState = 'FAIL'
                        if ([string]$st.AccountSid -eq [string]$s.account_sid) { $accState = 'PASS' }
                        $lines += New-InspectLine 'NODE' ('service:' + $name + ':account') $accState ([string]$s.account_sid) ([string]$st.AccountSid) ''
                    }
                }

                foreach ($p in @($ProfileNode.ports)) {
                    $port = [int]$p.port
                    $proto = [string]$p.protocol
                    $id = 'port:' + [string]$port + '/' + $proto
                    $hits = @()
                    foreach ($l in @($State.Listeners)) {
                        if ([int]$l.Port -eq $port -and [string]$l.Protocol -eq $proto) { $hits += $l }
                    }
                    if ($hits.Count -eq 0) {
                        $lines += New-InspectLine 'NODE' $id 'FAIL' ('listening for ' + [string]$p.component) 'no listener' ''
                        continue
                    }
                    $addresses = @()
                    foreach ($h in $hits) { $addresses += [string]$h.Address }
                    $observed = ($addresses -join ',')
                    if ([string]$p.exposure -eq 'local') {
                        $bad = @()
                        foreach ($a in $addresses) { if (-not (Test-InspectLoopback $a)) { $bad += $a } }
                        if ($bad.Count -gt 0) {
                            $lines += New-InspectLine 'NODE' $id 'FAIL' 'loopback only' $observed 'local exposure is bound to a non-loopback address'
                        } else {
                            $lines += New-InspectLine 'NODE' $id 'PASS' 'loopback only' $observed ''
                        }
                    } else {
                        $lines += New-InspectLine 'NODE' $id 'PASS' 'listening' $observed ''
                    }
                }

                foreach ($prop in $ProfileNode.paths.PSObject.Properties) {
                    $path = [string]$prop.Value
                    $id = 'path:' + [string]$prop.Name
                    $pathValue = Get-InspectMapValue $State.Paths $path
                    if ($null -eq $pathValue) {
                        $lines += New-InspectLine 'NODE' $id 'UNKNOWN' 'exists' 'not read' 'path state was not collected'
                        continue
                    }
                    if ([bool]$pathValue) {
                        $lines += New-InspectLine 'NODE' $id 'PASS' 'exists' 'exists' $path
                    } else {
                        $lines += New-InspectLine 'NODE' $id 'FAIL' 'exists' 'absent' $path
                    }
                }

                foreach ($t in @($ProfileNode.task_allowlist)) {
                    $key = [string]$t.task_path + '|' + [string]$t.task_name
                    $id = 'task:' + [string]$t.task_path + [string]$t.task_name
                    $decision = [string]$t.decision
                    if ($decision -ne 'KEEP' -and $decision -ne 'RETIRE') {
                        $lines += New-InspectLine 'NODE' $id 'UNKNOWN' $decision 'not compared' 'profile decision is not actionable by reading'
                        continue
                    }
                    $taskStateEntry = Get-InspectMapValue $State.Tasks $key
                    $present = $false
                    if ($null -ne $taskStateEntry) { $present = [bool]$taskStateEntry.Present }
                    if ($decision -eq 'KEEP') {
                        $taskState = 'FAIL'
                        if ($present) { $taskState = 'PASS' }
                        $lines += New-InspectLine 'NODE' $id $taskState 'task present' (Get-InspectText $(if ($present) { 'present' } else { 'absent' })) ''
                    } else {
                        $taskState = 'FAIL'
                        if (-not $present) { $taskState = 'PASS' }
                        $lines += New-InspectLine 'NODE' $id $taskState 'task absent' (Get-InspectText $(if ($present) { 'present' } else { 'absent' })) ''
                    }
                }

                $lines += New-InspectLine 'NODE' 'profile:process_multiplicity' 'UNKNOWN' 'allowed instance count per component' 'not compared' 'profile names components, INSPECT has no readable mapping from a component to its process name' 'debt'
                $lines += New-InspectLine 'NODE' 'profile:secret_names' 'UNKNOWN' 'allowed secret names' 'not compared' 'secret names are served by the vault CLI, and INSPECT forbids executing it' 'debt'
            }
        }
    }

    # ---- counts and verdict --------------------------------------------
    $counts = @{ PASS = 0; FAIL = 0; UNKNOWN = 0; STALE = 0; INCOMPLETE = 0 }
    $debtCount = 0
    foreach ($line in $lines) {
        if ($line.Kind -eq 'debt') { $debtCount = $debtCount + 1; continue }
        if ($counts.ContainsKey($line.State)) { $counts[$line.State] = $counts[$line.State] + 1 }
    }

    $exitCode = 0
    $verdict = 'PASS'
    if ($counts.FAIL -gt 0) {
        $exitCode = 1
        $verdict = 'FAIL'
    } elseif (($counts.UNKNOWN + $counts.STALE + $counts.INCOMPLETE) -gt 0) {
        $exitCode = 2
        $verdict = 'NOT FULLY COMPARED'
    }

    $reportUntil = $At.AddDays(90)
    if ($null -ne $ProfileNode -and $null -ne $ProfileNode.valid_until) {
        try {
            $profileUntil = [datetime]::Parse([string]$ProfileNode.valid_until, [System.Globalization.CultureInfo]::InvariantCulture)
            if ($profileUntil -lt $reportUntil) { $reportUntil = $profileUntil }
        } catch {
        }
    }

    $hostId = $null
    if ($null -ne $ProfileNode -and $null -ne $ProfileNode.host_id) { $hostId = [string]$ProfileNode.host_id }
    $profileVersion = $null
    if ($null -ne $ProfileNode -and $null -ne $ProfileNode.profile_version) { $profileVersion = [string]$ProfileNode.profile_version }

    $header = [pscustomobject]@{
        verifier_version         = $script:VerifierVersion
        host_id                  = Get-InspectText $hostId
        passport_path            = Get-InspectText $PassportPath
        passport_version         = Get-InspectText $Passport.passport_version
        passport_sha256          = Get-InspectText $PassportSha
        profile_path             = Get-InspectText $ProfilePath
        profile_version          = Get-InspectText $profileVersion
        profile_valid_until      = Format-InspectDate $(if ($null -ne $ProfileNode) { $ProfileNode.valid_until } else { $null })
        report_time              = $At.ToString('yyyy-MM-ddTHH:mm:ssZ')
        report_valid_until       = $reportUntil.ToString('yyyy-MM-ddTHH:mm:ssZ')
        debt_count               = $debtCount
    }

    return [pscustomobject]@{
        Header     = $header
        Lines      = $lines
        Checks     = @($lines | Where-Object { $_.Kind -ne 'debt' })
        Debts      = @($lines | Where-Object { $_.Kind -eq 'debt' })
        Counts     = $counts
        DebtCount  = $debtCount
        Verdict    = $verdict
        ExitCode   = $exitCode
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    if (-not $Passport) { $Passport = Join-Path $PSScriptRoot '..\docs\perpl-pasport-reliza.json' }
    if (-not $Profile) { $Profile = Join-WinPath $Root 'state\perpl-profil-uzla.json' }

    if (-not (Test-Path -LiteralPath $Passport -PathType Leaf)) {
        Write-Output ('FATAL passport not found: ' + $Passport)
        exit 1
    }
    try {
        $passportDoc = Get-Content -LiteralPath $Passport -Raw | ConvertFrom-Json
    } catch {
        Write-Output ('FATAL passport is not readable JSON: ' + $Passport)
        exit 1
    }
    $passportHash = (Get-FileHash -LiteralPath $Passport -Algorithm SHA256).Hash

    $profileDoc = $null
    $profilePath = $Profile
    if (Test-Path -LiteralPath $Profile -PathType Leaf) {
        try {
            $profileDoc = Get-Content -LiteralPath $Profile -Raw | ConvertFrom-Json
        } catch {
            Write-Output ('FATAL node profile is not readable JSON: ' + $Profile)
            exit 1
        }
    }

    try {
        $nodeState = Get-InspectLiveState $passportDoc $profileDoc $Root
    } catch {
        Write-Output ('FATAL node state read failed: ' + $_.Exception.Message)
        exit 1
    }

    $result = Invoke-InspectCompare -Passport $passportDoc -ProfileNode $profileDoc -State $nodeState -InstallRoot $Root -At $Now -PassportPath $Passport -PassportSha $passportHash -ProfilePath $profilePath

    Write-Output ('INSPECT verifier ' + $script:VerifierVersion + ' - read-only comparison of passport and node profile')
    Write-Output ('host_id: ' + $result.Header.host_id)
    Write-Output ('passport: ' + $result.Header.passport_path + ' version ' + $result.Header.passport_version + ' sha256 ' + $result.Header.passport_sha256)
    Write-Output ('profile: ' + $result.Header.profile_path + ' version ' + $result.Header.profile_version + ' valid_until ' + $result.Header.profile_valid_until)
    Write-Output ('report_time: ' + $result.Header.report_time + ' report_valid_until: ' + $result.Header.report_valid_until)
    foreach ($line in $result.Checks) {
        Write-Output ('CHECK ' + $line.Layer + ' ' + $line.Id + ' ' + $line.State + ' expected=' + $line.Expected + ' observed=' + $line.Observed + ' reason=' + $line.Reason)
    }
    foreach ($line in $result.Debts) {
        Write-Output ('DEBT ' + $line.Layer + ' ' + $line.Id + ' ' + $line.State + ' expected=' + $line.Expected + ' observed=' + $line.Observed + ' reason=' + $line.Reason)
    }
    Write-Output ('SUMMARY pass=' + $result.Counts.PASS + ' fail=' + $result.Counts.FAIL + ' unknown=' + $result.Counts.UNKNOWN + ' stale=' + $result.Counts.STALE + ' incomplete=' + $result.Counts.INCOMPLETE + ' debt=' + $result.DebtCount + ' verdict=' + $result.Verdict + ' exit=' + $result.ExitCode)
    Write-Output 'INSPECT_JSON_BEGIN'
    Write-Output (ConvertTo-Json -InputObject ([pscustomobject]@{ header = $result.Header; checks = $result.Checks; debts = $result.Debts; counts = $result.Counts; debt_count = $result.DebtCount; verdict = $result.Verdict; exit_code = $result.ExitCode }) -Depth 6 -Compress)
    Write-Output 'INSPECT_JSON_END'
    exit $result.ExitCode
}
