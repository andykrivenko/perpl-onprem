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
    # Пути загрузки вычисляются здесь, а не внутри $fetch: их должны знать и
    # откатные записи, которые регистрируются ДО загрузки. Иначе отказ после
    # Copy-Item (несовпадение с манифестом, сбой распаковки) оставлял бы и
    # распакованный бинарник, и временный каталог.
    $zip = Join-Path $env:TEMP 'perpl-ngrok.zip'
    $unpack = Join-Path $env:TEMP ('perpl-ngrok-' + (Get-Date -Format 'yyyyMMddTHHmmss'))
    $cleanTemp = { param($u, $z) if (Test-Path $u) { Remove-Item $u -Recurse -Force }; if (Test-Path $z) { Remove-Item $z -Force } }
    $fetch = {
        if (-not $e.archive_url) { throw 'ngrok отсутствует на площадке, а архивный источник в манифесте не заполнен' }
        Invoke-PerplDownload -Url $e.archive_url -OutFile $zip -ExpectedSize $e.archive_size_bytes -ExpectedSha256 $e.archive_sha256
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
        # Откат регистрируется до загрузки: & $fetch бросает исключение уже после
        # Copy-Item, и без записи в стек распакованный ngrok.exe остался бы на месте.
        Register-PerplRollback -Undo { param($p) if (Test-Path $p) { Remove-Item $p -Force } } -UndoArgs @($ngrokPath)
        Register-PerplRollback -Undo $cleanTemp -UndoArgs @($unpack, $zip)
        & $fetch
    } else {
        $f = Get-Item $ngrokPath
        $liveHash = Get-PerplFileHash -Path $ngrokPath
        if ($f.Length -ne $e.size_bytes -or $liveHash -ne $e.sha256.ToUpper()) {
            # Не совпадает с манифестом: замена с бэкапом прежнего.
            $bak = Join-Path (Join-Path $script:Root 'state\backup') ('ngrok-' + (Get-Date -Format 'yyyyMMddTHHmmss'))
            New-Item -ItemType Directory -Path $bak -Force | Out-Null
            Copy-Item $ngrokPath $bak -Force
            # Загрузка перезаписывает прежний бинарник, поэтому возврат из бэкапа
            # регистрируется до неё: иначе отказ после Copy-Item оставил бы
            # несовпавший файл и потерял прежний.
            Register-PerplRollback -Undo { param($b, $np) Copy-Item (Join-Path $b 'ngrok.exe') $np -Force } -UndoArgs @($bak, $ngrokPath)
            Register-PerplRollback -Undo $cleanTemp -UndoArgs @($unpack, $zip)
            & $fetch
        }
    }

    # Подпись установленного бинарника — постоянная часть продукта, а не разовая
    # проверка в окне: в 8r4 вторая проверка подписи на установленном 3.39.11 не
    # состоялась, потому что канал к узлу на время установки снят и откат вернул
    # прежний файл раньше возврата канала. Решение по варианту А: проверка живёт в
    # модуле и переживает откат через журнал. Издатель сверяется по субъекту
    # сертификата, а не по эвристике пути. Отпечаток подписи ngrok, снятый живьём
    # в 8r3 и 8r4: C1C9BFD40F4A6DBE7CA9023602390685E4CDCE4D.
    $sig = Get-AuthenticodeSignature -LiteralPath $ngrokPath
    $sigSubject = ''
    $sigThumb = ''
    if ($sig.SignerCertificate) {
        $sigSubject = [string]$sig.SignerCertificate.Subject
        $sigThumb = [string]$sig.SignerCertificate.Thumbprint
    }
    Write-PerplJournal -Event info -Step 'ngrok' -Data @{ signature_status = [string]$sig.Status; signer_subject = $sigSubject; signer_thumbprint = $sigThumb }
    if ($sig.Status -ne 'Valid' -or $sigSubject -notlike '*ngrok, Inc.*') {
        throw ('подпись ngrok.exe не подтверждена: статус ' + [string]$sig.Status + ', издатель ' + $sigSubject + ', отпечаток ' + $sigThumb)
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
