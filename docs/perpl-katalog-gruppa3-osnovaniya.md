# Основание по группе 3: пятнадцать модулей под решение архитектора

Снято 23.12.2026 по живым файлам узла laptop_2. Для каждого модуля: голова файла модуля, первые значимые строки, и результат поиска ссылок на его имя вне его собственного каталога.
Поиск ссылок: обход всего C:\Perpl_onprem по текстовым расширениям, кроме каталога самого модуля и кроме state\backup, где лежат копии удалённых модулей и их манифесты, это не ссылки на использование.
Ничего не удаляется и не меняется, это только чтение.

Уточнение счёта: в прежней раскладке список этой группы был неполон, выпал engsvc. Пятнадцатый модуль это engsvc, а parse относится к группе 2. Счёт сходится: 11 + 76 + 15 = 102.

## guardcheck
Голова файла модуля, 1099 байт:
```
import os
import shutil
import subprocess
from prefect import flow
SRC = r"C:\Perpl_onprem\bin\start-opencode.cmd"
DST = r"C:\Perpl_onprem\state\backup\start-opencode.before-vault.cmd"
def sh(args):
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
```
Ссылок на имя вне каталога модуля: 4.
- catalog\perpl-g3ev\flow.py
- docs\perpl-katalog-raskladka.md
- docs\perpl-plan-dovodki-laptop2.md
- state\catalog-inventory.txt

## filehash
Голова файла модуля, 775 байт:
```
import json, os, hashlib
BASE = r"C:\Perpl_onprem"
REQ = os.path.join(BASE, "state", "filehash.json")
def say(t):
    print(t.encode("ascii","replace").decode("ascii")[:400])
def sha(p):
    h = hashlib.sha256()
    with open(p,"rb") as f:
```
Ссылок на имя вне каталога модуля: 4.
- catalog\perpl-g3ev\flow.py
- docs\perpl-katalog-raskladka.md
- state\catalog-inventory.txt
- state\rec1-report.txt

## refscan
Голова файла модуля, 1787 байт:
```
import subprocess
PS = r"""
$ErrorActionPreference='Stop'
$req = 'C:\Perpl_onprem\state\refscan.json'
if (-not (Test-Path $req)) { Write-Output 'FAIL no request'; Write-Output 'RC 3'; exit 0 }
$r = Get-Content -Path $req -Raw | ConvertFrom-Json
$pat = [string]$r.pattern
if ($pat -eq '') { Write-Output 'FAIL empty pattern'; Write-Output 'RC 3'; exit 0 }
```
Ссылок на имя вне каталога модуля: 5.
- catalog\perpl-g3ev\flow.py
- docs\perpl-katalog-raskladka.md
- docs\perpl-plan-dovodki-laptop2.md
- state\catalog-inventory.txt
- state\rec1-report.txt

## mirror
Голова файла модуля, 4414 байт:
```
import os, subprocess, time, json
BASE = r'C:\Perpl_onprem'
REP = os.path.join(BASE, 'state', 'mirror-report.json')
def say(s):
    try:
        print(str(s).encode('ascii', 'replace').decode('ascii'), flush=True)
    except Exception:
        pass
```
Ссылок на имя вне каталога модуля: 8.
- catalog\perpl-cleanprobe\flow.py
- catalog\perpl-g3ev\flow.py
- docs\perpl-katalog-raskladka.md
- installer\access.py
- state\catalog-inventory.txt
- state\rec1-report.txt
- и ещё 2

## migrate
Голова файла модуля, 4339 байт:
```
import json, os, subprocess
BASE = r"C:\Perpl_onprem"
REQ = os.path.join(BASE, "state", "migrate.json")
OPS = os.path.join(BASE, "state", "ops")
MARKER = os.path.join(BASE, "state", "migrate-abort.json")
TIMER_MINUTES = 6
SCRIPTS = {"start": (os.path.join(OPS, "limit-migrate.ps1"), "perpl-limit-migrate"),
           "rollback": (os.path.join(OPS, "bridge-rollback.ps1"), "perpl-bridge-rollback"),
```
Ссылок на имя вне каталога модуля: 32.
- catalog\perpl-cleanreh\flow.py
- catalog\perpl-diag\flow.py
- catalog\perpl-g3ev\flow.py
- catalog\perpl-limitstatus\flow.py
- catalog\perpl-migaccept\flow.py
- catalog\perpl-migwatch\flow.py
- и ещё 26

