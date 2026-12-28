# 05-ngrok.ps1 — ngrok уже стоит на FOK: C:\Perpl_onprem\ngrok\ngrok.exe.
# Модуль сверяет размер+sha256 с манифестом; при совпадении НЕ трогает файл.
# Defender помечает ngrok как PUA: осознанное исключение, факт пишется в журнал
# и в журнал установки (полевая ошибка №1). NGROK_AUTHTOKEN в машинное окружение
# кладёт модуль 11 (туннель), здесь только файл и исключение.

Invoke-PerplStep -Name 'ngrok' -Body {
    $e = $m.manifest.entries.ngrok
    Assert-PerplManifestEntry -Entry $e -Name 'ngrok'
    $ngrokPath = Join-Path $script:Root 'ngrok\ngrok.exe'
    # Загрузка идёт архивом вендора (archive_url), а не бинарником: source_url
    # у ngrok пуст намеренно. Распаковка даёт ngrok.exe, который затем сверяется
    # с парой size_bytes + sha256 установленного бинарника.
    $fetch = {
        if (-not $e.archive_url) { throw 'ngrok отсутствует на площадке, а архивный источник в манифесте не заполнен' }
        $zip = Join-Path $env:TEMP 'perpl-ngrok.zip'
        Invoke-PerplDownload -Url $e.archive_url -OutFile $zip -ExpectedSize $e.archive_size_bytes -ExpectedSha256 $e.archive_sha256
        $unpack = Join-Path $env:TEMP ('perpl-ngrok-' + (Get-Date -Format 'yyyyMMddTHHmmss'))
        Expand-Archive -Path $zip -DestinationPath $unpack -Force
        Copy-Item (Join-Path $unpack 'ngrok.exe') $ngrokPath -Force
        Remove-Item $zip -Force -ErrorAction SilentlyContinue
        Remove-Item $unpack -Recurse -Force -ErrorAction SilentlyContinue
        $got = Get-Item $ngrokPath
        if ($got.Length -ne $e.size_bytes -or (Get-PerplFileHash -Path $ngrokPath) -ne $e.sha256.ToUpper()) {
            throw 'ngrok.exe из архива не совпал с манифестом: размер или sha256'
        }
    }
    if (-not (Test-Path $ngrokPath)) {
        New-Item -ItemType Directory -Path (Split-Path $ngrokPath) -Force | Out-Null
        & $fetch
        Register-PerplRollback -Undo { param($p) if (Test-Path $p) { Remove-Item $p -Force } } -UndoArgs @($ngrokPath)
    } else {
        $f = Get-Item $ngrokPath
        $liveHash = Get-PerplFileHash -Path $ngrokPath
        if ($f.Length -ne $e.size_bytes -or $liveHash -ne $e.sha256.ToUpper()) {
            # Не совпадает с манифестом: замена с бэкапом прежнего.
            $bak = Join-Path (Join-Path $script:Root 'state\backup') ('ngrok-' + (Get-Date -Format 'yyyyMMddTHHmmss'))
            New-Item -ItemType Directory -Path $bak -Force | Out-Null
            Copy-Item $ngrokPath $bak -Force
            & $fetch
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
