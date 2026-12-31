# bootstrap-fok.ps1 — малый загрузчик, доставляется на FOK целиком по WinRM
# (единственная точка входа). Скачивает пакет установщика из публичного репозитория
# andykrivenko/perpl-onprem, сверяет отпечаток с lock-файлом, распаковывает и
# запускает install-fok.ps1.
#
# Секреты передаются переменными окружения WinRM-процесса:
#   GITHUB_TOKEN_DEV — необязательный: read-only Contents репозитория, снимает
#   анонимный лимит запросов GitHub API; без него загрузчик работает анонимно
#   на публичном репозитории и заголовок Authorization не ставит;
#   DEEPSEEK_API_KEY, NGROK_AUTHTOKEN — дальше в установщик.
# Значения не печатаются и не пишутся в файлы.
#
# Запуск: powershell -ExecutionPolicy Bypass -File bootstrap-fok.ps1 -ConfigPath C:\Perpl_onprem\config\node.json
#
# Конфигурация узла: файл с параметрами площадки, включая зарезервированный адрес
# туннеля управления (поле tunnel.tcp_remote_addr). Файл живёт на узле вне
# репозитория и передаётся установщику параметром -ConfigPath. Без него установщик
# берёт пример из пакета, где адрес пуст, и шаг 11 отказывает именованной ошибкой
# точки подготовки (provisioning fault), а не запускает туннель со случайным
# адресом (блокер E, П32).

param(
    [string]$Root = 'C:\Perpl_onprem',
    [string]$Repo = 'andykrivenko/perpl-onprem',
    [string]$ApiBase = 'https://api.github.com',
    [string]$ConfigPath
)

$ErrorActionPreference = 'Continue'

# Конфигурация узла проверяется до скачивания: отказ по отсутствующему файлу
# должен стоить секунду, а не полную загрузку пакета. Код возврата 2 — отказ до
# первого шага, состояние узла не тронуто (тот же смысл, что у установщика).
if (-not [string]::IsNullOrWhiteSpace($ConfigPath)) {
    if (-not (Test-Path -LiteralPath $ConfigPath)) {
        Write-Host ("bootstrap: конфигурация узла не найдена: " + $ConfigPath)
        exit 2
    }
    $ConfigPath = (Resolve-Path -LiteralPath $ConfigPath).Path
}

# TLS 1.2 явно: PS 5.1 без него не говорит с api.github.com.
try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch { }

# Токен необязателен: репозиторий публичный, анонимный доступ работает. С токеном
# GitHub API не режет лимит запросов, без токена заголовок не ставится вовсе.

function Get-PerplRaw {
    param(
        [Parameter(Mandatory=$true)][string]$Repo,
        [Parameter(Mandatory=$true)][string]$Path,
        [Parameter(Mandatory=$true)][string]$OutFile,
        [int]$DeadlineSec = 300
    )
    $url = "$ApiBase/repos/$Repo/contents/$Path"
    $req = [System.Net.HttpWebRequest]::Create($url)
    $req.Method = 'GET'
    $req.Timeout = 30000
    $req.ReadWriteTimeout = 60000
    if ($env:GITHUB_TOKEN_DEV) {
        $req.Headers.Add('Authorization', "token $env:GITHUB_TOKEN_DEV")
    }
    $req.Accept = 'application/vnd.github.raw'
    $req.UserAgent = 'perpl-onprem-installer'
    $resp = $req.GetResponse()
    $s = $resp.GetResponseStream()
    $fs = [System.IO.File]::Create($OutFile)
    $buf = New-Object byte[] 65536
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    while ($sw.Elapsed.TotalSeconds -lt $DeadlineSec) {
        $n = $s.Read($buf, 0, $buf.Length)
        if ($n -le 0) { break }
        $fs.Write($buf, 0, $n)
    }
    $fs.Close(); $s.Close(); $resp.Close()
    if ($sw.Elapsed.TotalSeconds -ge $DeadlineSec) { throw "таймаут скачивания $Path" }
    if ((Get-Item $OutFile).Length -eq 0) { throw "пустой ответ GitHub API: $Path" }
}

