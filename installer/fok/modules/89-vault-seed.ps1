# 89-vault-seed.ps1 -- moves the node secrets into the agentsecrets vault (D92, part 2).
# The stack reads its keys from the vault, not from the installation store: the
# node store (state\secrets, DPAPI) is where the installer keeps a value while it
# works, and the key probe of the window acceptance asks the vault for ten names.
# Until those names are in the vault, the probe sees empty values and the window
# cannot go green, so the install has to move them there itself.
# The move needs a live vault session, and the session belongs to the owner: its
# key is derived from the owner's password, so the installer cannot create it and
# cannot work around it (decision of 30.12.2026, closed as unreachable). The step
# therefore defers while no session exists and does the move on the repeated
# install after the owner's signup (Set-PerplStepDeferred). Only a confirmed
# empty session defers: an unknown answer is a red stop (D96). Read access to
# the vault home for the flow account is granted by step vault-project, which
# runs before this step.
# What it will not do:
#   - overwrite a value the vault already holds, except the passwords of the
#     service accounts, which step 01 recreates on every run: a fresh rotation
#     must reach the vault or the services keep a dead password (D57);
#   - print a value: the report carries names, lengths and counters only, and the
#     values travel as command arguments, never as files;
#   - seed a name the node store does not hold: the absent list is part of the
#     result, so the window sees which key is genuinely missing rather than a
#     silent zero.
# -NoRollback: the stack stands at this point, so a red step here is a stop of
# the install, not a reason to take the node apart.
# ASCII only: the package code stays pure ASCII.

