# 07-secrets.ps1 -- internal generated secrets for the Perpl_onprem stack.
#
# Scope: values the installer creates itself, plus owner-delivered external
# values taken from environment variables (DEEPSEEK_API_KEY, NGROK_AUTHTOKEN,
# MCP_BEARER). Owner values are read from the process environment first and from
# the machine environment second, then written to the node store in the same
# DPAPI format; the value is never printed and never written to a config file.
# The node store is the only destination: the owner delivers a value as a
# process or machine variable, this module moves it into the store, reads it
# back, and then removes the machine variable so an open value does not stay
# visible to every process on the node.
#
# Storage layout of the node store:
#   state\secrets\<NAME>.bin  =  base64( DPAPI blob, current-user scope )
# Both writers use DPAPI without extra entropy, so a value written by this
# module is readable by the python store and the other way round.
#
# The auth string is generated under the installing user (DPAPI current user).
# Services never decrypt the store themselves: they receive the value in their
# own environment at install time, set by this module and by module 08.
#
# This module also installs the AgentSecrets Api side that module 06 leaves out:
# module 06 installs Postgres and Keychain only. Here the Api virtual
# environment releases\as-venv is built with --require-hashes from the hashed
# lock requirements\agentsecrets.txt, while the vendor requirements.txt of the
# shipped sources is only checked by fingerprint (a venv is not portable between
# paths), and the
# AgentSecretsApi and AgentSecretsOpaque services are created with their
# environment: a vault:NAME marker of an existing service is resolved here from
# the store, since the vault is up by this step. The Api database role and
# database follow the database decisions recorded in the design, and both
# services are started at the end of the module with a readiness probe, because
# the Api has nothing to connect to before the role and the database exist.
#
# The role password of the Api database also goes to the application .env of the
# Api sources when the package carries none (it never does: the builder excludes
# .env). That file is the vendor's own settings path for the running Api, and the
# catalog flow perpl-db-backup reads it as well; access to it is cut with icacls.
# Owner-delivered external values are still never written to a config file.
#
# Report: presence and length only. The value never goes to the journal.

Add-Type -AssemblyName System.Security

function Get-PerplSecretDir {
    $dir = Join-Path $script:Root 'state\secrets'
    if (-not (Test-Path -LiteralPath $dir)) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
    }
    return $dir
}

function Get-PerplSecretPath {
    param([Parameter(Mandatory=$true)][string]$Name)
    return (Join-Path (Get-PerplSecretDir) ($Name + '.bin'))
}

function ConvertTo-PerplSecretBlob {
    # Plain text -> base64(DPAPI blob), same bytes as the python store writes.
    # The DPAPI mechanics live once, in common.psm1: the account store of step 01
    # writes the same bytes, so a second copy here could drift away from it.
    param([Parameter(Mandatory=$true)][string]$Value)
    return ConvertTo-PerplAccountSecretBlob -Value $Value
}

function Read-PerplSecretValue {
    # Returns the plain value or $null. A broken blob is reported, not guessed.
    param([Parameter(Mandatory=$true)][string]$Name)
    $path = Get-PerplSecretPath -Name $Name
    if (-not (Test-Path -LiteralPath $path)) { return $null }
    $b64 = (Get-Content -LiteralPath $path -Raw).Trim()
    if ([string]::IsNullOrWhiteSpace($b64)) { return $null }
    try {
        return ConvertFrom-PerplAccountSecretBlob -Base64 $b64
    } catch {
        # The store is DPAPI current-user scope: a blob written by another node
        # account, or on another node, cannot be decrypted here. The platform
        # error alone tells the operator nothing, so the refusal is named.
        $inner = $_.Exception
        while ($inner.InnerException) { $inner = $inner.InnerException }
        throw ('secret ' + $Name + ' in ' + $path + ' cannot be decrypted: the stored blob is protected ' +
            'with DPAPI current-user scope, so it belongs to a different Windows account or to another ' +
            'node. Run the installer under the account that created that file, or delete the file and ' +
            'let step 07 create a new value. Underlying error: ' + $inner.GetType().Name + ': ' + $inner.Message)
    }
}

function Write-PerplSecretValue {
    # Writes the value into the store. -KeepExisting never rotates silently.
    param(
        [Parameter(Mandatory=$true)][string]$Name,
        [Parameter(Mandatory=$true)][string]$Value,
        [switch]$KeepExisting
    )
    $path = Get-PerplSecretPath -Name $Name
    if ($KeepExisting -and (Test-Path -LiteralPath $path)) {
        $current = Read-PerplSecretValue -Name $Name
        if ($current) { return $false }
    }
    $b64 = ConvertTo-PerplSecretBlob -Value $Value
    Set-Content -LiteralPath $path -Value $b64 -Encoding ascii -NoNewline
    # read-back: the store returned what we just wrote, byte for byte in memory.
    $back = Read-PerplSecretValue -Name $Name
    if ($back -cne $Value) { throw "secret $Name read-back mismatch after write" }
    return $true
}

function New-PerplPrefectAuthString {
    # Node format: ASCII, login and colon inside, length 42 (6 + 36 hex chars).
    $bytes = New-Object byte[] 18
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $hex = -join ($bytes | ForEach-Object { $_.ToString('x2') })
    $value = 'admin:' + $hex
    if ($value.Length -ne 42) { throw "auth string length $($value.Length), expected 42" }
    return $value
}

function Get-PerplApiDatabaseSetting {
    # Non-secret connection setting of the Api from the .env of the shipped
    # sources: a database name or a role name. Secret values never travel this
    # way. An empty result means the key is absent, and the caller falls back
    # to the default the application itself declares (core\settings\base.py,
    param(
        [Parameter(Mandatory=$true)][string]$Path,
        [Parameter(Mandatory=$true)][string]$Key
    )
    if (-not (Test-Path -LiteralPath $Path)) { return $null }
    foreach ($line in (Get-Content -LiteralPath $Path -ErrorAction Stop)) {
        if ($line -match ('^\s*' + [regex]::Escape($Key) + '\s*=\s*(.*)$')) {
            $value = $Matches[1].Trim()
            $value = $value.Trim('"').Trim("'")
            if ($value.Length -eq 0) { return $null }
            return $value
        }
    }
    return $null
}

function Invoke-PerplHttpProbe {
    # GET of a loopback URL returning the status and the body. A non-200 answer is
    # data, not an exception: readiness is read from what a service answers, and
    # an error page has to be reportable. A transport failure returns status 0.
    # A probe that has to prove a bearer token sends a POST with a body and a
    # header, because the answer code then tells acceptance from refusal.
    param(
        [Parameter(Mandatory=$true)][string]$Uri,
        [int]$TimeoutSec = 10,
        [string]$Method = 'GET',
        [string]$RequestBody = '',
        [hashtable]$Headers = @{}
    )
    $status = 0
    $body = ''
    $request = @{ Uri = $Uri; UseBasicParsing = $true; TimeoutSec = $TimeoutSec; Method = $Method; ErrorAction = 'Stop' }
    if ($Headers.Count -gt 0) { $request['Headers'] = $Headers }
    if ($RequestBody.Length -gt 0) {
        $request['Body'] = $RequestBody
        $request['ContentType'] = 'application/json'
    }
    try {
        $response = Invoke-WebRequest @request
        $status = [int]$response.StatusCode
        $body = [string]$response.Content
    } catch {
        $webResponse = $null
        if ($_.Exception.PSObject.Properties['Response']) { $webResponse = $_.Exception.Response }
        if ($webResponse) {
            try { $status = [int]$webResponse.StatusCode } catch { $status = 0 }
            try {
                $reader = New-Object System.IO.StreamReader($webResponse.GetResponseStream())
                $body = $reader.ReadToEnd()
                $reader.Close()
            } catch { $body = '' }
        }
    }
    return @{ status = $status; body = $body; uri = $Uri }
}

function Wait-PerplApiReady {
    # Readiness of the Api by what it answers, not by what listens. The vendor
    # publishes GET health in core\urls.py of the shipped tree, and the login
    # module reports its reach to the OPAQUE sidecar on GET
    # /api/auth/capabilities/ (apps\accounts\views.py returns opaque from
    # OpaqueService.healthy, apps\accounts\opaque_services.py answers false when
    # the sidecar is not configured or unreachable). A 200 alone therefore proves
    # only that the process serves; the capabilities answer is what proves that
    # enrollment can work. The caller passes the deadline so a test can wait for
    # a second instead of the production two minutes.
    param(
        [Parameter(Mandatory=$true)][int]$Port,
        [int]$TimeoutSec = 120
    )
    $healthUrl = 'http://127.0.0.1:' + $Port + '/health'
    $capabilitiesUrl = 'http://127.0.0.1:' + $Port + '/api/auth/capabilities/'
    $healthCode = 0
    $opaqueReady = $false
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        $healthProbe = Invoke-PerplHttpProbe -Uri $healthUrl -TimeoutSec 10
        $healthCode = $healthProbe.status
        if ($healthCode -eq 200) {
            $capabilitiesProbe = Invoke-PerplHttpProbe -Uri $capabilitiesUrl -TimeoutSec 10
            if ($capabilitiesProbe.status -eq 200 -and $capabilitiesProbe.body -match '"opaque"\s*:\s*true') { $opaqueReady = $true; break }
        }
        Start-Sleep -Milliseconds 500
    }
    return @{ health = $healthCode; opaque = $opaqueReady; health_url = $healthUrl; capabilities_url = $capabilitiesUrl }
}

function Get-PerplValueFingerprint {
    # Length and the head of sha256 of a value, uppercase hex. Two secrets are
    # told apart without either of them reaching a journal or a chat: a report
    # that names the difference by fingerprint never leaks the value itself.
    param(
        [Parameter(Mandatory=$true)][string]$Value
    )
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($Value))
    } finally {
        $sha.Dispose()
    }
    $head = -join ($bytes[0..7] | ForEach-Object { $_.ToString('X2') })
    return ($Value.Length.ToString() + ' chars, fingerprint ' + $head)
}

function Test-PerplOpaqueToken {
    # Whether the OPAQUE sidecar accepts the bearer token the Api runs with. The
    # module gates every protocol route with that token and answers 401 for one
    # it does not know (opaque-sidecar_test.go of the shipped tree asserts
    # exactly that), while a request whose body it cannot parse answers 400. So
    # 400 proves acceptance and 401 proves refusal; GET /healthz is useless here
    # because it answers 200 without a token at all.
    param(
        [Parameter(Mandatory=$true)][string]$BaseUrl,
        [Parameter(Mandatory=$true)][string]$Token
    )
    $url = $BaseUrl.TrimEnd('/') + '/v1/login/start'
    $probe = Invoke-PerplHttpProbe -Uri $url -TimeoutSec 10 -Method 'POST' -RequestBody '{"probe":true}' -Headers @{ 'Authorization' = ('Bearer ' + $Token) }
    return @{ status = $probe.status; url = $url; body = $probe.body }
}

