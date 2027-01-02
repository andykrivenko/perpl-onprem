# 88-vault-project.ps1 -- vault project link of the node (D92, part 2).
# The vault keeps secrets per project, and every secrets command reads the link
# from .agentsecrets\project.json in its working directory. The key probe of the
# window acceptance runs from state\ascli, so that directory is where the link
# has to be. The package deliberately ships no such file: build-fok-package.ps1
# drops .agentsecrets as a foreign project identifier, and the link belongs to
# the vault of THIS node anyway. Without the link the probe answers "no active
# project" before it ever looks at the session, so the window would stay red even
# on a working vault (design finding of D92, checked against the CLI sources).
# Neither init nor login creates a project: init sets up the account, the
# session and the directory wrapper and then says to run project create or
# project use, and project create needs a live session. The owner's signup is the
# only interactive part, so this step defers while no session exists and does the
# work on the repeated install after that signup (Set-PerplStepDeferred).
# The link is written by the flow account, not by the installer account: the
# access list of state\ascli grants the flow account modify and gives the
# installer nothing beyond what administrators already have, and the probe reads
# the same file under the flow account.
# D96: before the session check the step grants the flow account read access to
# the vault home .agentsecrets by SID, inherited down, because status reads
# config.json from that account; and only a confirmed empty session defers,
# while an answer that is neither state is a red stop.
# -NoRollback: the stack stands at this point, so a red step here is a stop of
# the install, not a reason to take the node apart.
# ASCII only: the package code stays pure ASCII.