Invoke-PerplStep -Name 'vault-seed' -NoRollback -Body {
    $root = [string]$script:Root
    $result = [ordered]@{}

    # 1) The names the node stack needs in its vault. The list mirrors NAMES in
    #    catalog/perpl-key-probe/flow.py: the probe is what the window acceptance
    #    runs, and a name this step seeds but the probe never reads, or the other
    #    way round, would be a silent gap. The check in tests compares the two
    #    lists, so they cannot drift apart.
    $names = @(
        'DEEPSEEK_API_KEY',
        'OPENCODE_SERVER_PASSWORD',
        'OPENCODE_PASSWORD',
        'MCP_PROXY_AUTH_TOKEN',
        'MCP_BEARER',
        'NGROK_AUTHTOKEN',
        'PERPLEXITY_API_KEY',
        'PERPL_SVC_PASSWORD',
        'PERPL_ENG_PASSWORD',
        'PPLX_SVC_PASSWORD'
    )

    # 2) Who and where, by configuration and ProfileList, never by a built path.
    $ctx = Get-PerplVaultRunContext -Config $cfg -Root $root
    $result.vault_account = [string]$ctx.vault_account
    $result.flow_account = [string]$ctx.flow_account
    $result.profile = [string]$ctx.vault_profile
    $cli = [string]$ctx.cli
    $working = [string]$ctx.work_dir
    if (-not (Test-Path -LiteralPath $cli)) {
        throw "vault seed: the vault CLI is absent at $cli. Module 06 installs it into <Root>\bin, a missing file is that step's defect"
    }
    if (-not (Test-Path -LiteralPath $working)) {
        throw "vault seed: the flow directory is absent at $working. Module 07 creates it with a cut access list, a missing directory is that step's defect"
    }

    # 3) The password of the flow account from the node store, by its name.
    $passwordName = [string]$ctx.password_name
    $flowPassword = Read-PerplSecretValue -Name $passwordName
    if ([string]::IsNullOrWhiteSpace($flowPassword)) {
        throw "vault seed: password of $($ctx.flow_account) is absent in the node store under $passwordName, so the CLI cannot run under that account"
    }
    $result.password_source = ('node store ' + $passwordName)
    $secure = ConvertTo-SecureString $flowPassword -AsPlainText -Force
    $flowPassword = $null

    # 4) Session first: without it every secrets command refuses, and the window
    #    expects exactly that on its first run.
    $status = Invoke-PerplVaultCli -Root $root -CliPath $cli -Arguments @('status') -WorkingDirectory $working -Profile ([string]$ctx.vault_profile) -Account ([string]$ctx.flow_account) -Password $secure -TimeoutSec 120
    # A status that did not finish is a defect, not a missing login (D101).
    if ($status.timeout) { throw 'vault seed: agentsecrets status did not finish within the limit' }
    $sessionText = ([string]$status.stdout + "`n" + [string]$status.stderr)
    $session = Get-PerplVaultSessionState -StatusText $sessionText
    $result.session = $session
    if ($session -eq 'absent') {
        Set-PerplStepDeferred -Reason 'no-session'
        return
    }
    if ($session -ne 'session') {
        # An answer that is neither a session nor an empty one is a defect, not a
        # missing login (D96): an unreadable config.json or a changed status text
        # used to be deferred for ever, and the window read that as "no-session".
        # The status text itself is not printed: it may carry the owner's email.
        # Read access to the vault home is granted by step vault-project.
        throw ('vault seed: agentsecrets status answered neither a session nor an empty one ' +
            '(no "Logged in as:" with a value and no "Logged in: No"), so the session state is unknown. ' +
            'Deferring here would hide an unreadable config.json or a changed CLI output')
    }

    # 5) The project link. secrets set resolves the project from
    #    .agentsecrets\project.json of the working directory and answers "no
    #    project configured in current directory" without it. Step vault-project
    #    runs before this one; an absent link here means that step did not do its
    #    work, and guessing a project id would write secrets nobody reads.
    $projectFile = Join-Path $working '.agentsecrets\project.json'
    if (-not (Test-Path -LiteralPath $projectFile)) {
        throw "vault seed: no project link at $projectFile, so the vault cannot tell which project these secrets belong to. Step vault-project writes that link and runs before this step"
    }
    $linkedId = ''
    try { $linkedId = [string]((Get-Content -LiteralPath $projectFile -Raw | ConvertFrom-Json).project_id) } catch { $linkedId = '' }
    if ([string]::IsNullOrWhiteSpace($linkedId)) {
        throw "vault seed: the project link at $projectFile carries no project_id, so the vault cannot tell which project these secrets belong to"
    }

    # 6) Account passwords are the one group this step may replace: step 01
    #    rotates them on every run, and a value left in the vault from the
    #    previous run would keep a dead password in front of the services (D57).
    #    The map is the installer's single list of service accounts.
    $rotated = @()
    foreach ($secretName in (Get-PerplAccountSecretMap).Values) { $rotated += [string]$secretName }

    # Presence in the vault is read from the listing of the CLI itself: the local
    # cache is what the following secrets set and env read, and a name is a word
    # in that listing, so the step does not depend on the table layout.
    $listArgs = @('secrets', 'list')
    $listRun = Invoke-PerplVaultCli -Root $root -CliPath $cli -Arguments $listArgs -WorkingDirectory $working -Profile ([string]$ctx.vault_profile) -Account ([string]$ctx.flow_account) -Password $secure -TimeoutSec 120
    if ($listRun.timeout) { throw 'vault seed: agentsecrets secrets list did not finish within the limit' }
    $listText = ([string]$listRun.stdout + "`n" + [string]$listRun.stderr)
    $inVault = {
        param([string]$Name, [string]$Text)
        return [bool]($Text -match ('(^|[^A-Za-z0-9_])' + [regex]::Escape($Name) + '([^A-Za-z0-9_]|$)'))
    }

    $pairs = @()
    $kept = @()
    $absent = @()
    foreach ($name in $names) {
        $value = Read-PerplSecretValue -Name $name
        if ([string]::IsNullOrWhiteSpace($value)) {
            # The node does not hold this key at all. Reporting it by name is the
            # point: a zero without that list would look like a complete move.
            $absent += $name
            continue
        }
        $already = [bool](& $inVault $name $listText)
        if ($already -and ($rotated -notcontains $name)) {
            # The vault value is the one the services use today. Overwriting it
            # with the installer's copy would replace a working key with an old
            # one, so the step leaves it and says so by name and length only.
            $kept += [ordered]@{ name = $name; length = $value.Length }
            continue
        }
        $pairs += [pscustomobject]@{ name = $name; value = $value; length = $value.Length }
    }

    $result.seeded = @()
    $result.kept = $kept
    $result.absent = $absent
    $result.seeded_count = 0
    $result.kept_count = @($kept).Count
    $result.absent_count = @($absent).Count

    if (@($pairs).Count -eq 0) {
        # Nothing to move: every name is either already in the vault or absent
        # from the node. The step is still a success, and the lists above are the
        # proof of what it saw.
        return $result
    }

    # 7) One call for the whole set: the CLI takes KEY=VALUE arguments on the
    #    command line (it has no prompt and reads no standard input), and one
    #    task run per name would multiply the logon cost by ten. Names are
    #    sorted so two runs of the step produce the same command.
    $setArgs = @('secrets', 'set')
    foreach ($p in @($pairs | Sort-Object -Property name)) { $setArgs += ([string]$p.name + '=' + [string]$p.value) }
    $setRun = Invoke-PerplVaultCli -Root $root -CliPath $cli -Arguments $setArgs -WorkingDirectory $working -Profile ([string]$ctx.vault_profile) -Account ([string]$ctx.flow_account) -Password $secure -TimeoutSec 300
    $setArgs = $null
    if ($setRun.timeout) {
        throw 'vault seed: agentsecrets secrets set did not finish within the limit. The values were passed as arguments, so the vault may hold some of them; the repeated install re-reads the vault and moves only what is missing'
    }
    if ([int]$setRun.code -ne 0) {
        $tail = ([string]$setRun.stderr).Trim()
        if (-not $tail) { $tail = ([string]$setRun.stdout).Trim() }
        if ($tail.Length -gt 400) { $tail = $tail.Substring($tail.Length - 400) }
        # The tail comes from a command whose arguments carried secret values, so
        # every value this run holds is cut out before the text reaches the
        # journal: an error message that echoes an argument must not become the
        # record of it.
        foreach ($p in @($pairs)) { if (([string]$p.value).Length -gt 0) { $tail = $tail.Replace([string]$p.value, '<redacted>') } }
        throw "vault seed: agentsecrets secrets set returned $($setRun.code): $tail"
    }

    # 8) Read-back from the vault, not from the command that wrote it: the CLI
    #    writes its local cache and then the server, and a value that never
    #    reached the vault is missing for every reader including the probe.
    $afterRun = Invoke-PerplVaultCli -Root $root -CliPath $cli -Arguments $listArgs -WorkingDirectory $working -Profile ([string]$ctx.vault_profile) -Account ([string]$ctx.flow_account) -Password $secure -TimeoutSec 120
    if ($afterRun.timeout) { throw 'vault seed: agentsecrets secrets list did not finish within the limit after the move' }
    $afterText = ([string]$afterRun.stdout + "`n" + [string]$afterRun.stderr)
    $missing = @()
    foreach ($p in @($pairs)) {
        if (-not [bool](& $inVault ([string]$p.name) $afterText)) { $missing += [string]$p.name }
    }
    if (@($missing).Count -gt 0) {
        throw ('vault seed: the vault does not list ' + (@($missing) -join ', ') + ' after agentsecrets secrets set returned 0, so the move did not land')
    }
    $seeded = @()
    foreach ($p in @($pairs | Sort-Object -Property name)) { $seeded += [ordered]@{ name = [string]$p.name; length = [int]$p.length } }
    $result.seeded = $seeded
    $result.seeded_count = @($seeded).Count

    return $result
}
