# 04-nssm.ps1 — releases\nssm\nssm.exe. Все службы стека создаются только через
# NSSM и только под служебными учётками (правило: ни одной задачи от SYSTEM).

Invoke-PerplStep -Name 'nssm' -Body {
    $e = $m.manifest.entries.nssm
    Assert-PerplManifestEntry -Entry $e -Name 'nssm' -NeedUrl
    $nssmDir = Join-Path $script:Root 'releases\nssm'
    $nssmPath = Join-Path $nssmDir 'nssm.exe'
    if (Test-Path $nssmPath) {
        if ($e.sha256) {
            $actual = (Get-FileHash -LiteralPath $nssmPath -Algorithm SHA256).Hash
            if ($actual -ne $e.sha256) { throw "nssm.exe sha256 mismatch: expected $($e.sha256), got $actual" }
        }
        # Зонд версии — общий помощник пакета Get-PerplNssmVersionBanner: NSSM 2.24
        # отвечает кодом 1 и пишет баннер в stderr в UTF-16LE, подробности — в его
        # объявлении (common.psm1).
        $r0 = Get-PerplNssmVersionBanner -NssmPath $nssmPath -WorkingDirectory $nssmDir
        if ($r0.stderr -match ('Version ' + [regex]::Escape($e.version))) {
            return @{ skipped = $true; version = $e.version }
        }
    }
    New-Item -ItemType Directory -Path $nssmDir -Force | Out-Null
    Invoke-PerplDownload -Url $e.source_url -OutFile $nssmPath -ExpectedSize $e.size_bytes -ExpectedSha256 $e.sha256
    Register-PerplRollback -Undo { param($d) if (Test-Path $d) { Remove-Item $d -Recurse -Force } } -UndoArgs @($nssmDir)

    if (-not (Test-Path $nssmPath)) { throw "nssm.exe не появился: $nssmPath" }
    # Тот же зонд, что и на пути уже стоящего nssm: код 1, версия — по stderr-баннеру.
    $r = Get-PerplNssmVersionBanner -NssmPath $nssmPath -WorkingDirectory $nssmDir
    if ($r.stderr -notmatch ('Version ' + [regex]::Escape($e.version))) { throw "версия nssm не совпала: манифест $($e.version), живой ответ $($r.stderr.Trim())" }
    return @{ version = $e.version; path = $nssmPath }
}
