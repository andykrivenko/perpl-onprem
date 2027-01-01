# config-validate.ps1 -- loading and validation of the FOK installer configuration.
# The configuration is the TARGET picture of the node (design version 1.0.4, section 3):
# accounts, service definitions of modules 06-09, ports to check, artifact paths and
# secret NAMES. Values only: no secret values, no live data from the node.
# Rules, the same as stack-lock.ps1:
#   * an absent file, invalid JSON, a missing or empty required field is a hard failure
#     with the list of gaps -- defaults are never invented;
#   * an unknown key is a warning, not a failure: a typo in a known key is already
#     caught by the required and type checks, and a new field must not stop an install.
# The schema is a draft-07 subset. The validator accepts only the keywords it implements
# and refuses any other keyword, so schema and validator cannot drift apart silently.
# Cross-field checks that JSON Schema cannot express live in Get-PerplConfigCrossIssues:
# account references and duplicate service names.
# Loaded by install-fok.ps1 before the first step; also runnable through
# tools\validate-fok-config.ps1.

$script:PerplConfigKeywords = @(
    '$schema', 'title', 'description', 'type', 'required', 'properties',
    'items', 'minItems', 'minLength', 'minimum', 'maximum'
)
$script:PerplConfigTypes = @('object', 'array', 'string', 'integer', 'number', 'boolean')

function Get-PerplJsonProp {
    # Property access that works for a JSON object and for a hashtable, and never
    # trips over a missing name: the caller always sees has/value.
    param([object]$Obj, [string]$Name)
    $r = @{ has = $false; value = $null }
    if ($null -eq $Obj) { return $r }
    if ($Obj -is [System.Collections.IDictionary]) {
        if ($Obj.Contains($Name)) { $r.has = $true; $r.value = $Obj[$Name] }
        return $r
    }
    $p = $Obj.PSObject.Properties[$Name]
    if ($null -ne $p) { $r.has = $true; $r.value = $p.Value }
    return $r
}

function Get-PerplKeyNames {
    param([object]$Obj)
    $names = @()
    if ($null -eq $Obj) { return $names }
    if ($Obj -is [System.Collections.IDictionary]) {
        foreach ($k in $Obj.Keys) { $names += [string]$k }
        return $names
    }
    foreach ($p in $Obj.PSObject.Properties) { $names += $p.Name }
    return $names
}

function Test-PerplConfigEmpty {
    param([object]$Value)
    if ($null -eq $Value) { return $true }
    if ($Value -is [string]) { return [string]::IsNullOrWhiteSpace($Value) }
    if ($Value -is [System.Collections.IDictionary]) { return ($Value.Count -eq 0) }
    if ($Value -is [System.Collections.IEnumerable]) {
        $n = 0
        foreach ($x in $Value) { $n++ }
        return ($n -eq 0)
    }
    return $false
}

function Test-PerplConfigType {
    param([object]$Value, [string]$Type)
    switch ($Type) {
        'object'  { return (($Value -is [System.Collections.IDictionary]) -or ($Value -is [System.Management.Automation.PSCustomObject])) }
        'array'   { return (($Value -is [System.Collections.IEnumerable]) -and -not ($Value -is [string]) -and -not ($Value -is [System.Collections.IDictionary])) }
        'string'  { return ($Value -is [string]) }
        'integer' { return (($Value -is [int]) -or ($Value -is [long]) -or ($Value -is [int16]) -or ($Value -is [byte])) }
        'number'  { return (($Value -is [int]) -or ($Value -is [long]) -or ($Value -is [double]) -or ($Value -is [decimal])) }
        'boolean' { return ($Value -is [bool]) }
        default   { return $false }
    }
}

function Get-PerplSchemaIssues {
    # The schema itself is checked before it is used: unsupported keyword, missing type,
    # or a required name that has no property description are all red for the schema.
    param(
        [object]$Schema,
        [string]$Path,
        [System.Collections.ArrayList]$Issues
    )
    $names = @(Get-PerplKeyNames -Obj $Schema)
    if ($names.Count -eq 0) {
        [void]$Issues.Add($Path + ' (schema node is empty)')
        return
    }
    foreach ($n in $names) {
        if ($script:PerplConfigKeywords -notcontains $n) {
            [void]$Issues.Add($Path + '.' + $n + ' (unsupported schema keyword)')
        }
    }
    $t = Get-PerplJsonProp -Obj $Schema -Name 'type'
    if (-not $t.has) {
        [void]$Issues.Add($Path + ' (schema node without type)')
    } elseif ($script:PerplConfigTypes -notcontains [string]$t.value) {
        [void]$Issues.Add($Path + '.type (unsupported type ' + $t.value + ')')
    }
    $props = Get-PerplJsonProp -Obj $Schema -Name 'properties'
    $known = @()
    if ($props.has) { $known = @(Get-PerplKeyNames -Obj $props.value) }
    $req = Get-PerplJsonProp -Obj $Schema -Name 'required'
    if ($req.has -and $null -ne $req.value) {
        foreach ($n in $req.value) {
            if ($known -notcontains [string]$n) {
                [void]$Issues.Add($Path + '.required (' + $n + ' has no property description)')
            }
        }
    }
    foreach ($sn in $known) {
        $child = Get-PerplJsonProp -Obj $props.value -Name $sn
        Get-PerplSchemaIssues -Schema $child.value -Path ($Path + '.properties.' + $sn) -Issues $Issues
    }
    $items = Get-PerplJsonProp -Obj $Schema -Name 'items'
    if ($items.has) {
        Get-PerplSchemaIssues -Schema $items.value -Path ($Path + '.items') -Issues $Issues
    }
}

