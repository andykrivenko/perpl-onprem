# bootstrap-fok.ps1 — малый загрузчик, доставляется на FOK целиком по WinRM
# (единственная точка входа). Скачивает пакет установщика из закрытого репозитория
# andykrivenko/perpl-onprem, сверяет отпечаток с lock-файлом, распаковывает и
# запускает install-fok.ps1.
#
# Секреты передаются переменными окружения WinRM-процесса:
#   GITHUB_TOKEN_DEV — read-only Contents репозитория (используется один раз);
#   DEEPSEEK_API_KEY, NGROK_AUTHTOKEN — дальше в установщик.
# Значения не печатаются и не пишутся в файлы.
#
# Запуск: powershell -ExecutionPolicy Bypass -File bootstrap-fok.ps1

param(
    [string]$Root = 'C:\Perpl_onprem',
    [string]$Repo = 'andykrivenko/perpl-onprem',
    [string]$ApiBase = 'https://api.github.com'
)

$ErrorActionPreference = 'Continue'
$Error.Clear()

if (-not $env:GITHUB_TOKEN_DEV) { throw 'GITHUB_TOKEN_DEV не задан в окружении' }

function Get-PerplRaw {
    param([Parameter(Mandatory=$true)][string]$Repo, [Parameter(Mandatory=$true)][string]$Path, [Parameter(Mandatory=$true)][string]$OutFile)
    $url = "$ApiBase/repos/$Repo/contents/$Path"
    $req = [System.Net.HttpWebRequest]::Create($url)
    $req.Method = 'GET'
    $req.Timeout = 30000
    $req.Headers.Add('Authorization', "token $env:GITHUB_TOKEN_DEV")
    $req.Accept = 'application/vnd.github.raw'
    $req.UserAgent = 'perpl-onprem-installer'
    $resp = $req.GetResponse()
    $s = $resp.GetResponseStream()
    $fs = [System.IO.File]::Create($OutFile)
    $buf = New-Object byte[] 65536
    while (($n = $s.Read($buf, 0, $buf.Length)) -gt 0) { $fs.Write($buf, 0, $n) }
    $fs.Close(); $s.Close(); $resp.Close()
    if ((Get-Item $OutFile).Length -eq 0) { throw "пустой ответ GitHub API: $Path" }
}

$work = Join-Path $env:TEMP ('perpl-bootstrap-' + (Get-Date -Format 'yyyyMMddHHmmss'))
New-Item -ItemType Directory -Path $work -Force | Out-Null

# 1) Lock-файл: имя пакета и его sha256 (коммитится вместе с пакетом).
$lockFile = Join-Path $work 'bundle.lock.json'
Get-PerplRaw -Repo $Repo -Path 'dist/bundle.lock.json' -OutFile $lockFile
$lock = Get-Content $lockFile -Raw | ConvertFrom-Json

# 2) Пакет установщика (скрипты + манифест, без бинарников вендоров).
$zip = Join-Path $work $lock.bundle_file
Get-PerplRaw -Repo $Repo -Path ("dist/" + $lock.bundle_file) -OutFile $zip
$size = (Get-Item $zip).Length
if ($lock.size_bytes -ge 0 -and $size -ne $lock.size_bytes) { throw "размер пакета не совпал: lock $($lock.size_bytes), факт $size" }
$sha = (Get-FileHash -Path $zip -Algorithm SHA256).Hash
if ($sha -ne $lock.sha256.ToUpper()) { throw "sha256 пакета не совпал: lock $($lock.sha256), факт $sha" }

# 3) Распаковка и запуск оркестратора. Журнал установки ведётся с первого шага.
$dst = Join-Path (Join-Path $Root 'releases\installer') $sha.Substring(0, 12)
if (Test-Path $dst) { Remove-Item $dst -Recurse -Force }
New-Item -ItemType Directory -Path $dst -Force | Out-Null
Expand-Archive -Path $zip -DestinationPath $dst -Force

$install = Join-Path $dst 'install-fok.ps1'
if (-not (Test-Path $install)) { throw "install-fok.ps1 не найден в пакете: $dst" }

# 4) Оркестратор. Секреты уходят дальше переменными окружения, не аргументами.
$env:PERPL_INSTALLER_DIR = $dst
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $install -Root $Root
$code = $LASTEXITCODE
Write-Host ('bootstrap: install-fok exit=' + $code)
exit $code