Invoke-PerplStep -Name 'vault-project' -NoRollback -Body {
    $root = [string]$script:Root
    $result = [ordered]@{}

    # 1) Who and where. The vault account names the profile the CLI has to use as
    #    its home, the flow account names the account that runs the CLI; both are
    #    resolved from the configuration and ProfileList, never from a built path
    #    (D9: a reinstall gives a suffixed profile folder).
    $ctx = Get-PerplVaultRunContext -Config $cfg -Root $root
    $result.vault_account = [string]$ctx.vault_account
    $result.flow_account = [string]$ctx.flow_account
    $result.profile = [string]$ctx.vault_profile
    $cli = [string]$ctx.cli
    $working = [string]$ctx.work_dir
    if (-not (Test-Path -LiteralPath $cli)) {
        throw "vault project: the vault CLI is absent at $cli. Module 06 installs it into <Root>\bin, a missing file is that step's defect"
    }
    if (-not (Test-Path -LiteralPath $working)) {
        throw "vault project: the flow directory is absent at $working. Module 07 creates it with a cut access list, a missing directory is that step's defect"
    }

    # 2) The project name comes from the node configuration, default perpl. A node
    #    never gets a name written into the code: the same installer serves every
    #    node, and a name in the code would tie the package to one of them.
    #    A node configuration written before this step may carry no vault section
    #    at all, so the key is read through the property list: strict mode treats
    #    a missing property as an error, and a default is not worth an exception.
    $projectName = ''
    if ($cfg.PSObject.Properties['vault']) {
        if ($cfg.vault.PSObject.Properties['project']) { $projectName = [string]$cfg.vault.project }
    }
    if ([string]::IsNullOrWhiteSpace($projectName)) { $projectName = 'perpl' }
    if ($projectName -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]*$') {
        throw "vault project: configured project name '$projectName' is not a plain name; the CLI takes it as an argument and the step will not quote it into a shell"
    }
    $result.project = $projectName

    # 3) The password of the flow account, by the account name, from the node
    #    store. The name goes to the report, the value never does.
    $passwordName = [string]$ctx.password_name
    $flowPassword = Read-PerplSecretValue -Name $passwordName
    if ([string]::IsNullOrWhiteSpace($flowPassword)) {
        throw "vault project: password of $($ctx.flow_account) is absent in the node store under $passwordName, so the CLI cannot run under that account"
    }
    $result.password_source = ('node store ' + $passwordName)
    $secure = ConvertTo-SecureString $flowPassword -AsPlainText -Force
    $flowPassword = $null

    # 4) Access list of the vault home. The CLI runs as the flow account with the
    #    vault profile as its home, so status reads config.json in
    #    <profile>\.agentsecrets from THAT account. Without the right that read is
    #    refused and the CLI answers as if nobody was logged in (D96, the stop
    #    fact of the executor on 1d17f31). The directory is created here when the
    #    vault never ran, and the right is inherited down because a login rewrites
    #    config.json.
    #    Read and traverse is the whole need: storage-mode 1 keeps secret values in
    #    the OS keychain behind the keychain-auth daemon, so the flow account writes
    #    no secret file in this home; the writes the CLI attempts here are best
    #    effort in its own sources, and a refused update cache or telemetry does not
    #    fail a command (design finding of D96, checked against the CLI sources).
    $vaultHome = Set-PerplVaultHomeAccess -Profile ([string]$ctx.vault_profile) -Account ([string]$ctx.flow_account)
    $result.vault_home = @{
        state = [string]$vaultHome.state
        path = [string]$vaultHome.path
        sid = [string]$vaultHome.sid
        acl = [string]$vaultHome.acl
        rights = [string]$vaultHome.rights
        inheritance = [string]$vaultHome.inheritance
    }

    # 5) Session before anything else. status needs no session and prints both
    #    states, so its text decides; the exit code does not, because the CLI
    #    finishes successfully in both states.
    $status = Invoke-PerplVaultCli -Root $root -CliPath $cli -Arguments @('status') -WorkingDirectory $working -Profile ([string]$ctx.vault_profile) -Account ([string]$ctx.flow_account) -Password $secure -TimeoutSec 120
    # A status that did not finish is a defect, not a missing login (D101): its
    # empty output would otherwise read as an unknown session state and defer.
    if ($status.timeout) { throw 'vault project: agentsecrets status did not finish within the limit' }
    $sessionText = ([string]$status.stdout + "`n" + [string]$status.stderr)
    $session = Get-PerplVaultSessionState -StatusText $sessionText
    $result.session = $session
    if ($session -eq 'absent') {
        # No owner's vault login yet: the project cannot be created, and the
        # window expects exactly that on its first run.
        Set-PerplStepDeferred -Reason 'no-session'
        return
    }
    if ($session -ne 'session') {
        # An answer that is neither a session nor an empty one is a defect, not a
        # missing login (D96). An unreadable config.json or a changed status text
        # used to be deferred for ever, and the window read that as "no-session".
        # The status text itself is not printed: it may carry the owner's email.
        throw ('vault project: agentsecrets status answered neither a session nor an empty one ' +
            '(no "Logged in as:" with a value and no "Logged in: No"), so the session state is unknown. ' +
            'Deferring here would hide an unreadable config.json or a changed CLI output')
    }

    # 6) An existing link with a project id IS the link: a repeated install must
    #    not create a second project, and the id is what every later command reads.
    $projectFile = Join-Path $working '.agentsecrets\project.json'
    if (Test-Path -LiteralPath $projectFile) {
        $linkedId = ''
        try { $linkedId = [string]((Get-Content -LiteralPath $projectFile -Raw | ConvertFrom-Json).project_id) } catch { $linkedId = '' }
        if (-not [string]::IsNullOrWhiteSpace($linkedId)) {
            $result.link = 'existing'
            $result.link_file = $projectFile
            return
        }
    }

    # 7) List, then create or use. create with a name that already exists would
    #    refuse, and the owner may have made the project by hand before the
    #    signup was repeated, so the list decides which command runs.
    $list = Invoke-PerplVaultCli -Root $root -CliPath $cli -Arguments @('project', 'list') -WorkingDirectory $working -Profile ([string]$ctx.vault_profile) -Account ([string]$ctx.flow_account) -Password $secure -TimeoutSec 120
    if ($list.timeout) { throw 'vault project: agentsecrets project list did not finish within the limit' }
    $listText = ([string]$list.stdout + "`n" + [string]$list.stderr)
    $present = [bool]($listText -match ('(?m)(^|\s|>)' + [regex]::Escape($projectName) + '(\s|$|<)'))
    $verb = 'create'
    if ($present) { $verb = 'use' }
    $run = Invoke-PerplVaultCli -Root $root -CliPath $cli -Arguments @('project', $verb, $projectName) -WorkingDirectory $working -Profile ([string]$ctx.vault_profile) -Account ([string]$ctx.flow_account) -Password $secure -TimeoutSec 180
    $result.command = ('project ' + $verb)
    $result.code = [int]$run.code
    if ($run.timeout) { throw "vault project: agentsecrets project $verb $projectName did not finish within the limit" }
    if ([int]$run.code -ne 0) {
        $tail = ([string]$run.stderr).Trim()
        if (-not $tail) { $tail = ([string]$run.stdout).Trim() }
        if ($tail.Length -gt 400) { $tail = $tail.Substring($tail.Length - 400) }
        throw "vault project: agentsecrets project $verb $projectName returned $($run.code): $tail"
    }

    # 8) Read-back: the link is a file with a project id, and only that file makes
    #    the probe see an active project. A command that returned zero but wrote
    #    no link is not success.
    if (-not (Test-Path -LiteralPath $projectFile)) {
        throw "vault project: agentsecrets project $verb $projectName finished with code 0 but wrote no link at $projectFile"
    }
    $writtenId = ''
    try { $writtenId = [string]((Get-Content -LiteralPath $projectFile -Raw | ConvertFrom-Json).project_id) } catch { $writtenId = '' }
    if ([string]::IsNullOrWhiteSpace($writtenId)) {
        throw "vault project: the link at $projectFile carries no project_id after agentsecrets project $verb $projectName"
    }
    $result.link = 'written'
    $result.link_file = $projectFile

    return $result
}