function Get-PerplConfigIssues {
    # Value against schema node: type, required presence and emptiness, minLength,
    # minItems, minimum, maximum, and unknown keys as warnings.
    param(
        [object]$Value,
        [object]$Schema,
        [string]$Path,
        [System.Collections.ArrayList]$Errors,
        [System.Collections.ArrayList]$Warnings
    )
    $t = Get-PerplJsonProp -Obj $Schema -Name 'type'
    $typeName = ''
    if ($t.has) { $typeName = [string]$t.value }
    if ($typeName -ne '') {
        if (-not (Test-PerplConfigType -Value $Value -Type $typeName)) {
            [void]$Errors.Add($Path + ' (expected ' + $typeName + ')')
            return
        }
    }
    if ($typeName -eq 'object') {
        $props = Get-PerplJsonProp -Obj $Schema -Name 'properties'
        $known = @()
        if ($props.has) { $known = @(Get-PerplKeyNames -Obj $props.value) }
        $req = Get-PerplJsonProp -Obj $Schema -Name 'required'
        if ($req.has -and $null -ne $req.value) {
            foreach ($n in $req.value) {
                $p = Get-PerplJsonProp -Obj $Value -Name ([string]$n)
                if (-not $p.has) {
                    [void]$Errors.Add($Path + '.' + $n + ' (absent)')
                } elseif (Test-PerplConfigEmpty -Value $p.value) {
                    [void]$Errors.Add($Path + '.' + $n + ' (empty)')
                }
            }
        }
        foreach ($sn in $known) {
            $p = Get-PerplJsonProp -Obj $Value -Name $sn
            if ($p.has) {
                $child = Get-PerplJsonProp -Obj $props.value -Name $sn
                Get-PerplConfigIssues -Value $p.value -Schema $child.value -Path ($Path + '.' + $sn) -Errors $Errors -Warnings $Warnings
            }
        }
        foreach ($vn in (Get-PerplKeyNames -Obj $Value)) {
            if ($known -notcontains $vn) {
                [void]$Warnings.Add($Path + '.' + $vn + ' (unknown key)')
            }
        }
    }
    if ($typeName -eq 'array') {
        $min = Get-PerplJsonProp -Obj $Schema -Name 'minItems'
        $count = 0
        foreach ($x in $Value) { $count++ }
        if ($min.has -and $count -lt [int]$min.value) {
            [void]$Errors.Add($Path + ' (minItems ' + $min.value + ', got ' + $count + ')')
        }
        $items = Get-PerplJsonProp -Obj $Schema -Name 'items'
        if ($items.has) {
            $i = 0
            foreach ($x in $Value) {
                Get-PerplConfigIssues -Value $x -Schema $items.value -Path ($Path + '[' + $i + ']') -Errors $Errors -Warnings $Warnings
                $i++
            }
        }
    }
    if ($typeName -eq 'string') {
        $min = Get-PerplJsonProp -Obj $Schema -Name 'minLength'
        if ($min.has -and $Value.Length -lt [int]$min.value) {
            [void]$Errors.Add($Path + ' (minLength ' + $min.value + ', got ' + $Value.Length + ')')
        }
    }
    if (($typeName -eq 'integer') -or ($typeName -eq 'number')) {
        $num = [double]$Value
        $min = Get-PerplJsonProp -Obj $Schema -Name 'minimum'
        $max = Get-PerplJsonProp -Obj $Schema -Name 'maximum'
        if ($min.has -and $num -lt [double]$min.value) {
            [void]$Errors.Add($Path + ' (minimum ' + $min.value + ', got ' + $Value + ')')
        }
        if ($max.has -and $num -gt [double]$max.value) {
            [void]$Errors.Add($Path + ' (maximum ' + $max.value + ', got ' + $Value + ')')
        }
    }
}

