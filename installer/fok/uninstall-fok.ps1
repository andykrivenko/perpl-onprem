# uninstall-fok.ps1 — полное снятие стека Perpl_onprem с FOK (дизайн, раздел 7).
# КАТАЛОГИ: снимается ФИКСИРОВАННЫЙ список окна 8.1 (см. ниже), а не разбор
# журнала построчно; журнал установки используется как предусловие и источник
# факта, что установщик вообще работал на этой машине.
# ВАЖНО про pplx_svc: в его профиле лежит хранилище (.agentsecrets). Удаление
# учётки без удаления профиля оставит данные без доступа. Учётки удаляются
# только со сверкой журнала; pplx_svc дополнительно требует -ForceAccounts.
#
# powershell -ExecutionPolicy Bypass -File uninstall-fok.ps1 [-KeepAccounts] [-KeepState]

param(
    [string]$Root = 'C:\Perpl_onprem',
    [string]$JournalDir,
    [switch]$KeepAccounts,
    [switch]$KeepState,
    [switch]$ForceAccounts
)

$ErrorActionPreference = 'Continue'
$installerDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $JournalDir) { $JournalDir = Join-Path $Root 'state\install' }
Import-Module (Join-Path $installerDir 'common.psm1') -Force
Initialize-PerplInstaller -Root $Root -JournalDir $JournalDir

$exitCode = 0

# Предусловия: администратор, журнал установки, nssm.
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'нужен запуск от администратора'
}
$journal = Join-Path $JournalDir 'install-journal.jsonl'
if (-not (Test-Path $journal)) { throw "журнал установки не найден: $journal — откат возможен только после установки этим установщиком" }
$nssmExe = Join-Path $Root 'releases\nssm\nssm.exe'

# 1. Службы стека окна 8.1 (+ 8.2 на случай их наличия): стоп -> ждать Stopped -> снять.
$services = @(
    'perpl-watchdog-fok', 'perpl-ngrok-fok', 'perpl-worker', 'perpl-prefect',
    'perpl-bridge', 'perpl-engine',
    'AgentSecretsKeychain', 'AgentSecretsOpaque', 'AgentSecretsApi', 'AgentSecretsPostgres'
)
foreach ($s in $services) {
    try {
        if (-not (Get-Service -Name $s -ErrorAction SilentlyContinue)) { continue }
        $null = Stop-PerplService -Name $s -TimeoutSec 60
        if (Test-Path $nssmExe) {
            & $nssmExe remove $s confirm | Out-Null
        } else {
            sc.exe delete $s | Out-Null
        }
        if (Get-Service -Name $s -ErrorAction SilentlyContinue) {
            Write-Warning "служба $s не снялась"
            $exitCode = 2
        }
    } catch {
        Write-Warning "служба $s: $($_.Exception.Message)"
        $exitCode = 2
    }
}

# 2. Каталоги окна 8.1 — фиксированный список. ngrok на площадке стоял до
#    установки (модуль 05 проверял, а не ставил) — НЕ трогаем.
if (-not $KeepState) {
    $dirs = @(
        'releases\python', 'releases\node', 'releases\nssm', 'releases\installer',
        'releases\agentsecrets-cli', 'releases\prefect-venv',
        'state\install', 'state\ops', 'state\backup', 'state\prefect-home',
        'catalog', 'bin', 'tools'
    )
    foreach ($rel in $dirs) {
        $p = Join-Path $Root $rel
        if (Test-Path $p) { Remove-Item $p -Recurse -Force }
    }
}

# 3. Учётки: только созданные установщиком (в журнале есть шаг accounts).
#    pplx_svc несёт профиль хранилища — удаляется только с -ForceAccounts.
if (-not $KeepAccounts) {
    $accountsOk = $false
    foreach ($line in [System.IO.File]::ReadLines($journal)) {
        if ($line -match '"step":"accounts"' -and $line -match '"event":"ok"') { $accountsOk = $true; break }
    }
    if (-not $accountsOk) {
        Write-Warning 'шаг accounts в журнале не зелёный — учётки установщиком не создавались, не удаляю'
    } else {
        foreach ($n in @('perpl_eng', 'perpl_svc', 'pplx_svc')) {
            if ($n -eq 'pplx_svc') {
                $profile = 'C:\Users\pplx_svc'
                if ((Test-Path $profile) -and -not $ForceAccounts) {
                    Write-Warning "профиль $profile с данными хранилища останется без владельца; повтори с -ForceAccounts для удаления учётки"
                    continue
                }
            }
            if (Get-LocalUser -Name $n -ErrorAction SilentlyContinue) {
                Remove-LocalUser -Name $n
                if (Get-LocalUser -Name $n -ErrorAction SilentlyContinue) {
                    Write-Warning "учётка $n не удалилась"
                    $exitCode = 2
                }
            }
        }
    }
}

# 4. Исключение Defender и машинная переменная.
try { Remove-MpPreference -ExclusionPath $Root -ErrorAction SilentlyContinue } catch { }
[Environment]::SetEnvironmentVariable('NGROK_AUTHTOKEN', $null, 'Machine')

Write-Host 'Откат завершён. Проверка:'
$left = @((Get-Service | Where-Object { $_.Name -match '^perpl-|^AgentSecrets' }))
Write-Host ('services_left=' + $left.Count)
Write-Host ('root_exists=' + (Test-Path $Root))
Write-Host ('ngrok_left=' + (Test-Path (Join-Path $Root 'ngrok\ngrok.exe')))
if ($left.Count -gt 0) { $exitCode = 2 }
exit $exitCode
