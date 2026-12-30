# start-ngrok-fok.ps1 — обёртка службы туннеля perpl-ngrok-fok.
# Читает NGROK_AUTHTOKEN из окружения процесса службы: шаг 11 ставит его через
# nssm в окружение самой службы, и ngrok наследует переменную отсюда. Запасное
# чтение машинного окружения остаётся для узлов, поставленных до 30.12.2026
# (laptop_2), где токен лежит в реестре машины.
# Токен не печатается и в файлы не пишется.
# Туннель: tcp 5985 (WinRM-управление площадкой). ngrok на FOK работает
# с переменными окружения, конфиг-файл не используется (полевая ошибка).

$ErrorActionPreference = 'Continue'
$root = 'C:\Perpl_onprem'
$ngrok = Join-Path $root 'ngrok\ngrok.exe'

$token = [Environment]::GetEnvironmentVariable('NGROK_AUTHTOKEN', 'Process')
if ([string]::IsNullOrWhiteSpace($token)) {
    $token = [Environment]::GetEnvironmentVariable('NGROK_AUTHTOKEN', 'Machine')
}
if ([string]::IsNullOrWhiteSpace($token)) {
    Write-Output 'NGROK_AUTHTOKEN_NOT_SET'
    exit 3
}

# Зарезервированный адрес туннеля обязателен: шаг 11 передаёт его в окружение
# службы из поля tunnel.tcp_remote_addr конфигурации установки (единый источник
# истины). Переменной нет или она пуста — именованный отказ точки подготовки:
# без адреса ngrok выдал бы случайный, и удалённое управление площадкой терялось
# бы после каждого перезапуска службы (блокер E, П32). Флаг --url в текущем агенте
# заменяет устаревший --remote-addr (справка ngrok, раздел ngrok tcp).
$remoteAddr = [Environment]::GetEnvironmentVariable('NGROK_TCP_REMOTE_ADDR', 'Process')
if ([string]::IsNullOrWhiteSpace($remoteAddr)) {
    Write-Output 'NGROK_TCP_REMOTE_ADDR_NOT_SET provisioning fault: зарезервированный адрес туннеля не задан; служба не запускается, чтобы не получить случайный адрес'
    exit 4
}
& $ngrok tcp 5985 --url ("tcp://" + $remoteAddr) --log (Join-Path $root 'logs\ngrok-fok.log') --log-format logfmt
exit $LASTEXITCODE
