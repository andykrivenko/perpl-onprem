# 02-python.ps1 — базовый интерпретатор Python той же версии, что в прод-стеке
# laptop_2 (версия и sha256 — в releases/manifest.json, запись python).
# Тихая установка официального дистрибутива. Никаких задач от SYSTEM: python
# ставится в releases, службы его вызывают под своими учётками.

Invoke-PerplStep -Name 'python' -Body {
    $e = $m.manifest.entries.python   # $m из install-fok.ps1
    Assert-PerplArchiveEntry -Entry $e -Name 'python'
    $pyDir = Join-Path $script:Root 'releases\python'
    $pyExe = Join-Path $pyDir 'python.exe'
    $marker = Join-Path $pyDir '.installed'
    if (Test-Path $marker) {
        # Маркер есть — всё равно проверяем живым ответом: маркер без python.exe
        # или с чужой версией не считается готовым.
        if (Test-Path $pyExe) {
            $r0 = Invoke-PerplProcess -FilePath $pyExe -Arguments '-c "import sys; print(sys.version.split()[0])"' -WorkingDirectory $pyDir -TimeoutSec 60
            if ($r0.stdout.Trim() -eq $e.version) {
                return @{ skipped = $true; reason = 'marker-present-version-ok'; version = $r0.stdout.Trim() }
            }
        }
        # Маркер врёт: убираем и ставим заново.
        Remove-Item $marker -Force
    }
    $exe = Join-Path $env:TEMP ('perpl-python-' + $e.version + '.exe')
    Invoke-PerplDownload -Url $e.archive_url -OutFile $exe -ExpectedSize $e.archive_size_bytes -ExpectedSha256 $e.archive_sha256
    # Временный дистрибутив убирается откатом и на красном пути, не только на зелёном.
    Register-PerplRollback -Undo { param($t) if (Test-Path $t) { Remove-Item $t -Force } } -UndoArgs @($exe)

    # Тихая установка в releases\python (per-user не нужна, AllUsers в наш каталог).
    New-Item -ItemType Directory -Path $pyDir -Force | Out-Null
    $r = Invoke-PerplProcess -FilePath $exe -Arguments ("/quiet InstallAllUsers=1 TargetDir=`"$pyDir`" Include_test=0 Include_launcher=0 PrependPath=0") -WorkingDirectory $env:TEMP -TimeoutSec 900
    Register-PerplRollback -Undo { param($d) if (Test-Path $d) { Remove-Item $d -Recurse -Force } } -UndoArgs @($pyDir)

    # Живая контрольная проверка: версия запущенного интерпретатора = манифесту.
    $pyExe = Join-Path $pyDir 'python.exe'
    if (-not (Test-Path $pyExe)) { throw "python.exe не появился: $pyExe" }
    $v = Invoke-PerplProcess -FilePath $pyExe -Arguments '-c "import sys; print(sys.version.split()[0])"' -WorkingDirectory $pyDir -TimeoutSec 60
    $live = $v.stdout.Trim()
    if ($live -ne $e.version) { throw "версия python не совпала: манифест $($e.version), живой ответ $live" }

    # Личность установленного бинарника: пара size_bytes + sha256 берётся из
    # одного замера. Поля заполняются после первого замера на площадке; пока
    # пусты — сверка идёт по версии, что выше.
    if ($e.sha256) {
        $liveHash = Get-PerplFileHash -Path $pyExe
        if ((Get-Item $pyExe).Length -ne $e.size_bytes -or $liveHash -ne $e.sha256.ToUpper()) {
            throw 'python.exe не совпал с манифестом: размер или sha256 установленного бинарника'
        }
    }

    Set-Content -Path $marker -Value $e.version -Encoding ASCII
    Remove-Item $exe -Force -ErrorAction SilentlyContinue
    return @{ version = $live; path = $pyExe }
}
