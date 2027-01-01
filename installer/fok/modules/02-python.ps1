# 02-python.ps1 — базовый интерпретатор Python той же версии, что в прод-стеке
# laptop_2 (версия и sha256 — в releases/manifest.json, запись python).
# Тихая установка официального дистрибутива. Никаких задач от SYSTEM: python
# ставится в releases, службы его вызывают под своими учётками.

# --- Зарегистрированный Python: снятие остатка -------------------------------
# Красный №6 этапа 4, попытка №5. Установщик python.org ставит несколько
# MSI-продуктов и пишет регистрацию PythonCore с InstallPath в наш каталог.
# Откат П48 снял только каталог releases\python, регистрация осталась; бандл с
# /quiet увидел её и вернулся, не разложив файлы, python.exe не появился и
# bootstrap вышел с кодом 1.
#
# Живые факты FOK 01.01.2027 (чистка узла, 00:27-00:31), состояние «регистрации
# есть, файлов нет»:
# - бандл с ключами установки возвращает 0 за секунду и файлов не раскладывает:
#   Burn видит компоненты Present, кэш Complete, планировать нечего;
# - бандл /repair /quiet тоже не путь: 1602 и файлов нет;
# - рабочий путь — ремонт msiexec /fa по кодам продуктов: core, exe, lib, dev,
#   doc, tcltk, pip; python.exe появляется после ремонта exe-продукта, затем
#   бандл /uninstall /quiet снимает все семь продуктов;
# - бандл лежит в Package Cache профиля учётки, а не только в ProgramData, и
#   после снятия сам чистит свой кэш, поэтому план снятия не должен зависеть от
#   наличия бандла: без него снимаем msiexec /x по кодам продуктов.
# Поэтому при отсутствии python.exe снятие идёт так: ремонт продуктами, живая
# проверка python.exe, деинсталляция, затем снятие каталога откатом.