function Test-PerplProcessDescendsFrom {
    # Whether the process descends from the ancestor, however deep the chain is.
    # A service starts a chain, not a child: nssm.exe starts uvicorn.exe, that one
    # starts python.exe from the environment, that one starts the base python.exe,
    # and only the last process holds the port. On the live node the chain was
    # python[9760] <- python[9720] <- uvicorn[9548] <- nssm[6200], measured by the
    # auditor 01.01.2027 on the live services, and a one-step check refused a
    # working Api.
    # The walk has a depth limit and refuses a loop: neither may keep it walking.
    # A parent created after its child is another process that took a reused PID,
    # so the chain breaks there instead of joining two unrelated processes.
    param(
        [Parameter(Mandatory=$true)][int]$ProcessId,
        [Parameter(Mandatory=$true)][int]$AncestorPid,
        [int]$MaxDepth = 8
    )
    $current = $ProcessId
    $seen = @{}
    for ($depth = 0; $depth -lt $MaxDepth; $depth++) {
        if ($current -le 0) { return $false }
        if ($seen.ContainsKey($current)) { return $false }
        $seen[$current] = $true
        $process = Get-CimInstance -ClassName Win32_Process -Filter ('ProcessId=' + $current) -ErrorAction SilentlyContinue
        if (-not $process) { return $false }
        $parentPid = [int]$process.ParentProcessId
        if ($parentPid -le 0) { return $false }
        if ($parentPid -eq $AncestorPid) { return $true }
        $parent = Get-CimInstance -ClassName Win32_Process -Filter ('ProcessId=' + $parentPid) -ErrorAction SilentlyContinue
        if (-not $parent) { return $false }
        if ($process.CreationDate -and $parent.CreationDate) {
            if ([datetime]$parent.CreationDate -gt [datetime]$process.CreationDate) { return $false }
        }
        $current = $parentPid
    }
    return $false
}

function Hide-PerplSecretValues {
    # Secret values never reach a message, not even inside a log tail: the values
    # this step holds are replaced, and so are the shapes a log writes when it
    # echoes a header, a password inside a connection string or a key assignment.
    # A store name carries a prefix (POSTGRES_PASSWORD, OPAQUE_SERVER_KEY_MATERIAL),
    # a json dump puts a quote between the name and the colon, and a header may be
    # basic instead of bearer: a pattern that only knows the bare word lets all of
    # them through (auditor finding, D79).
    param(
        [string]$Text,
        [string[]]$Values = @()
    )
    if ([string]::IsNullOrEmpty($Text)) { return $Text }
    $result = $Text
    foreach ($value in @($Values)) {
        if (-not $value) { continue }
        # A value shorter than four characters would match unrelated words and
        # mangle the tail without hiding anything an attacker could use.
        if ($value.Length -lt 4) { continue }
        $result = $result.Replace([string]$value, '<masked>')
    }
    $result = [regex]::Replace($result, '(?i)((?:bearer|basic)\s+)[A-Za-z0-9._~+/=-]+', '${1}<masked>')
    $result = [regex]::Replace($result, '(?i)(://[^:/@\s]+:)[^@\s]+(@)', '${1}<masked>${2}')
    # A name and a value separated by a colon or an equals sign. Two shapes stay
    # out of the mask on purpose. An exception name ends with Error and contains
    # the word key, so KeyError: 'DATABASE' was masked as if the setting were a
    # secret, and the name of the missing setting is the only thing that explains
    # the failure. A json dump escapes its quotes ({\"password\": \"...\"}), so the
    # quote before the colon and around the value carries a backslash (auditor
    # finding, D81).
    $result = [regex]::Replace($result, "(?i)(?<![:/A-Za-z0-9_])(?![A-Za-z0-9_]*Error[""']?\s*[:=])([A-Za-z0-9_]*(?:password|passwd|secret|token|key|material)[A-Za-z0-9_]*\\?[""']?\s*[:=]\s*)(\\?""[^""]*\\?""|'[^']*'|[^\s,;]+)", '${1}<masked>')
    # A name and a value separated by a space only, the shape a log writes when it
    # echoes a command line or a config line without punctuation: it stayed open
    # (auditor finding, D81). The value has to look like a token rather than a
    # word, otherwise the mask would eat the prose of the refusal itself: a
    # refusal says "password authentication failed" and "ENCRYPTION_KEY
    # environment variable is missing", and masking those words destroyed the
    # reason of the failure the whole masking line exists to keep readable (D88).
    # A value therefore counts as a token when it carries a digit or a sign, or
    # when a word of letters only of at least twelve characters ends the line: a
    # config echo or a token dump puts the value last, while prose continues with
    # more words and the words of prose are shorter. A secret of letters only in
    # the middle of a line, and a secret of letters only shorter than twelve
    # characters at the end of a line, stay open; real leaked values almost
    # always carry digits or signs, and the shapes with a name and punctuation
    # mask any alphabet as before. A dot counts as a sign only inside a value:
    # at the end of a value it is the punctuation of the sentence, and counting
    # it as a sign masked the prose "could not load key material." and "login
    # refused: password required." at the end of a line (auditor finding, D89).
    $result = [regex]::Replace($result, "(?i)(?<![:/A-Za-z0-9_])([A-Za-z0-9_]*(?:password|passwd|secret|token|key|material)[A-Za-z0-9_]*\s+)((?=(?:[A-Za-z0-9._~+/=-]*[0-9_~+/=-])|(?:[A-Za-z0-9._~+/=-]*\.[A-Za-z0-9_~+/=-]))[A-Za-z0-9._~+/=-]{8,}|[A-Za-z0-9._~+/=-]{12,}(?=[ \t]*(?:\r?\n|$)))", '${1}<masked>')
    return $result
}

function Get-PerplReadinessLogTail {
    # The tail of the service logs with secrets masked. A readiness refusal that
    # cannot show why the service failed sends the operator to a log the next start
    # erases: on the auditor stand 01.01.2027 one clean install of five answered 0
    # on /health within 120 seconds, and the log of the Api was already overwritten
    # (D77). An absent log is named rather than hidden: silence would pass for an
    # empty log.
    param(
        [Parameter(Mandatory=$true)][string]$ServiceName,
        [hashtable]$Logs = @{},
        [int]$Lines = 20,
        [string[]]$SecretValues = @()
    )
    $entry = $Logs[$ServiceName]
    if (-not $entry) {
        return (' Log of ' + $ServiceName + ': the step holds no log path, so this log is not in the refusal.')
    }
    $parts = @()
    foreach ($stream in @('stdout', 'stderr')) {
        $path = [string]$entry[$stream]
        if ([string]::IsNullOrWhiteSpace($path)) { continue }
        if (-not (Test-Path -LiteralPath $path)) {
            $parts += ($stream + ' log ' + $path + ': absent')
            continue
        }
        $tail = @(Get-Content -LiteralPath $path -Tail $Lines -ErrorAction SilentlyContinue)
        # Each line is masked before the lines are joined: the space form counts a
        # word of letters only as a token when it ends the line, and the join put
        # every line but the last one in the middle of a line, so a token at the
        # end of an earlier line stayed open (auditor finding, D89).
        $text = (@(@($tail) | ForEach-Object { Hide-PerplSecretValues -Text ([string]$_) -Values $SecretValues }) -join ' | ')
        if ([string]::IsNullOrWhiteSpace($text)) { $text = 'empty' }
        # The root exception travels with the tail even when it is older than the
        # tail itself: a chained traceback prints the cause first and the top
        # exception last, so twenty lines of the live FOK refusal of 02.01.2027
        # kept the ValueError about the log handler and dropped the
        # PermissionError that explains it. The first exception summary line of
        # the file is that cause; the line is masked like every other line.
        $rootLine = ''
        $reader = $null
        try {
            $reader = [System.IO.File]::OpenText($path)
            while ($null -ne ($line = $reader.ReadLine())) {
                if ($line -match '^[A-Za-z_][A-Za-z0-9_.]*(?:Error|Exception|Warning|Exit|Interrupt):\s') { $rootLine = $line; break }
            }
        } catch {
        } finally {
            if ($reader) { $reader.Dispose() }
        }
        if (-not [string]::IsNullOrWhiteSpace($rootLine)) {
            $maskedRoot = Hide-PerplSecretValues -Text $rootLine -Values $SecretValues
            if (-not $text.Contains($maskedRoot)) {
                $text = $text + ' | root exception: ' + $maskedRoot
            }
        }
        $parts += ($stream + ' log ' + $path + ': ' + $text)
    }
    return (' Log of ' + $ServiceName + ': ' + ($parts -join '; '))
}

function Test-PerplServiceOwnsPort {
    # Whether the process listening on the port is the service itself or a process
    # it started, however deep. A foreign process on that port answers health for
    # itself, and its 200 would be counted as our readiness: the service could then
    # never start and the step would still report a working vault.
    param(
        [Parameter(Mandatory=$true)][string]$ServiceName,
        [Parameter(Mandatory=$true)][int]$Port
    )
    $service = Get-CimInstance -ClassName Win32_Service -Filter ("Name='" + $ServiceName + "'") -ErrorAction SilentlyContinue
    if (-not $service) { return $false }
    $servicePid = [int]$service.ProcessId
    if ($servicePid -le 0) { return $false }
    $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)
    foreach ($listener in $listeners) {
        $ownerPid = [int]$listener.OwningProcess
        if ($ownerPid -eq $servicePid) { return $true }
        if ($ownerPid -le 0) { continue }
        if (Test-PerplProcessDescendsFrom -ProcessId $ownerPid -AncestorPid $servicePid) { return $true }
    }
    return $false
}

function Assert-PerplPostgresName {
    # Role and database names are substituted into SQL, so only safe names
    # pass: a letter or underscore first, then letters, digits and underscores.
    # A name that fails stops the step with the key name, never with the value.
    param(
        [Parameter(Mandatory=$true)][string]$Name,
        [Parameter(Mandatory=$true)][string]$Source
    )
    if ($Name -cnotmatch '^[A-Za-z_][A-Za-z0-9_]*$') {
        throw "unsafe PostgreSQL name from $Source`: '$Name'. Expected letters, digits and underscore only."
    }
    return $Name
}

function Invoke-PerplPsqlScript {
    # psql with the script on stdin. The password lives inside the script, so a
    # failing statement can echo it back in the psql error context: the caught
    # message is scrubbed of the secret before it can reach a journal or a chat.
    param(
        [Parameter(Mandatory=$true)][string]$Psql,
        [Parameter(Mandatory=$true)][string]$Arguments,
        [Parameter(Mandatory=$true)][string]$Root,
        [Parameter(Mandatory=$true)][string]$Script,
        [int]$TimeoutSec = 120,
        [hashtable]$Environment,
        [string]$Secret
    )
    try {
        return Invoke-PerplProcess -FilePath $Psql -Arguments $Arguments -WorkingDirectory $Root -TimeoutSec $TimeoutSec -StandardInput $Script -Environment $Environment
    } catch {
        $message = [string]$_.Exception.Message
        if (-not [string]::IsNullOrEmpty($Secret)) { $message = $message.Replace($Secret, '***') }
        throw ('psql failed: ' + $message)
    }
}

