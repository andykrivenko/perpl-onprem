# 05-ngrok.ps1 — ngrok уже стоит на FOK: C:\Perpl_onprem\ngrok\ngrok.exe.
# Модуль сверяет размер+sha256 с манифестом; при совпадении НЕ трогает файл.
# Defender помечает ngrok как PUA: осознанное исключение, факт пишется в журнал
# и в журнал установки (полевая ошибка №1). NGROK_AUTHTOKEN в машинное окружение
# кладёт модуль 11 (туннель), здесь только файл и исключение.

Invoke-PerplStep -Name 'ngrok' -Body {
    $e = $m.manifest.entries.ngrok
    Assert-PerplManifestEntry -Entry $e -Name 'ngrok'
    $ngrokPath = Join-Path $script:Root 'ngrok\ngrok.exe'
    if (-not (Test-Path $ngrokPath)) {
        if (-not $e.source_url) { throw 'ngrok отсутствует на площадке, а источник в манифесте не заполнен' }
        New-Item -ItemType Directory -Path (Split-Path $ngrokPath) -Force | Out-Null
        Invoke-PerplDownload -Url $e.source_url -OutFile $ngrokPath -ExpectedSize $e.size_bytes -ExpectedSha256 $e.sha256
        Register-PerplRollback -Undo { param($p) if (Test-Path $p) { Remove-Item $p -Force } } -UndoArgs @($ngrokPath)
    } else {
        $f = Get-Item $ngrokPath
        $liveHash = Get-PerplFileHash -Path $ngrokPath
        if ($f.Length -ne $e.size_bytes -or $liveHash -ne $e.sha256.ToUpper()) {
            # Не совпадает с манифестом: замена с бэкапом прежнего.
            $bak = Join-Path (Join-Path $script:Root 'state\backup') ('ngrok-' + (Get-Date -Format 'yyyyMMddTHHmmss'))
            New-Item -ItemType Directory -Path $bak -Force | Out-Null
            Copy-Item $ngrokPath $bak -Force
            Invoke-PerplDownload -Url $e.source_url -OutFile $ngrokPath -ExpectedSize $e.size_bytes -ExpectedSha256 $e.sha256
            Register-PerplRollback -Undo { param($b, $np) Copy-Item (Join-Path $b 'ngrok.exe') $np -Force } -UndoArgs @($bak, $ngrokPath)
        }
    }

    # Живая проверка: ngrok отвечает версией (ненулевой код Invoke-PerplProcess бросает сам).
    $r = Invoke-PerplProcess -FilePath $ngrokPath -Arguments 'version' -WorkingDirectory (Split-Path $ngrokPath) -TimeoutSec 60

    # Исключение Defender (PUA): только каталог стека, точечно. Недоступность
    # Defender не роняет шаг — фиксируется маркером и решается отдельно.
    $excluded = $false
    try {
        $excl = (Get-MpPreference -ErrorAction Stop).ExclusionPath
        if (@($excl) -notcontains $script:Root) {
            Add-MpPreference -ExclusionPath $script:Root -ErrorAction Stop
            $rootLocal = $script:Root
            Register-PerplRollback -Undo { param($r) Remove-MpPreference -ExclusionPath $r -ErrorAction SilentlyContinue } -UndoArgs @($rootLocal)
            $excluded = $true
        }
    } catch {
        $excluded = 'defender-unavailable'
    }

    return @{
        path = $ngrokPath
        version_stdout = $r.stdout.Trim()
        defender_exclusion_added = $excluded
    }
}