$work = Join-Path $env:TEMP ('perpl-bootstrap-' + (Get-Date -Format 'yyyyMMddHHmmss'))
New-Item -ItemType Directory -Path $work -Force | Out-Null
$exitCode = 1

try {
    # 1) Lock-файл: имя пакета и его sha256 (коммитится вместе с пакетом).
    $lockFile = Join-Path $work 'bundle.lock.json'
    Get-PerplRaw -Repo $Repo -Path 'dist/bundle.lock.json' -OutFile $lockFile
    $lock = Get-Content $lockFile -Raw | ConvertFrom-Json

    # 1а) Имя файла пакета и его отпечаток. Имя приходит из лока и подставляется
    #     в путь dist\, поэтому принимается только простое имя файла: лок с
    #     каталогами или с '..' уводил бы загрузку за пределы dist. Лок без
    #     sha256 останавливает установку человеческой строкой: без отпечатка
    #     пакет нечем проверить, и слово «проверено» стало бы обещанием.
    $bundleName = [string]$lock.bundle_file
    if ([string]::IsNullOrWhiteSpace($bundleName) -or ($bundleName -ne [IO.Path]::GetFileName($bundleName)) -or ($bundleName -match '\.\.')) {
        throw "bundle_file в локе - не простое имя файла: '$bundleName'"
    }
    if (-not $lock.PSObject.Properties['sha256'] -or [string]::IsNullOrWhiteSpace([string]$lock.sha256)) {
        throw 'в локе нет sha256: без отпечатка пакета установка не проверяется'
    }

    # 2) Пакет установщика (скрипты + манифест, без бинарников вендоров).
    $zip = Join-Path $work $bundleName
    Get-PerplRaw -Repo $Repo -Path ("dist/" + $bundleName) -OutFile $zip
    $size = (Get-Item $zip).Length
    $hasSize = ($lock.PSObject.Properties['size_bytes'] -and $null -ne $lock.size_bytes -and $lock.size_bytes -ge 0)
    if ($hasSize -and $size -ne $lock.size_bytes) { throw "размер пакета не совпал: lock $($lock.size_bytes), факт $size" }
    $sha = (Get-FileHash -Path $zip -Algorithm SHA256).Hash
    if ($sha -ne $lock.sha256.ToUpper()) { throw "sha256 пакета не совпал: lock $($lock.sha256), факт $sha" }

    # 2а) Коммит-источник пакета. Лок пишет поле source_commit сборщик
    #     (tools\build-fok-package.ps1), но до этой правки загрузчик его не читал,
    #     и пакет был привязан только к своему отпечатку: по установке нельзя было
    #     сказать, из какого состояния репозитория он собран. Значение мусорное —
    #     отказ до распаковки: лок, который называет не коммит, хуже лока без поля.
    #     Поля нет — печатается честная строка и установка идёт: старые локи
    #     собраны до появления поля, и превращать свидетельство о происхождении
    #     в предусловие установки значило бы менять правило доставки задним числом.
    $srcCommit = ''
    if ($lock.PSObject.Properties['source_commit']) { $srcCommit = [string]$lock.source_commit }
    if ([string]::IsNullOrWhiteSpace($srcCommit)) {
        Write-Host 'bootstrap: лок без source_commit - пакет не привязан к коммиту-источнику, остаётся отпечаток пакета'
    } elseif ($srcCommit -notmatch '^[0-9a-fA-F]{40}$') {
        throw "source_commit в локе не коммит: $srcCommit"
    } else {
        Write-Host ('bootstrap: пакет собран из коммита ' + $srcCommit)
    }

    # 3) Распаковка в .new, проверка целостности, потом обмен со старым —
    #    прежняя рабочая копия не уничтожается до успешной распаковки новой.
    #    Если прошлый прогон упал на обмене и оставил .old при отсутствующем $dst —
    #    сначала восстанавливаем рабочую копию из .old.
    $instBase = Join-Path $Root 'releases\installer'
    $dst = Join-Path $instBase $sha.Substring(0, 12)
    $new = $dst + '.new'
    $old = $dst + '.old'
    New-Item -ItemType Directory -Path $instBase -Force | Out-Null
    if ((-not (Test-Path $dst)) -and (Test-Path $old)) { Move-Item $old $dst -Force }
    if (Test-Path $new) { Remove-Item $new -Recurse -Force }
    # Защита обмена: если $dst на месте, прежний .old убираем ДО Move-Item,
    # иначе существует путь, где Move-Item вложит $dst внутрь .old.
    if ((Test-Path $dst) -and (Test-Path $old)) { Remove-Item $old -Recurse -Force }
    Expand-Archive -Path $zip -DestinationPath $new -Force
    # Целостность пакета: не только install-fok.ps1, но и общий слой и модули.
    if (-not (Test-Path (Join-Path $new 'install-fok.ps1'))) { throw "install-fok.ps1 нет в распакованном пакете: $new" }
    if (-not (Test-Path (Join-Path $new 'common.psm1'))) { throw "common.psm1 нет в распакованном пакете: $new" }
    $modCount = @(Get-ChildItem (Join-Path $new 'modules') -Filter '*.ps1' -ErrorAction SilentlyContinue)
    if ($modCount.Count -lt 5) { throw "модулей в пакете меньше 5 ($($modCount.Count)): $new" }
    if (Test-Path $dst) { Move-Item $dst $old -Force }
    Move-Item $new $dst -Force
    if (Test-Path $old) { Remove-Item $old -Recurse -Force }

    $install = Join-Path $dst 'install-fok.ps1'

    # 4) Оркестратор, с таймаутом ожидания. Секреты уходят дальше переменными
    #    окружения, не аргументами.
    $env:PERPL_INSTALLER_DIR = $dst
    # Конфигурация узла уходит установщику параметром, когда задана; секреты
    # по-прежнему идут только переменными окружения, не аргументами.
    # -NonInteractive обязателен: stdin сюда не перенаправляется, поэтому любой
    # запрос ввода в дочернем установщике ждал бы ответа до конца двухчасового
    # ожидания и упёрся бы в отказ «установщик не завершился за 2 часа».
    $installArgs = @('-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File', $install, '-Root', $Root)
    if (-not [string]::IsNullOrWhiteSpace($ConfigPath)) {
        # Кавычки вокруг пути: Start-Process склеивает аргументы пробелом, и путь
        # с пробелом без кавычек распался бы на два аргумента.
        $installArgs += @('-ConfigPath', ('"' + $ConfigPath + '"'))
        Write-Host ('bootstrap: конфигурация узла ' + $ConfigPath)
    }
    $p = Start-Process -FilePath 'powershell.exe' `
        -ArgumentList $installArgs `
        -PassThru -NoNewWindow
    # Р2: объект процесса обязан удерживать дескриптор, иначе .ExitCode после
    # WaitForExit отдаёт пустое значение и провал установки выглядит как успех.
    $null = $p.Handle
    if (-not $p.WaitForExit(7200000)) {   # 2 часа на всю установку
        $null = & taskkill /PID $p.Id /T /F 2>$null
        throw 'установщик не завершился за 2 часа'
    }
    if ($null -eq $p.ExitCode) {
        # Код выхода не прочитан: успехом это считать нельзя, $exitCode остаётся 1.
        Write-Host 'bootstrap: код выхода установщика не прочитан, установка считается неуспешной'
    } else {
        $exitCode = $p.ExitCode
    }
    Write-Host ('bootstrap: install-fok exit=' + $exitCode)
} finally {
    if (Test-Path $work) { Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue }
}

exit $exitCode
