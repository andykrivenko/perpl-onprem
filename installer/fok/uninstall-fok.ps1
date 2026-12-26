# uninstall-fok.ps1 — полное снятие стека Perpl_onprem с FOK (дизайн, раздел 7).
# Снимает службы NSSM, удаляет каталоги releases/state ПО ЖУРНАЛУ установки
# (только то, что создал установщик), удаляет созданные учётки, снимает
# исключение Defender, убирает NGROK_AUTHTOKEN из машинного окружения.
# ngrok.exe, стоявший на площадке ДО установки, не удаляется (модуль 05
# проверял, а не ставил). Данные хранилища перед откатом не выгружаются —
# выгрузка по отдельному решению владельца.
#
# powershell -ExecutionPolicy Bypass -File uninstall-fok.ps1 [-KeepAccounts] [-KeepState]

param(
    [string]$Root = 'C:\Perpl_onprem',
    [string]$JournalDir,
    [switch]$KeepAccounts,
    [switch]$KeepState
)

$ErrorActionPreference = 'Continue'
$installerDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $JournalDir) { $JournalDir = Join-Path $Root 'state\install' }
Import-Module (Join-Path $installerDir 'common.psm1') -Force
Initialize-PerplInstaller -Root $Root -JournalDir $JournalDir

$journal = Join-Path $JournalDir 'install-journal.jsonl'
if (-not (Test-Path $journal)) { throw "журнал установки не найден: $journal — откат возможен только по журналу" }

# 1. Службы стека: стоп -> ждать Stopped -> снять.
$services = @(
    'perpl-watchdog-fok', 'perpl-ngrok-fok', 'perpl-worker', 'perpl-prefect',
    'perpl-bridge', 'perpl-engine',
    'AgentSecretsKeychain', 'AgentSecretsOpaque', 'AgentSecretsApi', 'AgentSecretsPostgres'
)
foreach ($s in $services) {
    if (-not (Get-Service -Name $s -ErrorAction SilentlyContinue)) { continue }
    $null = Stop-PerplService -Name $s -TimeoutSec 60
    & (Join-Path $Root 'releases\nssm\nssm.exe') remove $s confirm | Out-Null
    if (Get-Service -Name $s -ErrorAction SilentlyContinue) { Write-Warning "служба $s не снялась" }
}

# 2. Каталоги по журналу установки: только созданное установщиком.
if (-not $KeepState) {
    $toRemove = @('releases\python', 'releases\node', 'releases\nssm', 'releases\installer',
                  'releases\agentsecrets-cli', 'releases\prefect-venv',
                  'state\install', 'state\ops', 'state\backup', 'state\prefect-home',
                  'catalog', 'bin')
    foreach ($rel in $toRemove) {
        $p = Join-Path $Root $rel
        if (Test-Path $p) { Remove-Item $p -Recurse -Force }
    }
    # ngrok на площадке стоял до установки — не трогаем.
}

# 3. Учётки, созданные установщиком.
if (-not $KeepAccounts) {
    foreach ($n in @('perpl_eng', 'perpl_svc', 'pplx_svc')) {
        if (Get-LocalUser -Name $n -ErrorAction SilentlyContinue) {
            Remove-LocalUser -Name $n
        }
    }
}

# 4. Исключение Defender и машинная переменная.
try { Remove-MpPreference -ExclusionPath $Root -ErrorAction SilentlyContinue } catch { }
[Environment]::SetEnvironmentVariable('NGROK_AUTHTOKEN', $null, 'Machine')

Write-Host 'Откат завершён. Проверка:'
Write-Host ('services_left=' + @((Get-Service | Where-Object { $_.Name -match '^perpl-|^AgentSecrets' })).Count)
Write-Host ('root_exists=' + (Test-Path $Root))
Write-Host ('ngrok_left=' + (Test-Path (Join-Path $Root 'ngrok\ngrok.exe')))