function Get-PerplPythonInstallArguments {
    # Ключи тихой установки бандла: один источник для установки, чтобы состав
    # установленного Python не зависел от места вызова.
    param([Parameter(Mandatory=$true)][string]$TargetDir)
    return "/quiet InstallAllUsers=1 TargetDir=`"$TargetDir`" Include_test=0 Include_launcher=0 PrependPath=0"
}

function ConvertTo-PerplComparePath {
    # Сравнимый вид пути: без кавычек, с обратными слэшами, без хвостового слэша.
    param([string]$Path)
    if (-not $Path) { return '' }
    $x = $Path.Trim().Trim('"').Replace('/', '\')
    while ($x.Length -gt 1 -and $x.EndsWith('\')) { $x = $x.Substring(0, $x.Length - 1) }
    return $x
}

function Test-PerplPathInside {
    # Путь лежит внутри каталога. Граница каталога обязательна: иначе
    # releases\python2 считался бы нашим releases\python.
    param([string]$Path, [string]$Root)
    $p = ConvertTo-PerplComparePath -Path $Path
    $r = ConvertTo-PerplComparePath -Path $Root
    if (-not $p -or -not $r) { return $false }
    if ($p.Equals($r, [System.StringComparison]::OrdinalIgnoreCase)) { return $true }
    return $p.StartsWith($r + '\', [System.StringComparison]::OrdinalIgnoreCase)
}

function Get-PerplPythonRegistrations {
    # Только чтение реестра. Отдаёт записи, чей путь установки лежит в нашем
    # каталоге: kind = core (PythonCore) или msi (запись Uninstall с кодом
    # продукта), поля name, code, install_path.
    param([Parameter(Mandatory=$true)][string]$PyDir)
    $out = @()
    foreach ($root in @('HKLM:\SOFTWARE\Python\PythonCore','HKLM:\SOFTWARE\WOW6432Node\Python\PythonCore','HKCU:\SOFTWARE\Python\PythonCore')) {
        if (-not (Test-Path -LiteralPath $root)) { continue }
        foreach ($ver in @(Get-ChildItem -LiteralPath $root -ErrorAction SilentlyContinue)) {
            $ipKey = Join-Path $ver.PSPath 'InstallPath'
            if (-not (Test-Path -LiteralPath $ipKey)) { continue }
            $ip = ''
            try { $ip = [string](Get-ItemProperty -LiteralPath $ipKey -ErrorAction Stop).'(default)' } catch { continue }
            if (Test-PerplPathInside -Path $ip -Root $PyDir) {
                $out += @{ kind = 'core'; name = ('PythonCore ' + $ver.PSChildName); code = ''; install_path = $ip }
            }
        }
    }
    foreach ($root in @('HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall','HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall','HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall')) {
        if (-not (Test-Path -LiteralPath $root)) { continue }
        foreach ($key in @(Get-ChildItem -LiteralPath $root -ErrorAction SilentlyContinue)) {
            $props = $null
            try { $props = Get-ItemProperty -LiteralPath $key.PSPath -ErrorAction Stop } catch { continue }
            $name = [string]$props.DisplayName
            if (-not $name -or -not $name.StartsWith('Python', [System.StringComparison]::OrdinalIgnoreCase)) { continue }
            $ip = [string]$props.InstallLocation
            if (-not $ip) { $ip = [string]$props.InstallPath }
            if (-not (Test-PerplPathInside -Path $ip -Root $PyDir)) { continue }
            $out += @{ kind = 'msi'; name = $name; code = [string]$key.PSChildName; install_path = $ip }
        }
    }
    return @($out)
}

function Get-PerplMsiexecPath {
    # Один путь к msiexec на ремонт и снятие.
    if ($env:SystemRoot) { return (Join-Path $env:SystemRoot 'System32\msiexec.exe') }
    return 'C:\Windows\System32\msiexec.exe'
}

function Get-PerplPythonBundleCandidates {
    # Где искать бандл: ProgramData и кэши профилей учёток. Живой факт FOK:
    # бандл лежал в Package Cache профиля, а в C:\ProgramData\Package Cache были
    # только MSI-файлы. Roots — подмена в живых проверках.
    param([string[]]$Roots = @())
    if (-not $Roots -or $Roots.Count -eq 0) {
        $list = @('C:\ProgramData\Package Cache')
        if ($env:LOCALAPPDATA) { $list += @(Join-Path $env:LOCALAPPDATA 'Package Cache') }
        $users = 'C:\Users'
        if (Test-Path -LiteralPath $users) {
            foreach ($u in @(Get-ChildItem -LiteralPath $users -Directory -ErrorAction SilentlyContinue)) {
                $list += @(Join-Path $u.FullName 'AppData\Local\Package Cache')
            }
        }
        $Roots = @($list | Select-Object -Unique)
    }
    $found = @()
    foreach ($r in @($Roots)) {
        if (-not $r -or -not (Test-Path -LiteralPath $r)) { continue }
        $found += @(Get-ChildItem -LiteralPath $r -Recurse -Filter 'python-*-amd64.exe' -File -ErrorAction SilentlyContinue)
    }
    return @($found | Sort-Object -Property FullName)
}

function Get-PerplPythonUninstallPlan {
    # Чем снимать: бандл из любого Package Cache с /uninstall /quiet, если он
    # там есть, иначе msiexec /x по кодам продуктов. Бандл своей версии
    # предпочитается: чужой бандл снёс бы не тот Python. Отсутствие бандла —
    # не ошибка: после ремонта файлы на месте и /x проходит по кодам.
    param(
        [object[]]$Entries = @(),
        [string]$Version = '',
        [string[]]$PackageCache = @()
    )
    $codes = @($Entries | Where-Object { $_.kind -eq 'msi' -and $_.code } | ForEach-Object { [string]$_.code } | Select-Object -Unique)
    $bundle = ''
    $files = @(Get-PerplPythonBundleCandidates -Roots $PackageCache)
    $preferred = @($files | Where-Object { $Version -and $_.Name.Contains('-' + $Version + '-') })
    if ($preferred.Count -gt 0) { $bundle = $preferred[0].FullName }
    elseif ($files.Count -gt 0) { $bundle = $files[0].FullName }
    $method = 'none'
    if ($bundle) { $method = 'bundle' } elseif ($codes.Count -gt 0) { $method = 'msiexec' }
    return @{ method = $method; bundle = $bundle; codes = @($codes) }
}

function Get-PerplPythonRepairOrder {
    # Порядок ремонта: сначала core, затем exe, затем остальные продукты.
    # Живой факт FOK: python.exe появляется после ремонта exe-продукта.
    param([object[]]$Entries = @())
    $ranked = @()
    $i = 0
    foreach ($e in @($Entries)) {
        if ($e.kind -ne 'msi' -or -not $e.code) { continue }
        $n = [string]$e.name
        $rank = 2
        if ($n -match 'Core') { $rank = 0 } elseif ($n -match 'Exe') { $rank = 1 }
        $ranked += [pscustomobject]@{ rank = $rank; index = $i; code = [string]$e.code }
        $i++
    }
    return @($ranked | Sort-Object -Property rank, index | ForEach-Object { $_.code })
}

function Invoke-PerplPythonRepair {
    # Ремонт продуктов msiexec /fa: единственный живой путь вернуть файлы, когда
    # регистрации есть, а каталог пуст. Код возврата проверяется, непрошедший
    # вызов даёт исключение. Runner — подмена вызова в живых проверках.
    param(
        [Parameter(Mandatory=$true)][string[]]$Codes,
        [string]$WorkingDirectory = '.',
        [scriptblock]$Runner = $null,
        [int]$TimeoutSec = 900
    )
    if (@($Codes).Count -eq 0) { return @() }
    if (-not $Runner) {
        $Runner = {
            param($FilePath, $Arguments, $WorkDir, $Timeout)
            Invoke-PerplProcess -FilePath $FilePath -Arguments $Arguments -WorkingDirectory $WorkDir -TimeoutSec $Timeout -ExpectedExitCode 0
        }
    }
    $msiexec = Get-PerplMsiexecPath
    $done = @()
    foreach ($code in @($Codes)) {
        $null = & $Runner $msiexec ('/fa ' + $code + ' /qn') $WorkingDirectory $TimeoutSec
        $done += ('repair=' + $code)
    }
    return @($done)
}

function Invoke-PerplPythonUninstall {
    # Один вызов деинсталляции с проверкой кода возврата: непрошедший вызов даёт
    # исключение, а не тихий пропуск. Runner — подмена вызова в живых проверках;
    # в работе это Invoke-PerplProcess с ожидаемым кодом 0.
    param(
        [Parameter(Mandatory=$true)][hashtable]$Plan,
        [string]$WorkingDirectory = '.',
        [scriptblock]$Runner = $null,
        [int]$TimeoutSec = 900
    )
    if (-not $Runner) {
        $Runner = {
            param($FilePath, $Arguments, $WorkDir, $Timeout)
            Invoke-PerplProcess -FilePath $FilePath -Arguments $Arguments -WorkingDirectory $WorkDir -TimeoutSec $Timeout -ExpectedExitCode 0
        }
    }
    $done = @()
    if ($Plan.method -eq 'bundle') {
        $null = & $Runner $Plan.bundle '/uninstall /quiet' $WorkingDirectory $TimeoutSec
        $done += ('bundle=' + $Plan.bundle)
    } elseif ($Plan.method -eq 'msiexec') {
        $msiexec = Get-PerplMsiexecPath
        foreach ($code in @($Plan.codes)) {
            $null = & $Runner $msiexec ('/x ' + $code + ' /quiet /norestart') $WorkingDirectory $TimeoutSec
            $done += ('msi=' + $code)
        }
    } else {
        throw 'план деинсталляции пуст: регистрация Python есть, а снимать нечем'
    }
    return @($done)
}

function Invoke-PerplPythonRegistryRemoval {
    # Полное снятие зарегистрированного Python.
    # Файлы на месте — сразу деинсталляция.
    # Файлов нет — сначала ремонт продуктами msiexec /fa (бандл файлов не
    # разложит), затем живая проверка python.exe: не появился — красный с
    # докладом, а не тихий переход к деинсталляции.
    # Регистраций нет — делать нечего, откат не пишет ложную ошибку.
    # Registrations и Runner — для живых проверок; в работе читается реестр.
    param(
        [Parameter(Mandatory=$true)][string]$PyDir,
        [string]$Version = '',
        [object[]]$Registrations = $null,
        [scriptblock]$Runner = $null,
        [int]$TimeoutSec = 900,
        [string[]]$PackageCache = @()
    )
    $entries = @()
    if ($null -ne $Registrations) { $entries = @($Registrations) } else { $entries = @(Get-PerplPythonRegistrations -PyDir $PyDir) }
    if ($entries.Count -eq 0) { return @() }
    $pyExe = Join-Path $PyDir 'python.exe'
    # Рабочий каталог вызова msiexec. Каталог releases\python мог быть снят
    # вместе с установкой, а запуск процесса с несуществующим рабочим каталогом
    # падает на «недопустимое имя каталога» ещё до msiexec: ремонт /fa, который
    # вернул бы файлы на прежнее место, так и не начинался, и переустановка на
    # узле после снятия краснела (блокер аудита P4E 01.01.2027, Б7). Поэтому
    # каталог вызова всегда существующий: сам каталог python, если он есть,
    # иначе корень системы, временный каталог или текущий.
    $workDir = $PyDir
    if (-not (Test-Path -LiteralPath $workDir)) {
        foreach ($fallback in @($env:SystemRoot, $env:TEMP, (Get-Location).Path)) {
            if ($fallback -and (Test-Path -LiteralPath $fallback)) { $workDir = $fallback; break }
        }
    }
    $steps = @()
    if (-not (Test-Path -LiteralPath $pyExe)) {
        $codes = @(Get-PerplPythonRepairOrder -Entries $entries)
        if ($codes.Count -eq 0) {
            throw 'регистрация Python есть, файлов нет и кодов продуктов для ремонта нет: снятие невозможно'
        }
        $steps += @(Invoke-PerplPythonRepair -Codes $codes -WorkingDirectory $workDir -Runner $Runner -TimeoutSec $TimeoutSec)
        if (-not (Test-Path -LiteralPath $pyExe)) {
            throw ('после ремонта msiexec /fa python.exe не появился: ' + $pyExe)
        }
    }
    $plan = Get-PerplPythonUninstallPlan -Entries $entries -Version $Version -PackageCache $PackageCache
    $steps += @(Invoke-PerplPythonUninstall -Plan $plan -WorkingDirectory $workDir -Runner $Runner -TimeoutSec $TimeoutSec)
    return @($steps)
}

function Clear-PerplPythonRegistryLeftover {
    # Остаток прошлой попытки до установки: снять регистрацию тем же путём, что и
    # откат, и записать случай в журнал отдельной строкой с причиной. Registrations
    # и Runner — для живых проверок; в работе читается настоящий реестр.
    param(
        [Parameter(Mandatory=$true)][string]$PyDir,
        [string]$Version = '',
        [object[]]$Registrations = $null,
        [scriptblock]$Runner = $null,
        [string[]]$PackageCache = @()
    )
    $entries = @()
    if ($null -ne $Registrations) { $entries = @($Registrations) } else { $entries = @(Get-PerplPythonRegistrations -PyDir $PyDir) }
    if ($entries.Count -eq 0) { return $false }
    $plan = Get-PerplPythonUninstallPlan -Entries $entries -Version $Version -PackageCache $PackageCache
    $data = [ordered]@{
        reason = 'registration-without-python-exe'
        python_exe_present = [bool](Test-Path -LiteralPath (Join-Path $PyDir 'python.exe'))
        method = $plan.method
        entries = @($entries | ForEach-Object { [ordered]@{ kind = $_.kind; name = $_.name; code = $_.code; install_path = $_.install_path } })
    }
    if ($plan.bundle) { $data['bundle'] = $plan.bundle }
    Write-PerplJournal -Event info -Step 'python.registry-leftover' -Data $data
    $null = Invoke-PerplPythonRegistryRemoval -PyDir $PyDir -Version $Version -Registrations $entries -Runner $Runner -PackageCache $PackageCache
    return $true
}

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
    # Остаток прошлой попытки: регистрация есть, python.exe нет. Установщик с
    # /quiet такую регистрацию видит и возвращается без раскладки файлов
    # (красный №6 этапа 4, попытка №5). Снимаем остаток до установки, случай
    # пишется в журнал отдельной строкой.
    if (-not (Test-Path $pyExe)) {
        $null = Clear-PerplPythonRegistryLeftover -PyDir $pyDir -Version ([string]$e.version)
    }
    $exe = Join-Path $env:TEMP ('perpl-python-' + $e.version + '.exe')
    Invoke-PerplDownload -Url $e.archive_url -OutFile $exe -ExpectedSize $e.archive_size_bytes -ExpectedSha256 $e.archive_sha256
    # Временный дистрибутив убирается откатом и на красном пути, не только на зелёном.
    Register-PerplRollback -Undo { param($t) if (Test-Path $t) { Remove-Item $t -Force } } -UndoArgs @($exe)

    # Тихая установка в releases\python (per-user не нужна, AllUsers в наш каталог).
    New-Item -ItemType Directory -Path $pyDir -Force | Out-Null
    $r = Invoke-PerplProcess -FilePath $exe -Arguments (Get-PerplPythonInstallArguments -TargetDir $pyDir) -WorkingDirectory $env:TEMP -TimeoutSec 900
    Register-PerplRollback -Undo { param($d) if (Test-Path $d) { Remove-Item $d -Recurse -Force } } -UndoArgs @($pyDir)
    # Регистрация снимается откатом вместе с каталогом: сначала деинсталляция,
    # потом снятие каталога. Откат идёт от последней записи к первой, поэтому
    # этот блок регистрируется после снятия каталога и исполняется раньше него.
    Register-PerplRollback -Undo { param($d, $v) $null = Invoke-PerplPythonRegistryRemoval -PyDir $d -Version $v } -UndoArgs @($pyDir, [string]$e.version)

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
