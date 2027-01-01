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
        # NSSM 2.24 не знает подкоманды version: печатает баннер помощи в stderr и
        # выходит с кодом 1, баннер несёт строку «Version 2.24 64-bit», stdout пуст.
        # Живое наблюдение laptop_2: интерактивный nssm version ждёт нажатия клавиши,
        # а под Invoke-PerplProcess с закрытым stdin возвращает 1 — поэтому форма с
        # явным ожидаемым кодом и сверкой версии по stderr устойчива в обоих мирах.
        # Баннер приходит в UTF-16LE (красный №7 этапа 4, попытка №6 на П50): без
        # явной кодировки .NET читает поток однобайтовой, нули рвут сверку, поэтому
        # оба зонда просят Unicode — значение из белого списка Invoke-PerplProcess.
        $r0 = Invoke-PerplProcess -FilePath $nssmPath -Arguments 'version' -WorkingDirectory $nssmDir -TimeoutSec 30 -ExpectedExitCode 1 -OutputEncoding 'Unicode'
        if ($r0.stderr -match ('Version ' + [regex]::Escape($e.version))) {
            return @{ skipped = $true; version = $e.version }
        }
    }
    New-Item -ItemType Directory -Path $nssmDir -Force | Out-Null
    Invoke-PerplDownload -Url $e.source_url -OutFile $nssmPath -ExpectedSize $e.size_bytes -ExpectedSha256 $e.sha256
    Register-PerplRollback -Undo { param($d) if (Test-Path $d) { Remove-Item $d -Recurse -Force } } -UndoArgs @($nssmDir)

    if (-not (Test-Path $nssmPath)) { throw "nssm.exe не появился: $nssmPath" }
    # Та же форма, что и на пути уже стоящего nssm: ожидаемый код 1, версия — по stderr-баннеру.
    $r = Invoke-PerplProcess -FilePath $nssmPath -Arguments 'version' -WorkingDirectory $nssmDir -TimeoutSec 30 -ExpectedExitCode 1 -OutputEncoding 'Unicode'
    if ($r.stderr -notmatch ('Version ' + [regex]::Escape($e.version))) { throw "версия nssm не совпала: манифест $($e.version), живой ответ $($r.stderr.Trim())" }
    return @{ version = $e.version; path = $nssmPath }
}