## migaccept
Голова файла модуля, 2093 байт:
```
import os
import socket
import subprocess
import time
import urllib.request
ST = r"C:\Perpl_onprem\state"
NSSM = r"C:\Perpl_onprem\tools\nssm.exe"
def run(cmd):
```
Ссылок на имя вне каталога модуля: 3.
- catalog\perpl-g3ev\flow.py
- docs\perpl-katalog-raskladka.md
- state\catalog-inventory.txt

## migwatch
Голова файла модуля, 1937 байт:
```
import json
import os
import socket
import subprocess
import time
import urllib.request
ST = r"C:\Perpl_onprem\state"
NSSM = r"C:\Perpl_onprem\tools\nssm.exe"
```
Ссылок на имя вне каталога модуля: 3.
- catalog\perpl-g3ev\flow.py
- docs\perpl-katalog-raskladka.md
- state\catalog-inventory.txt

## asdoctor
Голова файла модуля, 1638 байт:
```
"""Self-healing diagnostics for the secrets store. Prints no secret values."""
import os
import subprocess
NODE = r"C:\Perpl_onprem\releases\node\node-v22.24.0-win-x64\node.exe"
ASI = r"C:\Perpl_onprem\releases\agentsecrets-cli\node_modules\@the-17\agentsecrets\bin\agentsecrets.js"
CLIDIR = r"C:\Perpl_onprem\releases\agentsecrets-cli"
SVC = r"C:\Users\pplx_svc"
AS_BIN = SVC + r"\.agentsecrets\bin\agentsecrets.exe_3.4.0"
```
Ссылок на имя вне каталога модуля: 4.
- catalog\perpl-g3ev\flow.py
- docs\perpl-katalog-raskladka.md
- docs\perpl-plan-dovodki-laptop2.md
- state\catalog-inventory.txt

## assvc
Голова файла модуля, 1184 байт:
```
"""Maps the parent process of the secrets daemon to its Windows service. Read only."""
import subprocess
PS = r"""
foreach ($s in (Get-CimInstance Win32_Service | Where-Object { $_.ProcessId -eq 2364 -or $_.PathName -match 'nssm|prefect|perpl' })) {
  Write-Output ('SVC|' + $s.Name + '|pid=' + $s.ProcessId + '|' + $s.State + '|' + $s.StartName + '|' + $s.PathName)
}
foreach ($p in (Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -eq 2364 -or $_.ProcessId -eq 21092 -or $_.ProcessId -eq 15820 })) {
  Write-Output ('PROC|' + $p.Name + '|' + $p.ProcessId + '|ppid=' + $p.ParentProcessId + '|' + $p.CommandLine)
```
Ссылок на имя вне каталога модуля: 4.
- catalog\perpl-g3ev\flow.py
- docs\perpl-katalog-raskladka.md
- docs\perpl-plan-dovodki-laptop2.md
- state\catalog-inventory.txt

## astate
Голова файла модуля, 3284 байт:
```
import subprocess, json
PS = r"""
$ErrorActionPreference='SilentlyContinue'
Write-Output "=== A keychain exe locations"
Get-ChildItem -Path 'C:\Users\pplx_svc\.agentsecrets\bin','C:\Program Files\AgentSecrets','C:\ProgramData\AgentSecrets' -Filter 'keychain-auth*.exe' -Recurse -E
Write-Output "=== B keychain-auth status"
$exe = (Get-ChildItem -Path 'C:\Users\pplx_svc\.agentsecrets\bin' -Filter 'keychain-auth*.exe' -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1).
if ($exe) { $out = & $exe status 2>&1 | Out-String; Write-Output ("STATUS[" + $exe + "] " + $out) } else { Write-Output "STATUS no exe found" }
```
Ссылок на имя вне каталога модуля: 3.
- catalog\perpl-g3ev\flow.py
- docs\perpl-katalog-raskladka.md
- state\catalog-inventory.txt