Invoke-PerplStep -Name 'secrets' -Body {
    $root = $script:Root
    $result = @{}

    # 1) Prefect auth strings: internal loopback credentials, generated once and
    #    reused. Prefect reads two settings: PREFECT_SERVER_API_AUTH_STRING on the
    #    process that holds the server and PREFECT_API_AUTH_STRING on every client
    #    process. Basic authentication only works while both carry the same
    #    admin:pass value, so one value is generated here and stored under both
    #    names: the wrapper injects the whole vault into every service, and the
    #    server and its clients each pick the name that belongs to them.
    $authName = 'PREFECT_SERVER_API_AUTH_STRING'
    $clientAuthName = 'PREFECT_API_AUTH_STRING'
    $existing = Read-PerplSecretValue -Name $authName
    if ($existing) {
        $auth = $existing
        $result.prefect_auth = 'reused'
    } else {
        $auth = New-PerplPrefectAuthString
        Write-PerplSecretValue -Name $authName -Value $auth | Out-Null
        $result.prefect_auth = 'generated'
    }
    if (-not ($auth -cmatch '^[\x20-\x7E]+$')) { throw 'auth string is not ASCII' }
    $result.prefect_auth_length = $auth.Length
    $clientAuth = Read-PerplSecretValue -Name $clientAuthName
    if (-not $clientAuth) {
        Write-PerplSecretValue -Name $clientAuthName -Value $auth | Out-Null
        $result.prefect_client_auth = 'generated'
    } elseif ($clientAuth -cne $auth) {
        # A different client string would answer 401 to every call. Rotating it
        # silently is forbidden, so this stops and names the conflict instead.
        throw 'prefect auth strings differ: PREFECT_API_AUTH_STRING does not match PREFECT_SERVER_API_AUTH_STRING. Silent rotation is forbidden; resolve by hand.'
    } else {
        $result.prefect_client_auth = 'reused'
    }
    $clientBack = Read-PerplSecretValue -Name $clientAuthName
    if ($clientBack -cne $auth) { throw 'prefect auth strings read-back mismatch after write' }
    # Kept in process memory only, never printed and never written to files.
    $script:PerplPrefectAuth = $auth

    # 2) Service account passwords from step 01. Step 01 resets them on every
    # run, so the store is updated unconditionally to stay in sync.
    # The account list and its secret names have one source in common.psm1: step
    # 01 creates these accounts, the password of each goes to the node store at
    # creation, and this step transfers them. A list of its own here would drift
    # from both and fail silently (defect D57).
    $accountSecrets = Get-PerplAccountSecretMap
    $storedAccounts = @()
    foreach ($acct in @($accountSecrets.Keys)) {
        # Read-only access to the single registry of common.psm1: this step
        # transfers passwords that step 01 created, it never rotates them.
        $pw = Get-PerplKnownAccountPassword -Name $acct
        # A silent skip is forbidden (defect D57): a password this step does not
        # know is the one acceptance 8.2 looks for in the store, and its absence
        # turns acceptance red with no visible cause. The step names the account
        # and stops instead of leaving the store short.
        if (-not $pw) {
            throw ('account password unknown: ' + $acct + ', no password in this run memory and none in the node store (' + $accountSecrets[$acct] + '). Step 07 cannot put it into the store, and acceptance 8.2 reads it from there. The install stops here instead of leaving acceptance without a password.')
        }
        Write-PerplSecretValue -Name $accountSecrets[$acct] -Value $pw | Out-Null
        $storedAccounts += $acct
    }
    $result.account_secrets = $storedAccounts

    # 3) Presence report: names and lengths only, never values.
    $names = @($authName, $clientAuthName) + @($accountSecrets.Values)
    $present = @()
    foreach ($n in $names) {
        $v = Read-PerplSecretValue -Name $n
        if ($v) { $present += ($n + ':' + $v.Length) }
    }
    $result.present = $present

    # 3b) Owner-delivered external secrets: DEEPSEEK_API_KEY, NGROK_AUTHTOKEN
    #     and the bridge token MCP_BEARER. The loader passes them in the WinRM
    #     process environment of this run; the owner may also set them once as
    #     machine environment variables on the node (decision of 30.12.2026),
    #     so the process value is read first and the machine value second. The
    #     configuration carries only their names: the installer neither
    #     generates nor asks for these values. A present value goes to the
    #     store and nowhere else: no copy is written to the machine-wide
    #     registry environment by this step (decision of 30.12.2026). The tunnel
    #     services get NGROK_AUTHTOKEN from their own service environment,
    #     which module 11 sets from the store, so the token is visible only to
    #     whoever can read the service parameters and not to every process on
    #     the host. An absent value is reported by name and is not a
    #     stop: these are the owner's values, their absence must not block the
    #     rest of the install, and it stays visible in the report and at
    #     acceptance. The report carries names and lengths only.
    $externalStored = @()
    $externalAbsent = @()
    $externalSources = @()
    $externalKept = @()
    $externalMap = @(
        @{ property = 'deepseek_api_key'; variable = 'DEEPSEEK_API_KEY' },
        @{ property = 'ngrok_authtoken'; variable = 'NGROK_AUTHTOKEN' },
        @{ property = 'bridge_token'; variable = 'MCP_BEARER' }
    )
    foreach ($m in $externalMap) {
        $prop = $null
        if ($cfg.secrets) { $prop = $cfg.secrets.PSObject.Properties[$m.property] }
        if (-not $prop -or [string]::IsNullOrWhiteSpace([string]$prop.Value)) {
            throw ('installer config has no secret name for ' + $m.property)
        }
        $secretName = [string]$prop.Value
        # The store wins over the environment: a value already in the node store
        # is newer than a machine variable left from an earlier run, and an old
        # variable must never overwrite it (audit item 12, 30.12.2026).
        $existing = Read-PerplSecretValue -Name $secretName
        if (-not [string]::IsNullOrWhiteSpace([string]$existing)) {
            $externalKept += ($secretName + ':' + ([string]$existing).Length)
            $externalSources += ($secretName + ':store')
            continue
        }
        $value = [Environment]::GetEnvironmentVariable($m.variable, 'Process')
        $source = 'process'
        if ([string]::IsNullOrWhiteSpace($value)) {
            # Machine scope: the owner sets the variable once per node, and every
            # new process inherits it. Where the loader already passed the value
            # in the process environment, the process value wins without a change.
            $value = [Environment]::GetEnvironmentVariable($m.variable, 'Machine')
            $source = 'machine'
        }
        if ([string]::IsNullOrWhiteSpace($value)) {
            $externalAbsent += $secretName
            continue
        }
        Write-PerplSecretValue -Name $secretName -Value $value | Out-Null
        # Read-back: the value counts only if the store returns it, the same way
        # the tunnel and the bridge will read it later.
        $back = Read-PerplSecretValue -Name $secretName
        if ([string]::IsNullOrWhiteSpace([string]$back)) {
            throw ('secret ' + $secretName + ' did not read back from the node store after write')
        }
        $externalStored += ($secretName + ':' + $value.Length)
        $externalSources += ($secretName + ':' + $source)
    }
    # 3b2) Machine variables are removed once the store holds the value: an open
    # value must not stay readable by every process on the node (audit item 11,
    # 30.12.2026). Removal happens only when the store really returns a value,
    # so a failed transfer never loses the owner's only copy.
    $removedMachine = @()
    foreach ($m in $externalMap) {
        if ([string]::IsNullOrEmpty([Environment]::GetEnvironmentVariable($m.variable, 'Machine'))) { continue }
        $propM = $null
        if ($cfg.secrets) { $propM = $cfg.secrets.PSObject.Properties[$m.property] }
        if (-not $propM) { continue }
        if ([string]::IsNullOrWhiteSpace([string](Read-PerplSecretValue -Name ([string]$propM.Value)))) { continue }
        [Environment]::SetEnvironmentVariable($m.variable, $null, 'Machine')
        $removedMachine += $m.variable
    }
    $result.external_secrets = $externalStored
    $result.external_absent = $externalAbsent
    $result.external_sources = $externalSources
    $result.external_kept = $externalKept
    $result.external_removed_machine = $removedMachine

    # 3b3) Engine server password. Engine 2.6.4 always requires a server
    #      password: without it every call answers 401, the bridge cannot reach
    #      the engine and no model answer is possible (audit item 17-1,
    #      30.12.2026). The step creates a random value once and never changes an
    #      existing one: the engine, the bridge and the worker read this same
    #      store name, so rotating it under a working node would break them. The
    #      value is never printed: the report carries the state and the length.
    $enginePwName = 'OPENCODE_SERVER_PASSWORD'
    $enginePwState = 'existing'
    $enginePwValue = Read-PerplSecretValue -Name $enginePwName
    if ([string]::IsNullOrWhiteSpace([string]$enginePwValue)) {
        $enginePwBytes = New-Object 'byte[]' 24
        $enginePwRng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        try { $enginePwRng.GetBytes($enginePwBytes) } finally { $enginePwRng.Dispose() }
        $enginePwValue = [Convert]::ToBase64String($enginePwBytes).Replace('+', '-').Replace('/', '_').TrimEnd('=')
        Write-PerplSecretValue -Name $enginePwName -Value $enginePwValue | Out-Null
        $enginePwBack = Read-PerplSecretValue -Name $enginePwName
        if ([string]::IsNullOrWhiteSpace([string]$enginePwBack)) {
            throw ('secret ' + $enginePwName + ' did not read back from the node store after write')
        }
        $enginePwState = 'generated'
    }
    $result.engine_password_name = $enginePwName
    $result.engine_password_state = $enginePwState
    $result.engine_password_length = ([string]$enginePwValue).Length

    # 3c) OPAQUE sidecar secrets. The vendor sidecar refuses to run without
    #     both values and never generates key material when it starts: a record
    #     enrolled under one key set cannot authenticate under another, and the
    #     OPRF key must be a ristretto255 scalar, so arbitrary bytes are
    #     refused. The token is free-form, random 32 bytes in base64, and this
    #     module generates it when the store has none. Key material resolves in
    #     three steps: a value already in the store is reused as is; a value in
    #     the process environment of this run is the owner's delivery, which
    #     stays an override for carrying accounts from a previous host;
    #     otherwise the packaged vendor binary generates it once with
    #     -print-keys, which prints sk:pk:oprf to stdout, writes no files and
    #     needs no Go toolchain. The output stays in memory, is checked for the
    #     documented form before it reaches the store and is stored whole. The
    #     report carries the action, length and a fingerprint, never the value.
    $opaque = @{}
    $tokenName = 'OPAQUE_SIDECAR_TOKEN'
    $tokenExisting = Read-PerplSecretValue -Name $tokenName
    if ($tokenExisting) {
        $opaque[$tokenName] = @{ action = 'reused'; length = $tokenExisting.Length }
    } else {
        $tokenBytes = New-Object byte[] 32
        [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($tokenBytes)
        $tokenValue = [Convert]::ToBase64String($tokenBytes)
        Write-PerplSecretValue -Name $tokenName -Value $tokenValue | Out-Null
        $opaque[$tokenName] = @{ action = 'generated'; length = $tokenValue.Length }
    }
    $materialName = 'OPAQUE_SERVER_KEY_MATERIAL'
    $materialValue = Read-PerplSecretValue -Name $materialName
    $materialAction = 'reused'
    if (-not $materialValue) {
        $materialValue = [Environment]::GetEnvironmentVariable($materialName, 'Process')
        $materialAction = 'owner-delivered'
    }
    if ([string]::IsNullOrWhiteSpace($materialValue)) {
        $sidecarExe = Join-Path $root 'bin\opaque-sidecar.exe'
        if (-not (Test-Path -LiteralPath $sidecarExe)) {
            throw "opaque-sidecar.exe is absent: $sidecarExe. Module 06 places it from the package inventory; a package without it is a build fault, not a reason to skip key material."
        }
        $generated = Invoke-PerplProcess -FilePath $sidecarExe -Arguments '-print-keys' -WorkingDirectory $root -TimeoutSec 120
        $materialValue = $generated.stdout.Trim()
        $materialAction = 'generated'
    }
    # Vendor format: one line, sk:pk:oprf, three base64 fields.
    if ($materialValue -notmatch '^[A-Za-z0-9+/=]+:[A-Za-z0-9+/=]+:[A-Za-z0-9+/=]+$') {
        throw 'OPAQUE_SERVER_KEY_MATERIAL is not in the documented sk:pk:oprf form: three base64 fields separated by colons. The sidecar refuses arbitrary bytes, so the value is rejected before it reaches the store.'
    }
    if ($materialAction -ne 'reused') {
        Write-PerplSecretValue -Name $materialName -Value $materialValue | Out-Null
    }
    $materialSha = [System.Security.Cryptography.SHA256]::Create()
    $materialFpBytes = $materialSha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($materialValue))
    $materialFp = -join ($materialFpBytes[0..7] | ForEach-Object { $_.ToString('X2') })
    $opaque[$materialName] = @{ action = $materialAction; length = $materialValue.Length; fingerprint = $materialFp }
    $result.opaque_secrets = $opaque

    # 4) Api sources and virtual environment. The sources travel in the package
    # as an inventoried catalog; the venv is built here with the base
    # interpreter of module 02 from requirements\agentsecrets.txt, the hashed
    # lock built from the freeze of the live venv on laptop_2
    # (tools/gen-agentsecrets-hashes.py). The vendor requirements.txt is not an
    # install source: it lists direct dependencies only, with one open range
    # (argon2-cffi>=23.1.0) and one extras line (uvicorn[standard]==0.34.0), so
    # pip --require-hashes cannot install it. It is checked instead: its
    # fingerprint must equal the pin below, and a substituted or edited source
    # tree stops this step before pip runs.
    $apiSrc = Join-Path $root 'releases\as-server-src\agentsecrets-server-main'
    if (-not (Test-Path -LiteralPath $apiSrc)) {
        throw "AgentSecretsApi application directory is absent: $apiSrc. This module creates the Api service, so the sources must be in the package."
    }
    $requirements = Join-Path $apiSrc 'requirements.txt'
    if (-not (Test-Path -LiteralPath $requirements)) {
        throw "API sources have no requirements.txt: $requirements"
    }
    $vendorSize = 1348
    $vendorSha = 'D7E1E9DADE1EE1E5526EAA7FC7F5016E1FA9646285D056325503412BF394957B'
    $vendorGotSize = (Get-Item -LiteralPath $requirements).Length
    $vendorGotSha = Get-PerplFileHash -Path $requirements
    if ($vendorGotSize -ne $vendorSize -or $vendorGotSha -ne $vendorSha) {
        throw ("vendor requirements.txt does not match the pinned fingerprint: size $vendorGotSize vs $vendorSize, sha256 $vendorGotSha vs $vendorSha. The shipped sources were substituted or edited, and this step stops before pip runs.")
    }
    $result.api_vendor = @{ size = $vendorGotSize; sha256 = $vendorGotSha }

    #    The lock is checked before pip runs, the same way module 08 checks the
    #    prefect tree: a pin line without a hash continuation, or a file without
    #    any hash at all, is a file that lost its hashes, not a tree to install.
    #    The lock is read from the package directory, not from the install root
    #    (D42, FOK window 8r6): 12-catalog copies requirements into the root, and
    #    it runs AFTER 07 in the install order, so on a clean node the root path
    #    was always absent and this step failed with "hashed requirements lock is
    #    absent". The module order stays as it is: the package is a legitimate
    #    source, the lock checks (pin lines and --hash=sha256 lines) stay in
    #    place, the vendor requirements.txt fingerprint check is untouched, and
    #    pip receives the same file.
    if (-not $env:PERPL_INSTALLER_DIR) {
        throw "PERPL_INSTALLER_DIR is not set: the requirements lock is read from the package, and without the package directory this step cannot check it."
    }
    $lock = Join-Path $env:PERPL_INSTALLER_DIR 'requirements\agentsecrets.txt'
    if (-not (Test-Path -LiteralPath $lock)) {
        throw "hashed requirements lock is absent: $lock. The package carries requirements from the repository; a package without it is a build fault, and the vendor requirements.txt cannot replace it because it has no hashes."
    }
    $lockLines = @(Get-Content -LiteralPath $lock)
    $unhashed = @($lockLines | Where-Object { $_ -match '^[A-Za-z0-9]' -and -not ([string]$_).TrimEnd().EndsWith('\') })
    if ($unhashed.Count -gt 0) {
        throw "requirements $lock has $($unhashed.Count) pin lines without hashes, first: $($unhashed[0]). pip --require-hashes would refuse this tree; regenerate the file with tools/gen-agentsecrets-hashes.py and review the diff."
    }
    $hashLines = @($lockLines | Where-Object { $_ -match '^\s+--hash=sha256:[0-9a-f]{64}\s*\\?$' })
    if ($hashLines.Count -lt 1) {
        throw "requirements $lock carries no --hash=sha256 lines. pip --require-hashes would refuse this tree; regenerate the file with tools/gen-agentsecrets-hashes.py and review the diff."
    }
    $result.api_hashes = $hashLines.Count
    $apiVenv = Join-Path $root 'releases\as-venv'
    $apiUvicorn = Join-Path $apiVenv 'Scripts\uvicorn.exe'
    if (Test-Path -LiteralPath $apiUvicorn) {
        $result.api_venv = 'present'
    } else {
        $basePy = Join-Path $root 'releases\python\python.exe'
        if (-not (Test-Path -LiteralPath $basePy)) {
            throw "base interpreter is absent: $basePy. Module 02 provisions releases\python; this is a step order fault, not a reason to skip."
        }
        $null = Invoke-PerplProcess -FilePath $basePy -Arguments ('-m venv "' + $apiVenv + '"') -WorkingDirectory $root -TimeoutSec 900
        $venvPy = Join-Path $apiVenv 'Scripts\python.exe'
        if (-not (Test-Path -LiteralPath $venvPy)) { throw "venv was not created: $venvPy" }
        Register-PerplRollback -Undo { param($p) if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force } } -UndoArgs @($apiVenv)
        $pipArgs = '-m pip install --no-input --disable-pip-version-check --requirement "' + $lock + '" --require-hashes'
        $null = Invoke-PerplProcess -FilePath $venvPy -Arguments $pipArgs -WorkingDirectory $root -TimeoutSec 3600
        if (-not (Test-Path -LiteralPath $apiUvicorn)) { throw "uvicorn.exe did not appear after pip install: $apiUvicorn" }
        $result.api_venv = 'created'
    }

    # 5) Api database and role. Both are created here: after initdb of module 06
    #    and before the Api service exists, because the Api has nowhere to
    #    connect before this point. Non-secret connection parameters come from
    #    the .env of the shipped sources when that file is present, otherwise
    #    from the defaults the application declares itself (core\settings\base.py
    #    checked on the node 29.12.2026: POSTGRES_DB agentsecrets, POSTGRES_USER
    #    postgres, POSTGRES_HOST localhost, POSTGRES_PORT 5432). The role
    #    password is generated here and stored in the vault; when the node
    #    already has the application .env, its password is taken instead, so a
    #    running Api keeps the credentials it starts with. The vendor reads
    #    settings through python-decouple, whose Config.get checks os.environ
    #    before the repository file (decouple.py lines 86-89, read on the node),
    #    so an environment value wins over the file wherever it is provided.
    #
    #    psql runs as a child of the installer with the password inside the SQL
    #    on stdin: the connection arguments never carry a secret, and the child
    #    environment carries the password only for the verification call.
    $psql = Join-Path $root 'releases\pgsql\bin\psql.exe'
    if (-not (Test-Path -LiteralPath $psql)) {
        throw "psql.exe is absent: $psql. Module 06 unpacks releases\pgsql; this is a step order fault, not a reason to skip."
    }
    $svc = @{}
    foreach ($s in @($cfg.services)) { $svc[[string]$s.name] = $s }
    $pgAccount = [string]$svc['AgentSecretsPostgres'].account
    if ([string]::IsNullOrWhiteSpace($pgAccount)) { throw 'installer config has no account for AgentSecretsPostgres' }
    $envFile = Join-Path $apiSrc '.env'
    $dbName = Get-PerplApiDatabaseSetting -Path $envFile -Key 'POSTGRES_DB'
    $dbRole = Get-PerplApiDatabaseSetting -Path $envFile -Key 'POSTGRES_USER'
    $paramsSource = 'env'
    if (-not $dbName) { $dbName = 'agentsecrets'; $paramsSource = 'defaults' }
    if (-not $dbRole) { $dbRole = 'postgres'; $paramsSource = 'defaults' }
    $null = Assert-PerplPostgresName -Name $dbName -Source 'POSTGRES_DB'
    $null = Assert-PerplPostgresName -Name $dbRole -Source 'POSTGRES_USER'

    # The vault value is authoritative: rotating the role password on every run
    # would break a working Api, so a new password is generated only when the
    # vault has none.
    $dbPassword = Read-PerplSecretValue -Name 'POSTGRES_PASSWORD'
    $passwordAction = 'reused'
    if (-not $dbPassword) {
        # A node that already carries the application .env has a password the
        # running Api may be using right now. Taking that value keeps password
        # authentication working instead of silently breaking it; the value goes
        # to the vault and is never printed or journalled.
        $dbPassword = Get-PerplApiDatabaseSetting -Path $envFile -Key 'POSTGRES_PASSWORD'
        if ($dbPassword) { $passwordAction = 'reused-from-env' }
    }
    if (-not $dbPassword) {
        $bytes = New-Object byte[] 32
        [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
        $dbPassword = [Convert]::ToBase64String($bytes)
        $passwordAction = 'generated'
    }
    if ($passwordAction -ne 'reused') {
        Write-PerplSecretValue -Name 'POSTGRES_PASSWORD' -Value $dbPassword | Out-Null
    }
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $fpBytes = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($dbPassword))
    $fingerprint = -join ($fpBytes[0..7] | ForEach-Object { $_.ToString('X2') })
    $pwSql = $dbPassword.Replace("'", "''")
    # An existing role keeps its password unless this run generated a new one:
    # the ALTER branch exists only so a fresh vault and an old role converge.
    if ($passwordAction -eq 'generated') {
        $alterLine = 'ALTER ROLE "' + $dbRole + '" WITH LOGIN PASSWORD ' + "'" + $pwSql + "';"
    } else {
        $alterLine = 'NULL;'
    }
    $applySql = @'
\set ON_ERROR_STOP on
DO $do$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{0}') THEN
        CREATE ROLE "{0}" LOGIN PASSWORD '{2}';
    ELSE
        {3}
    END IF;
END
$do$;
SELECT format('CREATE DATABASE %I OWNER %I', '{1}', '{0}')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = '{1}')
\gexec
'@ -f $dbRole, $dbName, $pwSql, $alterLine

    # -w: never ask for a password. A cluster whose pg_hba demands one then
    # fails in seconds with a clear message instead of waiting for the timeout.
    $psqlArgs = '-X -q -w -v ON_ERROR_STOP=1 -A -t -h 127.0.0.1 -p 5432 -U ' + $pgAccount + ' -d postgres'
    # Superuser of a fresh cluster is the account that ran initdb, and initdb of
    # module 06 runs without auth flags, so loopback is trusted. A different
    # configuration stops here with the psql error rather than guessing a
    # password nobody generated.
    $probe = Invoke-PerplPsqlScript -Psql $psql -Arguments $psqlArgs -Root $root -TimeoutSec 120 -Script 'SELECT current_user;'
    $superUser = $probe.stdout.Trim()
    if ($superUser -cne $pgAccount) { throw "psql connected as '$superUser', expected '$pgAccount'. Check pg_hba.conf and the service account of AgentSecretsPostgres." }
    # Whether the database exists before this run decides what may happen to a
    # missing ENCRYPTION_KEY in 5a: a new database can take a new key, an existing
    # one keeps its own key or refuses by name.
    $dbProbe = Invoke-PerplPsqlScript -Psql $psql -Arguments $psqlArgs -Root $root -TimeoutSec 120 -Secret $dbPassword -Script ("SELECT 'exists=' || count(*) FROM pg_database WHERE datname = '" + $dbName + "';")
    $dbPreexisting = ($dbProbe.stdout -match 'exists=1') -as [bool]
    $null = Invoke-PerplPsqlScript -Psql $psql -Arguments $psqlArgs -Root $root -TimeoutSec 300 -Script $applySql -Secret $dbPassword
    $readBack = Invoke-PerplPsqlScript -Psql $psql -Arguments $psqlArgs -Root $root -TimeoutSec 120 -Secret $dbPassword -Script ("SELECT 'role=' || count(*) FROM pg_roles WHERE rolname = '" + $dbRole + "';" + "`n" + "SELECT 'db=' || count(*) FROM pg_database WHERE datname = '" + $dbName + "';" + "`n")
    $roleSeen = ($readBack.stdout -match 'role=1') -as [bool]
    $dbSeen = ($readBack.stdout -match 'db=1') -as [bool]
    if (-not $roleSeen) { throw "role $dbRole is absent after the create step (read-back)" }
    if (-not $dbSeen) { throw "database $dbName is absent after the create step (read-back)" }
    # Live proof that the role and database work: connect as the role itself.
    # The password reaches only this child process through PGPASSWORD, never the
    # command line and never the installer environment.
    $roleArgs = '-X -q -w -v ON_ERROR_STOP=1 -A -t -h 127.0.0.1 -p 5432 -U ' + $dbRole + ' -d ' + $dbName
    $roleProbe = Invoke-PerplPsqlScript -Psql $psql -Arguments $roleArgs -Root $root -TimeoutSec 120 -Environment @{ 'PGPASSWORD' = $dbPassword } -Secret $dbPassword -Script ('SELECT current_user || ' + "'@'" + ' || current_database();')
    $roleConn = $roleProbe.stdout.Trim()
    if ($roleConn -cne ($dbRole + '@' + $dbName)) { throw "role connection returned '$roleConn', expected '$dbRole@$dbName'" }
    $result.api_database = @{
        database = $dbName
        role = $dbRole
        parameters = $paramsSource
        password = $passwordAction
        password_length = $dbPassword.Length
        password_fingerprint = $fingerprint
        verified = $roleConn
    }

    # 5a) Application .env of the Api. The vendor reads its settings through
    #     python-decouple, which looks at the .env next to the application, and
    #     the Api service starts with AppDirectory pointing at the Api sources,
    #     so this file is where the running Api learns the role created above.
    #     The catalog flow perpl-db-backup reads the same file (flow.py needs
    #     POSTGRES_USER, POSTGRES_DB and POSTGRES_PASSWORD), while the package
    #     carries no .env by design (tools\build-fok-package.ps1 excludes it and
    #     only .env.example travels). Without the file a clean node gets neither
    #     an Api that can authenticate nor a first backup that can start, so the
    #     installer writes it once the role and the database are proven live.
    #     Values are exactly the ones this step used, so the file and the role
    #     cannot disagree. Access is cut to SYSTEM, Administrators and the
    #     service account of the Api, the same icacls shape module 11 uses for
    #     the bridge policy, because the file holds the role password. A node
    #     that already has the file keeps its bytes: its values were read above
    #     and the role was built to match, and rewriting would rotate settings
    #     under a working Api. The password is never printed or journalled.
    $apiAccount = [string]$svc['AgentSecretsApi'].account
    if ([string]::IsNullOrWhiteSpace($apiAccount)) { throw 'installer config has no account for AgentSecretsApi' }
    # The catalog flow perpl-db-backup runs on the Prefect worker, and the worker
    # service runs under its own account, not under the Api account. The auditor
    # finding of 30.12.2026 proved that a .env readable by the Api account alone
    # is closed for catalog/perpl-db-backup/flow.py, which reads POSTGRES_* from
    # this very file: the first backup would fail on access denied. The worker
    # account therefore gets read as well, and not only on a fresh write: a node
    # that already carries the file gets the missing read granted in place,
    # because the values stay untouched and only the access list grows.
    $workerAccount = [string]$svc['perpl-worker'].account
    if ([string]::IsNullOrWhiteSpace($workerAccount)) { throw 'installer config has no account for perpl-worker' }
    # 5a1) Values the Api reads without a default. The shipped
    #      core\settings\base.py takes SECRET_KEY, ALLOWED_HOSTS and
    #      ENCRYPTION_KEY with no fallback (lines 25-26 and 203), and SETTINGS
    #      selects the settings module of the vendor (dev when unset, manage.py
    #      and core\asgi.py). The live run of 01.01.2027 on the auditor stand
    #      proved the cost of a missing one: manage.py migrate stopped with
    #      decouple.UndefinedValueError before touching the database. The shape
    #      of the values is the one that stand accepted: SECRET_KEY is base64 of
    #      48 random bytes, ENCRYPTION_KEY is a Fernet key, base64url of 32 random
    #      bytes with its padding sign. Both are generated once and kept in the
    #      node store, so a repeat install keeps the values it started with.
    #      ENCRYPTION_KEY decrypts the secret rows of the database: a new key over
    #      a live database would leave every stored secret unreadable, so an
    #      absent or malformed key there is a refusal by name, never a new value.
    #      ALLOWED_HOSTS is the loopback pair the service listens on and stays a
    #      literal. The OPAQUE address follows the arguments of the sidecar
    #      service in the installer config, never a hardcoded port, and the Api
    #      receives the same token the sidecar service gets: without both the
    #      vendor raises OPAQUE sidecar is not configured on every enrollment
    #      (apps\accounts\opaque.py lines 36-39). Values are never printed.
    $apiEnvRequired = @('SETTINGS', 'ALLOWED_HOSTS', 'SECRET_KEY', 'ENCRYPTION_KEY', 'OPAQUE_SIDECAR_URL', 'OPAQUE_SIDECAR_TOKEN')
    $apiSettings = 'prod'
    $allowedHosts = '127.0.0.1 localhost'
    $appSecrets = @{}
    $envExists = [bool](Test-Path -LiteralPath $envFile)
    $secretKeyValue = Read-PerplSecretValue -Name 'SECRET_KEY'
    if ($secretKeyValue) {
        $appSecrets['SECRET_KEY'] = @{ action = 'reused'; length = $secretKeyValue.Length }
    } else {
        $secretKeyBytes = New-Object byte[] 48
        [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($secretKeyBytes)
        $secretKeyValue = [Convert]::ToBase64String($secretKeyBytes)
        Write-PerplSecretValue -Name 'SECRET_KEY' -Value $secretKeyValue | Out-Null
        $appSecrets['SECRET_KEY'] = @{ action = 'generated'; length = $secretKeyValue.Length }
    }
    $encryptionKeyValue = Read-PerplSecretValue -Name 'ENCRYPTION_KEY'
    if ($encryptionKeyValue) {
        if ($encryptionKeyValue -cnotmatch '^[A-Za-z0-9_-]{43}=$') {
            throw ('ENCRYPTION_KEY in the store is not a Fernet key: 43 url-safe base64 characters and one padding sign were expected, the stored value has ' + $encryptionKeyValue.Length + ' characters. The key decrypts the secret rows of the database, so it is neither replaced nor guessed; restore it from the node backup.')
        }
        $appSecrets['ENCRYPTION_KEY'] = @{ action = 'reused'; length = $encryptionKeyValue.Length }
    } elseif ($dbPreexisting -or $envExists) {
        throw ('ENCRYPTION_KEY is absent from the store while the Api database ' + $dbName + ' or its .env already exists: the secret rows are encrypted with that key, so a new one would make them unreadable. Restore the key into the store (the node backup keeps it next to the dump) or remove the database and let this step create everything again.')
    } else {
        $encryptionKeyBytes = New-Object byte[] 32
        [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($encryptionKeyBytes)
        $encryptionKeyValue = [Convert]::ToBase64String($encryptionKeyBytes).Replace('+', '-').Replace('/', '_')
        Write-PerplSecretValue -Name 'ENCRYPTION_KEY' -Value $encryptionKeyValue | Out-Null
        $appSecrets['ENCRYPTION_KEY'] = @{ action = 'generated'; length = $encryptionKeyValue.Length }
    }
    $opaqueSidecarUrl = $null
    foreach ($s in @($cfg.services)) {
        if ([string]$s.name -ne 'AgentSecretsOpaque') { continue }
        if ([string]$s.arguments -match '-addr\s+(\S+)') { $opaqueSidecarUrl = 'http://' + $Matches[1] }
    }
    if (-not $opaqueSidecarUrl) {
        throw 'installer config carries no -addr for AgentSecretsOpaque: the Api cannot be pointed at the OPAQUE sidecar, and a guessed address would fail only at the first login.'
    }
    $opaqueSidecarToken = Read-PerplSecretValue -Name 'OPAQUE_SIDECAR_TOKEN'
    if (-not $opaqueSidecarToken) {
        throw 'OPAQUE_SIDECAR_TOKEN is absent from the store although 3c creates it: the Api would answer OPAQUE sidecar is not configured on every enrollment, so the step stops instead of starting a half-working vault.'
    }
    $appSecrets['SETTINGS'] = @{ action = 'literal'; value = $apiSettings }
    $appSecrets['ALLOWED_HOSTS'] = @{ action = 'literal'; value = $allowedHosts }
    $appSecrets['OPAQUE_SIDECAR_URL'] = @{ action = 'service-arguments'; value = $opaqueSidecarUrl }
    $appSecrets['OPAQUE_SIDECAR_TOKEN'] = @{ action = 'reused'; length = $opaqueSidecarToken.Length }
    $result.api_app_secrets = $appSecrets
    $envState = 'existing'
    if (-not (Test-Path -LiteralPath $envFile)) {
        $envText = 'POSTGRES_HOST=127.0.0.1' + "`r`n" +
            'POSTGRES_PORT=5432' + "`r`n" +
            'POSTGRES_DB=' + $dbName + "`r`n" +
            'POSTGRES_USER=' + $dbRole + "`r`n" +
            'POSTGRES_PASSWORD=' + $dbPassword + "`r`n" +
            'SETTINGS=' + $apiSettings + "`r`n" +
            'ALLOWED_HOSTS=' + $allowedHosts + "`r`n" +
            'SECRET_KEY=' + $secretKeyValue + "`r`n" +
            'ENCRYPTION_KEY=' + $encryptionKeyValue + "`r`n" +
            'OPAQUE_SIDECAR_URL=' + $opaqueSidecarUrl + "`r`n" +
            'OPAQUE_SIDECAR_TOKEN=' + $opaqueSidecarToken + "`r`n"
        Register-PerplRollback -Undo { param($p) if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Force } } -UndoArgs @($envFile)
        [System.IO.File]::WriteAllText($envFile, $envText, (New-Object System.Text.ASCIIEncoding))
        & icacls $envFile /inheritance:r /grant:r '*S-1-5-18:(F)' '*S-1-5-32-544:(F)' ($apiAccount + ':(R)') ($workerAccount + ':(R)') | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "icacls of the application .env returned $LASTEXITCODE" }
        $envState = 'written'
    }
    # A node that already has the file keeps its bytes and its own access list:
    # only the reads this step now needs are added, no inheritance is cut and no
    # existing entry is replaced, so a working Api does not lose access. icacls
    # with /grant adds or updates the entries of the named accounts only.
    if ($envState -eq 'existing') {
        # A file that worked before this task may predate the values the vendor
        # requires without a default. Rewriting it silently would rotate settings
        # under a working Api, and starting the Api on a file without SECRET_KEY
        # stops at import, so the absent names are listed and the file is left as
        # it is.
        $envMissing = @($apiEnvRequired | Where-Object { -not (Get-PerplApiDatabaseSetting -Path $envFile -Key $_) })
        if ($envMissing.Count -gt 0) { throw ('application .env ' + $envFile + ' lacks values the vendor requires without a default: ' + ($envMissing -join ', ') + '. The file was left untouched: rewriting it would rotate settings under a working Api. Put the missing values in place (the store keeps SECRET_KEY, ENCRYPTION_KEY and OPAQUE_SIDECAR_TOKEN) or remove the file and let this step write all of it again.') }
        # A file that worked before can still carry other values than the store:
        # migrations would then run with one set and the service with another,
        # and nothing in the log would say so. The three values that cannot be
        # regenerated are compared by fingerprint and never printed.
        foreach ($k in @('SECRET_KEY', 'ENCRYPTION_KEY', 'OPAQUE_SIDECAR_TOKEN')) {
            $storeValue = ''
            if ($k -eq 'SECRET_KEY') { $storeValue = $secretKeyValue }
            elseif ($k -eq 'ENCRYPTION_KEY') { $storeValue = $encryptionKeyValue }
            else { $storeValue = $opaqueSidecarToken }
            $fileValue = Get-PerplApiDatabaseSetting -Path $envFile -Key $k
            if ($fileValue -and $storeValue -and ($fileValue -cne $storeValue)) {
                throw ('application .env ' + $envFile + ' carries ' + $k + ' that differs from the store: the file has ' + (Get-PerplValueFingerprint -Value $fileValue) + ', the store has ' + (Get-PerplValueFingerprint -Value $storeValue) + '. Migrations and the service would run with different values, so the step stops; align the file with the store.')
            }
        }
        # A file that agrees with the store passes this point unchanged.
        & icacls $envFile /grant ($apiAccount + ':(R)') ($workerAccount + ':(R)') | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "icacls of the existing application .env returned $LASTEXITCODE" }
    }
    # Read-back of the access list for both branches: the file is only reported as
    # ready when the Api account and the worker account are really on it.
    $envAcl = (Get-Acl -LiteralPath $envFile).Access | ForEach-Object { $_.IdentityReference.Value }
    foreach ($need in @($apiAccount, $workerAccount)) {
        if (-not ($envAcl -match [regex]::Escape([string]$need))) { throw "read-back ACL of the application .env: account $need is absent" }
    }
    if ($envState -eq 'written') {
        $envUser = Get-PerplApiDatabaseSetting -Path $envFile -Key 'POSTGRES_USER'
        $envDb = Get-PerplApiDatabaseSetting -Path $envFile -Key 'POSTGRES_DB'
        $envPw = Get-PerplApiDatabaseSetting -Path $envFile -Key 'POSTGRES_PASSWORD'
        if (($envUser -cne $dbRole) -or ($envDb -cne $dbName) -or ($envPw -cne $dbPassword)) {
            throw 'read-back of the application .env written by this step does not match the role of this step'
        }
        # The values without a default are read back too: a file missing one of
        # them stops the Api at startup, and this step never hands over such a
        # file as ready.
        $envMissingApp = @()
        foreach ($k in $apiEnvRequired) {
            if (-not (Get-PerplApiDatabaseSetting -Path $envFile -Key $k)) { $envMissingApp += $k }
        }
        if ($envMissingApp.Count -gt 0) {
            throw ('read-back of the application .env written by this step: values are absent ' + ($envMissingApp -join ', ') + '. The Api reads them without a default.')
        }
    }
    $result.api_env = @{
        state = $envState
        path = $envFile
        acl = 'system+administrators+api-account-read+worker-account-read'
    }

    # 5a2) Backup directory of the vault database. The catalog flow perpl-db-backup
    #      writes the dump of this database there and, next to the dump, the
    #      ENCRYPTION_KEY under <dump>.encryption_key (D74), while the application
    #      .env above is closed to everyone but two services. The flow creates the
    #      directory itself on its first run, and a directory created under the
    #      root inherits the access list of the root: any local user could read the
    #      key and the dump although the .env is closed (auditor finding, D82).
    #      The installer creates the directory here and cuts inheritance, so the
    #      flow finds it in place and its own creation does nothing. SYSTEM and the
    #      administrators keep full control because a restore is run by an
    #      administrator from these files; the account that runs flows gets modify.
    #      Entries given here are inherited by everything written under the
    #      directory afterwards. Files that already exist keep the entries they
    #      have: narrowing a node's old files is not this step's business, and this
    #      step does not rewrite them.
    $backupDir = Join-Path $root 'state\backups'
    $backupDirState = 'existing'
    if (-not (Test-Path -LiteralPath $backupDir)) {
        New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
        # The directory is this installer's artifact, so the rollback takes it away
        # with whatever the backup flow has put there: the rollback removes the
        # vault database the dump was taken from as well, and a dump without its
        # database explains nothing.
        Register-PerplRollback -Undo { param($p) if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force } } -UndoArgs @($backupDir)
        $backupDirState = 'created'
    }
    & icacls $backupDir /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' ($workerAccount + ':(OI)(CI)M') | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "icacls of the backup directory returned $LASTEXITCODE" }
    $result.backup_dir = @{
        state = $backupDirState
        path = $backupDir
        acl = 'system+administrators-full+worker-account-modify'
    }

    # 5a3) Work directory of the vault CLI flows. Four catalog flows and the
    #      health check use state\ascli for their files: as-seed writes
    #      seed-out.json, as-cli writes cmd.json and out.json, the key probe
    #      writes its report there, asdoctor and perpl-health-check read it back.
    #      The installer never created the directory, so the first of those runs
    #      created it under the root and it inherited the access list of the
    #      root: any local user could read and rewrite the files of a vault
    #      operation, the seed output included (D92, the same defect class as the
    #      backup directory of 5a2 and the auditor finding D82). The installer
    #      creates the directory here and cuts inheritance, the same way and for
    #      the same reason. SYSTEM and the administrators keep full control; the
    #      account that runs flows gets modify. Entries given here are inherited
    #      by everything written under the directory afterwards, and files that
    #      already exist keep the entries they have.
    $ascliDir = Join-Path $root 'state\ascli'
    $ascliDirState = 'existing'
    if (-not (Test-Path -LiteralPath $ascliDir)) {
        New-Item -ItemType Directory -Path $ascliDir -Force | Out-Null
        # The directory is this installer's artifact, so the rollback takes it
        # away with whatever the flows have put there: a file of a vault
        # operation without the vault it belongs to explains nothing.
        Register-PerplRollback -Undo { param($p) if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force } } -UndoArgs @($ascliDir)
        $ascliDirState = 'created'
    }
    & icacls $ascliDir /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' ($workerAccount + ':(OI)(CI)M') | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "icacls of the vault flow directory returned $LASTEXITCODE" }
    $result.ascli_dir = @{
        state = $ascliDirState
        path = $ascliDir
        acl = 'system+administrators-full+worker-account-modify'
    }

    # 5b) Schema of the Api database. Django owns the schema and ships its
    #     migrations with the sources, so they are applied here, right after the
    #     database exists and before the Api service is created: a service that
    #     starts against an empty schema answers 500 on every vault read and
    #     looks like a broken program. The vendor does the same on every
    #     container boot (entrypoint.sh runs manage.py migrate --noinput unless
    #     RUN_MIGRATIONS is false), so this is the vendor step, run once by the
    #     installer. The command is fixed; connection parameters travel only in
    #     the child environment, the password included, and the value is masked
    #     in any failure text.
    $apiPy = Join-Path $apiVenv 'Scripts\python.exe'
    $managePy = Join-Path $apiSrc 'manage.py'
    if (-not (Test-Path -LiteralPath $managePy)) {
        throw "manage.py is absent: $managePy. The shipped sources carry it; its absence means the carrier tree is broken, not that this step can be skipped."
    }
    if (-not (Test-Path -LiteralPath $apiPy)) {
        throw "Api interpreter is absent: $apiPy. Step 4 builds releases\as-venv; this is a step order fault, not a reason to skip migrations."
    }
    # 5b-0) Log directory of the vendor sources, opened to the Api account before
    #       the first touch. The Django settings create logs\ and a
    #       RotatingFileHandler inside it while the settings load, so the migrate
    #       below, run by the elevated installer, creates logs\django.log owned by
    #       the administrator. The service then starts as its own account and
    #       cannot write that file: live FOK 02.01.2027, AgentSecretsApi failed
    #       with PermissionError [Errno 13] on releases\as-server-src\
    #       agentsecrets-server-main\logs\django.log, restarted six times and
    #       answered nothing on /health for 120 s. The right is granted on the
    #       directory with inheritance down, before any file exists, so every
    #       file the administrator creates inside it inherits Modify and the
    #       service account writes it; a file left from an earlier run is covered
    #       too, an inheritable entry added to a directory reaches the children
    #       that already exist. Migrate stays under the installer on purpose: its
    #       connection parameters travel only in the child environment, and a
    #       one-shot task under the service account would carry the database
    #       password into the task definition, while the initdb precedent of
    #       module 06 passes paths only.
    $apiLogDir = Join-Path $apiSrc 'logs'
    $apiLogAccount = [string]$svc['AgentSecretsApi'].account
    if ([string]::IsNullOrWhiteSpace($apiLogAccount)) {
        throw 'installer config has no account for AgentSecretsApi: the log directory of the vendor sources cannot be opened to the account that writes it'
    }
    if (-not (Test-Path -LiteralPath $apiLogDir)) {
        New-Item -ItemType Directory -Path $apiLogDir -Force | Out-Null
        Register-PerplRollback -Undo { param($p) if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force } } -UndoArgs @($apiLogDir)
    }
    $apiLogRight = Grant-PerplAclSid -Path $apiLogDir -Account $apiLogAccount -Rights 'Modify'
    $result.api_source_logs = @{
        path = $apiLogDir
        account = $apiLogAccount
        acl = $apiLogRight.state
    }
    $migrateEnv = @{
        'POSTGRES_HOST' = '127.0.0.1'
        'POSTGRES_PORT' = '5432'
        'POSTGRES_DB' = $dbName
        'POSTGRES_USER' = $dbRole
        'POSTGRES_PASSWORD' = $dbPassword
        'SETTINGS' = $apiSettings
        'ALLOWED_HOSTS' = $allowedHosts
        'SECRET_KEY' = $secretKeyValue
        'ENCRYPTION_KEY' = $encryptionKeyValue
        'OPAQUE_SIDECAR_URL' = $opaqueSidecarUrl
        'OPAQUE_SIDECAR_TOKEN' = $opaqueSidecarToken
        'PYTHONUTF8' = '1'
        'PYTHONIOENCODING' = 'utf-8'
    }
    $migrateArgs = '"' + $managePy + '" migrate --noinput'
    try {
        $migrate = Invoke-PerplProcess -FilePath $apiPy -Arguments $migrateArgs -WorkingDirectory $apiSrc -TimeoutSec 1800 -Environment $migrateEnv -Secret $dbPassword
    } catch {
        throw ('migrations of the Api database failed: ' + $_.Exception.Message + '. The schema stays behind the sources and the Api would answer 500 on every vault read; the step stops before the service is created.')
    }
    # Read-back of the key tables: a zero exit code alone does not prove the
    # schema, the tables have to be there. Names come from the vendor models
    # (db_table of apps\secrets_app and apps\workspaces) and from Django itself.
    $requiredTables = @('django_migrations', 'projects', 'secrets', 'secret_versions', 'workspaces', 'agent_tokens', 'audit_logs')
    $tableSql = "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename IN (" + ((@($requiredTables | ForEach-Object { "'" + $_ + "'" })) -join ', ') + ') ORDER BY tablename;'
    $tableProbe = Invoke-PerplPsqlScript -Psql $psql -Arguments $roleArgs -Root $root -TimeoutSec 120 -Environment @{ 'PGPASSWORD' = $dbPassword } -Secret $dbPassword -Script $tableSql
    $tablesSeen = @($tableProbe.stdout -split "`n" | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    $tablesMissing = @($requiredTables | Where-Object { $tablesSeen -notcontains $_ })
    if ($tablesMissing.Count -gt 0) {
        throw ('Api database schema is incomplete after migrate: missing ' + ($tablesMissing -join ', ') + ' of ' + $requiredTables.Count + ' key tables. The exit code of migrate is not proof of the schema.')
    }
    $result.api_schema = @{
        migrate = ('exit ' + $migrate.exit)
        tables = $tablesSeen.Count
        required = $requiredTables.Count
    }

    # 6) AgentSecretsApi and AgentSecretsOpaque. Their program exists only now,
    # which is why module 06 leaves them out.
    $nssm = Get-PerplNssm -NssmPath (Join-Path $root 'releases\nssm\nssm.exe')
    $targets = @{
        'AgentSecretsApi' = @{ program = $apiUvicorn; dir = $apiSrc }
        'AgentSecretsOpaque' = @{ program = (Join-Path $root 'bin\opaque-sidecar.exe'); dir = $root }
    }
    $created = @{}
    foreach ($n in @('AgentSecretsApi', 'AgentSecretsOpaque')) {
        $svcCfg = $null
        foreach ($s in @($cfg.services)) {
            if ([string]$s.name -eq $n) { $svcCfg = $s }
        }
        if (-not $svcCfg) { throw "installer config has no service $n" }
        if ([string]::IsNullOrWhiteSpace([string]$svcCfg.arguments)) { throw "installer config has no arguments for service $n" }
        $acct = [string]$svcCfg.account
        if ([string]::IsNullOrWhiteSpace($acct)) { throw "installer config has no account for $n" }
        $pw = Get-PerplAccountPassword -Name $acct
        $r = Install-PerplNssmService -NssmPath $nssm -ServiceName $n -Program $targets[$n].program -Arguments ([string]$svcCfg.arguments) -AppDirectory $targets[$n].dir -AppExit 'Restart' -ObjectName (('.\' + $acct)) -ObjectPassword $pw
        $created[$n] = $r.created
    }
    $result.services_created = $created

    # 6a) Logs for both services. A readiness refusal has to show why the service
    #     did not come up, and nssm keeps no output unless it is told where: without
    #     these files the tail of a refusal would always be empty (D77, one clean
    #     install of five answered 0 on /health and left nothing behind). Rotation
    #     turns the previous run into .1, so a later start does not erase the log of
    #     the run that failed.
    $logDir = Join-Path $root 'logs'
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
    # The two services write these files under their own account, so the right on
    # the log directory is granted explicitly instead of resting on inheritance: a
    # directory the installer has just created hands write access to nobody by
    # itself (the live shape of the accounts module, traverse on the parents and
    # modify on the target). Each grant is checked by the exit code of icacls, so a
    # silent refusal cannot pass for success, and the granted entry is registered
    # for removal by SID. The log directory is not removed by the rollback: the
    # refusal that matters is read after it, and a full uninstall without
    # -KeepState takes logs with the rest of the tree (window rule, auditor
    # finding D79).
    $logAccounts = @([string]$svc['AgentSecretsApi'].account, [string]$svc['AgentSecretsOpaque'].account) |
        Where-Object { -not [string]::IsNullOrWhiteSpace($_) } | Select-Object -Unique
    foreach ($logAccount in @($logAccounts)) {
        & icacls $logDir /grant ($logAccount + ':(OI)(CI)M') | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "icacls of the log directory for $logAccount returned $LASTEXITCODE" }
        $logUser = Get-LocalUser -Name $logAccount -ErrorAction SilentlyContinue
        if ($logUser -and $logUser.SID) {
            Register-PerplRollback -Undo { param($sid, $p) $null = Remove-PerplAclSid -Path $p -Sid $sid } -UndoArgs @([string]$logUser.SID.Value, $logDir)
        }
    }
    $logFiles = @{
        'AgentSecretsApi' = @{ stdout = 'nssm-secrets-api.out.log'; stderr = 'nssm-secrets-api.err.log' }
        'AgentSecretsOpaque' = @{ stdout = 'nssm-secrets-opaque.out.log'; stderr = 'nssm-secrets-opaque.err.log' }
    }
    $serviceLogs = @{}
    foreach ($n in @('AgentSecretsApi', 'AgentSecretsOpaque')) {
        $logOut = Join-Path $logDir $logFiles[$n].stdout
        $logErr = Join-Path $logDir $logFiles[$n].stderr
        foreach ($pair in @(@('AppStdout', $logOut), @('AppStderr', $logErr), @('AppRotateFiles', '1'))) {
            & $nssm set $n @($pair) | Out-Null
            if ($LASTEXITCODE -ne 0) { throw "nssm set $($pair[0]) for $n returned $LASTEXITCODE" }
        }
        $rbOut = Get-PerplNssmValue -NssmPath $nssm -ServiceName $n -Parameter 'AppStdout'
        if ($rbOut -ne $logOut) { throw "read-back AppStdout for $n`: '$rbOut' instead of '$logOut'" }
        $serviceLogs[$n] = @{ stdout = $logOut; stderr = $logErr }
    }
    $result.service_logs = $serviceLogs

    # 6b) Wrapper bin\prefect-vault.cmd from the repository template. On the
    #     live stack every prefect command line goes through it; on FOK it stays
    #     as a diagnostic tool for the operator, and no service depends on it
    #     (audit finding H5, variant B: the vault session does not exist on a
    #     clean node, so a service that passes through agentsecrets env cannot
    #     start). The template travels in the package as
    #     tools\prefect-vault.cmd.template and differs from the live file of
    #     laptop_2 in two places. AS_BIN points at %~dp0, because the vault CLI is
    #     installed into <Root>\bin by module 06 and not into the profile. And the
    #     profile of the vault account is resolved at run time from ProfileList by
    #     the SID of the AgentSecretsApi service taken from the node profile,
    #     instead of the literal C:\Users\pplx_svc: Windows keeps the real profile
    #     directory in ProfileList and a reinstall gives a suffixed profile name,
    #     so the literal points at an old profile after a reinstall (D92, lesson
    #     D9). An unresolved profile stops the wrapper with the marker
    #     VAULT_PROFILE_UNRESOLVED and code 5, never with a default path.
    #     Size 1558, sha256 9E124DF7...172D30B.
    #     The bytes are copied, never re-rendered, and the fingerprint of the
    #     written file goes to the step report, which is the install journal. A
    #     template that drifted from this pin stops the step instead of
    #     installing a wrapper nobody can reason about.
    $templateCandidates = @()
    if ($env:PERPL_INSTALLER_DIR) {
        $templateCandidates += (Join-Path $env:PERPL_INSTALLER_DIR 'tools\prefect-vault.cmd.template')
        $templateCandidates += (Join-Path $env:PERPL_INSTALLER_DIR '..\..\tools\prefect-vault.cmd.template')
    }
    $template = $null
    foreach ($c in $templateCandidates) {
        if (Test-Path -LiteralPath $c) { $template = (Resolve-Path -LiteralPath $c).Path }
    }
    if (-not $template) {
        throw ('wrapper template is absent in the package: ' + ($templateCandidates -join ' or ') + '. Module 07 installs bin\prefect-vault.cmd, so a package without the template is broken, not a reason to skip.')
    }
    $templateBytes = [System.IO.File]::ReadAllBytes($template)
    $wrapperSha = [System.Security.Cryptography.SHA256]::Create()
    $templateHash = -join ($wrapperSha.ComputeHash($templateBytes) | ForEach-Object { $_.ToString('X2') })
    if ($templateBytes.Length -ne 1558 -or $templateHash -ne '9E124DF701B9EF44FAE996C186C39D73439B4C626ECCD54A9F844D4E9172D30B') {
        throw ('wrapper template differs from the pinned portable file: size ' + $templateBytes.Length + ', sha256 ' + $templateHash + ', expected 1558 and 9E124DF701B9EF44FAE996C186C39D73439B4C626ECCD54A9F844D4E9172D30B')
    }
    $binDir = Join-Path $root 'bin'
    if (-not (Test-Path -LiteralPath $binDir)) { New-Item -ItemType Directory -Path $binDir -Force | Out-Null }
    $wrapperPath = Join-Path $binDir 'prefect-vault.cmd'
    [System.IO.File]::WriteAllBytes($wrapperPath, $templateBytes)
    $result.wrapper = @{ path = $wrapperPath; size = $templateBytes.Length; sha256 = $templateHash }

    # 7) Environment of the services. A plain value is a literal; a vault:NAME
    #    marker is resolved here and only here, because the vault is up by this
    #    step: the value is read from the store and set as a literal of the
    #    service environment before the service starts. Only names go to the
    #    result, never values. A marker whose secret is absent stops the step,
    #    since starting a service without it would break it silently. A marker
    #    of a service that does not exist yet is reported by name and resolved
    #    by the module that creates that service.
    $envRecords = @{}
    $resolvedMarkers = @{}
    $deferredMarkers = @{}
    foreach ($s in @($cfg.services)) {
        $n = [string]$s.name
        if (-not $s.environment) { continue }
        $literal = @{}
        $pending = @()
        $markers = @()
        foreach ($p in $s.environment.PSObject.Properties) {
            $value = [string]$p.Value
            if ($value -like 'vault:*') {
                $markers += @{ name = [string]$p.Name; secret = $value.Substring(6) }
                continue
            }
            $literal[$p.Name] = $value
        }
        if ($markers.Count -eq 0 -and $literal.Count -eq 0) { continue }
        if (-not (Get-Service -Name $n -ErrorAction SilentlyContinue)) {
            if ($markers.Count -gt 0) {
                $deferredMarkers[$n] = @($markers | ForEach-Object { $_.name + '<-' + $_.secret })
            }
            continue
        }
        foreach ($m in $markers) {
            $secretValue = Read-PerplSecretValue -Name $m.secret
            if (-not $secretValue) {
                throw "vault marker $($m.name) of service $n has no value: secret $($m.secret) is absent from the store. The marker is resolved only after the vault is up; starting the service without it would break it silently."
            }
            $literal[$m.name] = $secretValue
            $pending += ($m.name + '<-' + $m.secret)
        }
        if ($literal.Count -gt 0) {
            $set = Set-PerplNssmEnvironment -NssmPath $nssm -ServiceName $n -Variables $literal
            $envRecords[$n] = $set.total
        }
        if ($pending.Count -gt 0) { $resolvedMarkers[$n] = $pending }
    }
    $result.environment_records = $envRecords
    $result.vault_markers_resolved = $resolvedMarkers
    $result.vault_markers_deferred = $deferredMarkers

    # 8) Start of the two services this module creates, with a readiness probe
    #    at the end. The Api reads the Api database, so nothing earlier in the
    #    run can start them: the role and the database exist only now. A service
    #    that is Running but silent is not ready, so the port from its own
    #    arguments has to answer.
    $started = @{}
    $ready = @{}
    # The login module starts first and the Api second, because the Api proves its
    # readiness through that module: started the other way round, the Api waits
    # two minutes for a sidecar that only starts on the next turn of the loop and
    # then refuses. That order is part of the contract, not an accident.
    # Every refusal below carries the tail of the service log with secrets masked:
    # the values this step holds never reach the message, not even inside a tail.
    # The Opaque service holds the key material as well and its log goes into the
    # same refusals, so the value is masked by the step like the other four; each
    # of its three colon-separated fields is masked on its own, because a log that
    # prints one field leaks a third of the key (auditor finding, D79).
    $logSecrets = @([string]$secretKeyValue, [string]$encryptionKeyValue, [string]$opaqueSidecarToken, [string]$dbPassword, [string]$materialValue)
    foreach ($part in @(([string]$materialValue).Split(':') | Where-Object { $_ })) { $logSecrets += [string]$part }
    foreach ($n in @('AgentSecretsOpaque', 'AgentSecretsApi')) {
        $started[$n] = (Start-PerplService -Name $n -TimeoutSec 180).started
        $argsText = [string]$svc[$n].arguments
        $port = 0
        if ($argsText -match '--port\s+(\d+)') { $port = [int]$Matches[1] }
        elseif ($argsText -match ':(\d+)') { $port = [int]$Matches[1] }
        if ($port -le 0) {
            throw "service $n carries no port in its arguments: readiness cannot be proven, and a running service is not a ready one."
        }
        if ($n -eq 'AgentSecretsApi') {
            # Readiness of the vault is proven by its schema, not by an open
            # port: a service can listen against an empty database and answer
            # 500 on every read, and an accepted TCP connection proves nothing
            # about that. The key tables appear only after migrate, so their
            # presence is the live proof, and their absence is a stop.
            $deadline = (Get-Date).AddSeconds(120)
            $tablesMissing = @($requiredTables)
            while ((Get-Date) -lt $deadline) {
                $check = Invoke-PerplPsqlScript -Psql $psql -Arguments $roleArgs -Root $root -TimeoutSec 60 -Environment @{ 'PGPASSWORD' = $dbPassword } -Secret $dbPassword -Script $tableSql
                $nowSeen = @($check.stdout -split "`n" | ForEach-Object { $_.Trim() } | Where-Object { $_ })
                $tablesMissing = @($requiredTables | Where-Object { $nowSeen -notcontains $_ })
                if ($tablesMissing.Count -eq 0) { break }
                Start-Sleep -Milliseconds 500
            }
            if ($tablesMissing.Count -gt 0) {
                throw ('AgentSecretsApi is not ready: database ' + $dbName + ' has no tables ' + ($tablesMissing -join ', ') + ' within 120 seconds. A listening port is not a ready vault.' + (Get-PerplReadinessLogTail -ServiceName $n -Logs $serviceLogs -SecretValues $logSecrets))
            }
            # A schema with every key table still proves nothing about the
            # service: the Api can hold the database and answer 500 on every
            # request. The vendor publishes GET health and the platform probes the
            # same path, so a 200 there is the live proof that the Api started
            # with its settings, the three values without defaults included. The
            # login module is proven on its own: GET /api/auth/capabilities/
            # reports opaque true only when the Api reaches the OPAQUE sidecar,
            # and a vault whose enrollment path is dead is not a ready vault.
            # That answer proves reach alone, never the token: the Api takes
            # opaque from the health path of the module, which answers without a
            # bearer token, so an Api holding a stale token still sees it true.
            $probe = Wait-PerplApiReady -Port $port -TimeoutSec 120
            if ($probe.health -ne 200) {
                throw ('AgentSecretsApi is not ready: GET ' + $probe.health_url + ' answered ' + $probe.health + ' instead of 200 within 120 seconds. A schema and a listening port are not a working vault.' + (Get-PerplReadinessLogTail -ServiceName $n -Logs $serviceLogs -SecretValues $logSecrets))
            }
            if (-not $probe.opaque) {
                throw ('AgentSecretsApi is not ready: GET ' + $probe.capabilities_url + ' does not report opaque true within 120 seconds. The Api answers but cannot reach the OPAQUE sidecar, so enrollment would fail on a vault that looks healthy; check OPAQUE_SIDECAR_URL and OPAQUE_SIDECAR_TOKEN of the application .env and the AgentSecretsOpaque service.' + (Get-PerplReadinessLogTail -ServiceName $n -Logs $serviceLogs -SecretValues $logSecrets))
            }
            # A foreign process on the Api port answers health for itself, so its
            # 200 would be counted as our readiness.
            if (-not (Test-PerplServiceOwnsPort -ServiceName $n -Port $port)) {
                throw ('AgentSecretsApi is not ready: port ' + $port + ' is not held by service ' + $n + ' or a process it started, so the answers above belong to someone else. A foreign listener that replies 200 makes every check here meaningless and hides a vault that never started.' + (Get-PerplReadinessLogTail -ServiceName $n -Logs $serviceLogs -SecretValues $logSecrets))
            }
            # capabilities proves reach, not the token. The token is proven on the
            # module itself: a protocol route with a body it cannot parse answers
            # 400 when the bearer is accepted and 401 when it is not.
            $tokenProbe = Test-PerplOpaqueToken -BaseUrl $opaqueSidecarUrl -Token $opaqueSidecarToken
            if ($tokenProbe.status -eq 401) {
                throw ('AgentSecretsApi is not ready: the OPAQUE sidecar at ' + $opaqueSidecarUrl + ' rejected the bearer token of the application .env (401 on POST ' + $tokenProbe.url + '), so enrollment fails even though the Api reports the login module healthy. The address and the token must be the pair the AgentSecretsOpaque service runs with; align the .env with the store.' + (Get-PerplReadinessLogTail -ServiceName $n -Logs $serviceLogs -SecretValues $logSecrets))
            }
            if ($tokenProbe.status -ne 400) {
                throw ('AgentSecretsApi is not ready: POST ' + $tokenProbe.url + ' with a malformed body answered ' + $tokenProbe.status + ' instead of 400, so the token gate is not proven. An unproven gate is not a ready vault.' + (Get-PerplReadinessLogTail -ServiceName $n -Logs $serviceLogs -SecretValues $logSecrets))
            }
            $ready[$n] = ('schema ' + $requiredTables.Count + ' tables, health 200, opaque ready, token proven')
        } else {
            $answered = $false
            $deadline = (Get-Date).AddSeconds(120)
            while ((Get-Date) -lt $deadline) {
                try {
                    $client = New-Object System.Net.Sockets.TcpClient
                    $iar = $client.BeginConnect('127.0.0.1', $port, $null, $null)
                    if ($iar.AsyncWaitHandle.WaitOne(2000)) { $client.EndConnect($iar); $answered = $true }
                    $client.Close()
                } catch { $answered = $false }
                if ($answered) { break }
                Start-Sleep -Milliseconds 500
            }
            if (-not $answered) { throw "service $n did not answer on 127.0.0.1:$port within 120 seconds after start" + (Get-PerplReadinessLogTail -ServiceName $n -Logs $serviceLogs -SecretValues $logSecrets) }
            # The same belongs-to check for the login module: a stranger holding
            # its port would make the Api report a module that is not running.
            if (-not (Test-PerplServiceOwnsPort -ServiceName $n -Port $port)) {
                throw ('service ' + $n + ' is not ready: port ' + $port + ' is not held by service ' + $n + ' or a process it started, so the answer came from someone else. A foreign listener on that port would make the Api report a login module that is not running.' + (Get-PerplReadinessLogTail -ServiceName $n -Logs $serviceLogs -SecretValues $logSecrets))
            }
            $ready[$n] = 'tcp'
        }
    }
    $result.started = $started
    $result.readiness = $ready
    return $result
}
