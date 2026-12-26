# stack-lock.ps1 -- reading and validation of stack-services-lock.json (collector output).
# The lock is a reference about the donor node (laptop_2), NOT a source of values:
# modules take target values from installer configuration and WinRM environment,
# compare them with the live values on FOK, and log a note when the lock differs.
# Any missing field is a hard failure with the list of gaps: values are not guessed.
# Loaded by install-fok.ps1 before modules 06-09 (etap 8.2).

function Test-PerplLockValue {
    # Collector writes markers instead of values: '<empty>', '<no-nssm>', '<no-keys:...>'.
    # Markers are strings, so they must be recognised, otherwise they pass for data.
    param([object]$Value)
    if ($null -eq $Value) { return $false }
    if ($Value -is [string]) {
        if ([string]::IsNullOrWhiteSpace($Value)) { return $false }
        if ($Value -match '^<[^>]+>$') { return $false }
        return $true
    }
    if ($Value -is [System.Collections.IEnumerable]) {
        $good = @()
        foreach ($x in $Value) { if (Test-PerplLockValue -Value $x) { $good += $x } }
        return ($good.Count -gt 0)
    }
    return $true
}

function Read-PerplStackLock {
    # RequireFields: per-service mandatory fields. Profiles differ on purpose:
    # AgentSecretsPostgres is registered by pg_ctl (matrix 1.4.1), so its nssm
    # fields are markers and its real command line lives in pathname.
    param(
        [Parameter(Mandatory=$true)][string]$Path,
        [Parameter(Mandatory=$true)][hashtable]$RequireFields
    )
    if (-not (Test-Path $Path)) { throw "stack lock not found: $Path - run tools\collect-stack-services-laptop2.ps1 first" }
    try { $doc = Get-Content -Path $Path -Raw | ConvertFrom-Json } catch { throw "stack lock is not valid JSON: $($_.Exception.Message)" }
    if (-not $doc.ts) { throw "stack lock: ts is empty" }
    if (-not $doc.services) { throw "stack lock: services is empty" }
    $byName = @{}
    foreach ($s in $doc.services) {
        $nm = $null
        if ($s.PSObject.Properties['name']) { $nm = $s.name }
        if (-not $nm) { throw "stack lock: service entry without name" }
        $byName[$nm] = $s
    }
    $missing = @()
    foreach ($n in $RequireFields.Keys) {
        if (-not $byName.ContainsKey($n)) { $missing += ($n + '(absent)'); continue }
        $e = $byName[$n]
        if ($e.present -ne $true) { $missing += ($n + '(not-installed-on-source)'); continue }
        foreach ($f in $RequireFields[$n]) {
            $v = $null
            if ($e.PSObject.Properties[$f]) { $v = $e.$f }
            if (-not (Test-PerplLockValue -Value $v)) { $missing += ($n + '.' + $f) }
        }
    }
    if ($missing.Count -gt 0) {
        throw ('stack lock incomplete: ' + (($missing | Sort-Object -Unique) -join ', ') + ' - re-run the collector, values are not guessed')
    }
    return @{ doc = $doc; services = $byName }
}