function Get-PerplConfigCrossIssues {
    # Checks JSON Schema cannot express: the service account must be one of the declared
    # accounts, and service names must not repeat. Both are red: they are typos that
    # would register a service under a wrong or absent account.
    param(
        [object]$Doc,
        [System.Collections.ArrayList]$Errors
    )
    $acc = Get-PerplJsonProp -Obj $Doc -Name 'accounts'
    $accValues = @()
    if ($acc.has -and $null -ne $acc.value) {
        foreach ($n in (Get-PerplKeyNames -Obj $acc.value)) {
            $v = Get-PerplJsonProp -Obj $acc.value -Name $n
            if (-not (Test-PerplConfigEmpty -Value $v.value)) { $accValues += [string]$v.value }
        }
    }
    $svc = Get-PerplJsonProp -Obj $Doc -Name 'services'
    if (-not $svc.has -or $null -eq $svc.value) { return }
    $seen = @()
    $i = 0
    foreach ($s in $svc.value) {
        $nm = Get-PerplJsonProp -Obj $s -Name 'name'
        if ($nm.has -and -not (Test-PerplConfigEmpty -Value $nm.value)) {
            $sname = [string]$nm.value
            if ($seen -contains $sname) {
                [void]$Errors.Add('services[' + $i + '].name (duplicate ' + $sname + ')')
            }
            $seen += $sname
        }
        $ac = Get-PerplJsonProp -Obj $s -Name 'account'
        if ($ac.has -and -not (Test-PerplConfigEmpty -Value $ac.value)) {
            $aname = [string]$ac.value
            if ($accValues -notcontains $aname) {
                [void]$Errors.Add('services[' + $i + '].account (' + $aname + ' is not in accounts)')
            }
        }
        # The vault lesson of 29.12.2026 and defect D9 of the 8r5 cleanup:
        # Keychain resolves its store from the profile of its service account and
        # refuses with SEC-403 without it, but that profile is a fact of the node,
        # not a configuration value. Windows keeps the real folder in ProfileList
        # by SID, a reinstall gives the account a new SID and a suffixed folder
        # (pplx_svc.FOK-AI by the perpl_probe.FOK-AI precedent of the node), and a
        # path written here would point at the profile of the previous run. The
        # installer resolves the profile at the step that needs it, so these names
        # are red in a configuration: the migration is to remove them, and the
        # schema does not offer them any more. The check stays here, in the same
        # place as the other cross-field checks, because the draft-07 subset of
        # the schema cannot express a condition by service name.
        if ($nm.has -and ([string]$nm.value -eq 'AgentSecretsKeychain')) {
            $envProp = Get-PerplJsonProp -Obj $s -Name 'environment'
            $envNames = @()
            if ($envProp.has -and $null -ne $envProp.value) {
                $envNames = @(Get-PerplKeyNames -Obj $envProp.value)
            }
            foreach ($derived in @('USERPROFILE', 'HOME', 'APPDATA', 'LOCALAPPDATA')) {
                if ($envNames -contains $derived) {
                    [void]$Errors.Add('services[' + $i + '].environment (' + $derived + ' must be removed for AgentSecretsKeychain: the installer resolves the profile of the service account from ProfileList by SID, and a path written here would point at the profile of a previous run)')
                }
            }
        }
        $i++
    }
}

function Read-PerplFokConfig {
    # Returns @{ doc = configuration; warnings = list }. Throws on any red condition,
    # listing every gap in one message: an installer must stop before the first step.
    param(
        [Parameter(Mandatory=$true)][string]$Path,
        [Parameter(Mandatory=$true)][string]$SchemaPath
    )
    if (-not (Test-Path $SchemaPath)) { throw "config schema not found: $SchemaPath" }
    if (-not (Test-Path $Path)) { throw "config not found: $Path - copy config\example.json and fill the target values" }
    try {
        $schema = Get-Content -Path $SchemaPath -Raw | ConvertFrom-Json
    } catch {
        throw "config schema is not valid JSON: $($_.Exception.Message)"
    }
    $schemaIssues = New-Object System.Collections.ArrayList
    Get-PerplSchemaIssues -Schema $schema -Path '$' -Issues $schemaIssues
    if ($schemaIssues.Count -gt 0) {
        throw ('config schema is unsupported: ' + (($schemaIssues | Sort-Object -Unique) -join ', '))
    }
    try {
        $doc = Get-Content -Path $Path -Raw | ConvertFrom-Json
    } catch {
        throw "config is not valid JSON: $($_.Exception.Message)"
    }
    $errors = New-Object System.Collections.ArrayList
    $warnings = New-Object System.Collections.ArrayList
    Get-PerplConfigIssues -Value $doc -Schema $schema -Path '$' -Errors $errors -Warnings $warnings
    Get-PerplConfigCrossIssues -Doc $doc -Errors $errors
    if ($errors.Count -gt 0) {
        throw ('config invalid: ' + (($errors | Sort-Object -Unique) -join ', ') + ' - values are not guessed')
    }
    return @{ doc = $doc; warnings = @($warnings | Sort-Object -Unique) }
}