## svcinst
Голова файла модуля, 2010 байт:
```
import subprocess
def say(s):
    try:
        print(str(s).encode('ascii', 'replace').decode('ascii'), flush=True)
    except Exception:
        pass
def run(args, timeout=120):
    try:
```
Ссылок на имя вне каталога модуля: 3.
- catalog\perpl-g3ev\flow.py
- docs\perpl-katalog-raskladka.md
- state\catalog-inventory.txt

## svclist
Голова файла модуля, 1196 байт:
```
import json, subprocess, sys
PS = (
 "$out=@(); "
 "Get-Service | Where-Object { $_.Name -like '*perpl*' -or $_.Name -like '*mcp*' -or $_.Name -like '*ngrok*' } | ForEach-Object { "
 "  $k='HKLM:\\SYSTEM\\CurrentControlSet\\Services\\'+$_.Name+'\\Parameters'; "
 "  $img=''; $par=''; "
 "  try { $img=(Get-ItemProperty -Path ('HKLM:\\SYSTEM\\CurrentControlSet\\Services\\'+$_.Name) -Name ImagePath -ErrorAction Stop).ImagePath } catch {} "
 "  try { $par=(Get-ItemProperty -Path $k -Name AppParameters -ErrorAction Stop).AppParameters } catch {} "
```
Ссылок на имя вне каталога модуля: 3.
- catalog\perpl-g3ev\flow.py
- docs\perpl-katalog-raskladka.md
- state\catalog-inventory.txt

## akca
Голова файла модуля, 1823 байт:
```
import subprocess
PS = r"""
$ErrorActionPreference='SilentlyContinue'
Write-Output ("CTX user=" + $env:USERNAME + " USERPROFILE=" + $env:USERPROFILE)
Write-Output "=== A binaries"
foreach ($p in @('C:\Perpl_onprem\bin\keychain-auth.exe','C:\Users\pplx_svc\.agentsecrets\bin\keychain-auth.exe')) {
  $i = Get-Item $p -ErrorAction SilentlyContinue
  if ($i) { Write-Output ("BIN " + $p + " | " + $i.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss') + " | ver " + $i.VersionInfo.FileVersion + " | len " + $i.Lengt
```
Ссылок на имя вне каталога модуля: 4.
- catalog\perpl-g3ev\flow.py
- docs\perpl-katalog-raskladka.md
- state\catalog-inventory.txt
- state\catdiag-report.txt

## akcfg
Голова файла модуля, 1593 байт:
```
import subprocess
PS = r"""
$ErrorActionPreference='SilentlyContinue'
Write-Output "=== A dir keychain-auth roaming"
Get-ChildItem -Path 'C:\Users\pplx_svc\AppData\Roaming\keychain-auth' -Force -Recurse -File -ErrorAction SilentlyContinue | Select-Object -First 30 | ForEach-Ob
Write-Output "=== B config content"
$c = 'C:\Users\pplx_svc\AppData\Roaming\keychain-auth\config.json'
if (Test-Path $c) { $t = Get-Content -Path $c -Raw; Write-Output ("CFGLEN " + $t.Length); Write-Output $t } else { Write-Output "CFG missing" }
```
Ссылок на имя вне каталога модуля: 3.
- catalog\perpl-g3ev\flow.py
- docs\perpl-katalog-raskladka.md
- state\catalog-inventory.txt

## engsvc
Голова файла модуля, 1630 байт:
```
import subprocess
PS = r"""$ErrorActionPreference='Continue'
$k = 'HKLM:\SYSTEM\CurrentControlSet\Services\perpl-engine\Parameters'
if (Test-Path $k) {
  $p = Get-ItemProperty -Path $k
  foreach ($n in 'Application','AppParameters','AppDirectory','AppEnvironmentExtra','AppStdout','AppStderr') {
    $v = $p.$n
    if ($null -eq $v) { Write-Output ('REG ' + $n + ' <none>') } else { Write-Output ('REG ' + $n + ' = ' + ('' + $v)) }
```
Ссылок на имя вне каталога модуля: 2.
- catalog\perpl-g3ev\flow.py
- state\catalog-inventory.txt

