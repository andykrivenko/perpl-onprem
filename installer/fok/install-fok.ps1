# install-fok.ps1 — оркестратор установки стека Perpl_onprem на FOK.
# Запуск из каталога установщика: powershell -ExecutionPolicy Bypass -File install-fok.ps1
# Дизайн: docs/perpl-etap8-ustanovshchik-fok.md. Секреты приходят переменными окружения
# WinRM-процесса и не печатаются и не пишутся в файлы.
#
# Возобновление: журнал install-journal.jsonl; шаги со статусом ok пропускаются.
# Красный шаг: откат созданного (в обратном порядке) и стоп.

param(
    [string]$Root = 'C:\Perpl_onprem',
    [string]$JournalDir
)

$ErrorActionPreference = 'Continue'   # урока ради: ошибки ловим сами, не глобальным Stop
$installerDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $JournalDir) { $JournalDir = Join-Path $Root 'state\install' }
# Прямой запуск без bootstrap: каталог пакета определяем сами.
if ([string]::IsNullOrWhiteSpace($env:PERPL_INSTALLER_DIR)) { $env:PERPL_INSTALLER_DIR = $installerDir }

Import-Module (Join-Path $installerDir 'common.psm1') -Force
Initialize-PerplInstaller -Root $Root -JournalDir $JournalDir
# Модули дот-сорсятся в скоуп этого скрипта: дублируем корневые переменные
# в его script-scope ($script:Root модуля common.psm1 отсюда не виден).
$script:Root = $Root
$script:JournalDir = $JournalDir

function Fail-BeforeStart {
    param([Parameter(Mandatory=$true)][string]$Reason)
    Write-PerplJournal -Event fail -Step 'preconditions' -Data @{ error = $Reason }
    throw $Reason
}

Write-PerplJournal -Event info -Step 'bootstrap' -Data @{
    root = $Root
    psversion = $PSVersionTable.PSVersion.ToString()
    os = [System.Environment]::OSVersion.VersionString
    secrets_env_present = @{
        deepseek = [bool]$env:DEEPSEEK_API_KEY
        ngrok_authtoken = [bool]$env:NGROK_AUTHTOKEN
        github_token_dev = [bool]$env:GITHUB_TOKEN_DEV
    }
}

# --- Предусловия ---------------------------------------------------------

# 1) Права администратора (службы, учётки, Defender).
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Fail-BeforeStart 'нужен запуск от администратора'
}

# 2) Манифест залочен: незалоченные версии ставят неизвестный прод-стеку софт.
# Пакет кладёт манифест в <installerDir>\releases\manifest.json (build-fok-package.ps1).
$manifestPath = Join-Path $installerDir 'releases\manifest.json'
if (-not (Test-Path $manifestPath)) {
    Fail-BeforeStart "манифест не найден: $manifestPath"
}
$m = Read-PerplManifest -Path $manifestPath
if ($m.pending.Count -gt 0) {
    Fail-BeforeStart ("манифест не залочен: " + ($m.pending -join ', ') + ". Снять версии с laptop_2 и заполнить releases/manifest.json")
}
Write-PerplJournal -Event info -Step 'bootstrap' -Data @{ manifest = 'locked' }

# 3) Порты стека свободны до старта (полевая ошибка №6: на FOK 80/443 заняты IIS,
#    стек их не занимает; список портов фиксирован дизайном, не манифестом).
#    8099 мост, 4200 prefect, 4096 opencode, 4040 локальный API ngrok.
$portMap = @{ bridge = 8099; prefect = 4200; opencode = 4096; ngrok_api = 4040 }
foreach ($k in $portMap.Keys) {
    try {
        Assert-PerplPortFree -Port $portMap[$k] -What $k
    } catch {
        Fail-BeforeStart $_.Exception.Message
    }
}
Write-PerplJournal -Event info -Step 'bootstrap' -Data @{ ports_free = $true }

# --- Шаги ----------------------------------------------------------------

# Порядок фиксирован дизайном (раздел 4). Каждый файл модуля сам вызывает
# Invoke-PerplStep со своим именем и сам решает идемпотентность внутри.
$modules = @(
    'modules\00-inventory.ps1',
    'modules\01-accounts.ps1',
    'modules\02-python.ps1',
    'modules\03-node.ps1',
    'modules\04-nssm.ps1',
    'modules\05-ngrok.ps1',
    # 06-agentsecrets.ps1, 07-secrets.ps1, 08-prefect.ps1, 09-bridge.ps1 —
    # этап 8.2: пишутся по stack-services-lock.json со съёма конфигураций laptop_2.
    'modules\12-catalog.ps1',   # до служб: сторожу и туннелю нужны файлы tools
    'modules\10-watchdogs.ps1',
    'modules\11-tunnel.ps1',
    'modules\90-acceptance.ps1'
)

foreach ($mod in $modules) {
    $path = Join-Path $installerDir $mod
    if (-not (Test-Path $path)) {
        Fail-BeforeStart "модуль не найден: $mod"
    }
    try {
        . $path
    } catch {
        # Ошибка до/внутри Invoke-PerplStep: журнал уже мог получить fail от обёртки.
        # Если нет — пишем сами и откатываем то, что зарегистрировано.
        Write-PerplJournal -Event fail -Step $mod -Data @{ error = $_.Exception.Message }
        if ((Get-PerplPendingRollbackCount) -gt 0) { Invoke-PerplRollbackAll }
        throw "модуль $mod упал: $($_.Exception.Message)"
    }
}

Write-PerplJournal -Event ok -Step 'install-fok.complete' -Data @{ modules = $modules.Count }
Write-Host 'Установка завершена зелёно. Журнал:' $JournalDir
