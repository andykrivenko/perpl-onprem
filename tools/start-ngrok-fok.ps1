# start-ngrok-fok.ps1 — обёртка службы туннеля perpl-ngrok-fok.
# Читает NGROK_AUTHTOKEN из МАШИННОГО окружения (реестр) в момент старта:
# службы наследуют среду SCM с загрузки системы, машинные переменные,
# выставленные после загрузки, без перезагрузки они не видят — поэтому
# читаем сами, а не полагаемся на окружение процесса.
# Токен не печатается и в файлы не пишется.
# Туннель: tcp 5985 (WinRM-управление площадкой). ngrok на FOK работает
# с переменными окружения, конфиг-файл не используется (полевая ошибка).

$ErrorActionPreference = 'Continue'
$root = 'C:\Perpl_onprem'
$ngrok = Join-Path $root 'ngrok\ngrok.exe'

$token = [Environment]::GetEnvironmentVariable('NGROK_AUTHTOKEN', 'Machine')
if ([string]::IsNullOrWhiteSpace($token)) {
    Write-Output 'NGROK_AUTHTOKEN_NOT_SET'
    exit 3
}

& $ngrok tcp 5985 --log (Join-Path $root 'logs\ngrok-fok.log') --log-format logfmt
exit $LASTEXITCODE
