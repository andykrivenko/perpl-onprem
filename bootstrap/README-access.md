# Perpl_onprem — временный доступ к laptop_2 (bootstrap-access)

Временный SSH/SFTP-канал с H2 на чистую Windows x64 (PowerShell 5.1) для передачи
собранного пакета и исполнения согласованных команд без административных прав.

**Проверено живой установкой 2026-12-19:** туннель работает, `ssh whoami` с H2
вернул `laptop_02\perpl_svc_access`; отпечаток host key сверен
(`SHA256:j6DNdgbiv1zMi8PDxVWRon3KArhA2egygZxLE0Tisaw`). Отчёт —
`reports\laptop2-tunnel-verification.md`.

## Режимы

- по умолчанию — **диагностика** (только чтение, без изменений);
- `-Apply` — применение (требует повышенной PowerShell; повышение прав — отдельный
  локальный этап, не выполняется автоматически);
- `-Disable` — идемпотентное отключение: удаляются только артефакты, созданные этим
  инструментом, с отчётом о неполной очистке;
- `-SelfTest` — внутрипроцессные проверки веток fail-closed/lifetime/cleanup/teardown-task
  (без изменений системы), exit 0/1.

## Проверенный порядок первого доступа (новая машина)

1. **Должно быть установлено заранее:**
   - OpenSSH Server (`Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0`),
     служба `sshd` — Stopped/Manual (скрипт сам сгенерирует host-ключи и нормализует права);
   - **standalone** ngrok.exe в PATH (не сборка Microsoft Store/MSIX — см. раздел «ngrok (TCP)»)
     и действующий authtoken под рукой (при `-WithNgrok` токен вводится
     скрытым вводом и пишется во временный конфиг; `ngrok config add-authtoken` не обязателен).
2. Получить от H2: `Perpl_access-<ver>.zip` + `SHA256SUMS.access` + публичный ключ
   `laptop2-access-20261219.pub`. Перед распаковкой сверить SHA-256 архива со значением
   в `SHA256SUMS.access`:
   `(Get-FileHash .\Perpl_access-<ver>.zip -Algorithm SHA256).Hash`
   — хеш должен совпасть, затем распаковать.
3. На ноутбуке (повышенная PowerShell):
   `bootstrap-access.ps1 -Root C:\Perpl_onprem -Apply -InstallPublicKey <путь к .pub> -WithNgrok -LifetimeMinutes 60 -Yes`.
4. Apply печатает ровно три строки: `NGROK_ENDPOINT=<host:port>`,
   `HOST_KEY_FINGERPRINT=<SHA256:…>`, `HOSTNAME=<…>` — передать их на H2 **отдельным
   доверенным каналом**.
5. На H2 сверить туннель (см. «Проверка со стороны сервера»): `ssh-keyscan` → сравнение
   отпечатка → `ssh … whoami` (ожидается `<hostname>\perpl_svc_access`).
6. Прекращение — автоматически по Scheduled Task в `expiry`, либо `-Disable`.

## Причины реальных отказов (пойманы при живой установке)

1. **Права приватных ключей хоста.** `ssh-keygen -A` под админской учёткой оставляет ACE
   пользователя (например `Laptop_2:(M)`); sshd под LocalSystem отвергает ключ
   («permissions … are too open», затем «no hostkeys available», служба падает 1067).
   Нужны права **только SYSTEM + Administrators** на `ssh_host_*_key`. Скрипт нормализует
   их через `icacls /inheritance:r /grant *S-1-5-18:(F) /grant *S-1-5-32-544:(F)`
   (SID-форма, локализация-безопасно) и проверяет отсутствие посторонних ACE.
2. **`--web-addr` не существует** в ngrok 3.x («unknown flag: --web-addr», exit 1 до создания
   лога). Адрес локального веб-API задаётся в конфиге: `web_addr: 127.0.0.1:<port>`
   (в секции `agent:`), и опрос `api/tunnels` идёт по этому же порту.
3. **`AuthorizedKeysFile` для новой учётки без профиля.** У только что созданной локальной
   учётки нет зарегистрированного профиля — домашняя папка резолвится в `C:\Windows`, и
   sshd ищет authorized_keys не там. Нужен абсолютный путь в управляемом блоке:
   `AuthorizedKeysFile C:/Users/<Account>/.ssh/authorized_keys`.
4. **NativeCommandError в PS 5.1.** При `$ErrorActionPreference='Stop'` вывод native-команды
   в stderr (даже с `2>$null`) становится terminating error. Все native-вызовы (`sshd -t`,
   `ssh-keygen`, `icacls`, `takeown`) обёрнуты в `Invoke-Native` (временный
   `$ErrorActionPreference='Continue'` + `*> $null`).

5. **«Отказано в доступе» при записи `authorized_keys`.** Папка профиля `C:\Users\<Account>`
   и `.ssh` остаются от прошлой неудачной попытки с урезанными правами (без Administrators),
   поэтому повышенный процесс не может записать `authorized_keys`. Лечение: `takeown /f … /r /d Y`
   + `icacls … /reset /t /c`, удалить `.ssh` (и учётку, если создана нами), затем повторить.

Также: `New-LocalUser` требует пару `-Password` + `-PasswordNeverExpires` (не `-NoPassword`).

## Инварианты безопасности (не ослабляются)

- SSH только на loopback `127.0.0.1` на отдельном порту (по умолчанию 2222); **правило
  firewall не добавляется**.
- `PasswordAuthentication no`, `PubkeyAuthentication yes`, `AllowUsers <учётка>`,
  `DenyGroups administrators`, `AllowTcpForwarding no`, `AllowAgentForwarding no`.
- Существующая **активная** настройка SSH не перезаписывается (fail-closed); свежая
  остановленная установка не считается чужой.
- `StrictHostKeyChecking=no` нигде не используется.
- Ограниченное время жизни: Scheduled Task (SYSTEM, переживает окно/перезагрузку) запускает
  `-Disable` в `expiry`; teardown останавливает sshd (рвёт активные сессии).

## Учётка и ключ

- Отдельная **неадминистративная** локальная учётка `perpl_svc_access` (не в `Administrators`),
  со случайным паролем (никогда не сохраняется/не печатается).
- Авторизация только выделенным публичным ключом (`dist\laptop2-access-20261219.pub`);
  закрытая часть — только `state\laptop2-access-20261219\` (узкий ACL, не в пакете).

## ngrok (TCP)

- TCP доступен на Free со случайным адресом + верификация карты (не платный тариф);
  зарезервированный адрес — платно.
- authtoken вводится только защищённо (`Read-Host -AsSecureString`), временный конфиг с
  узким ACL удаляется при teardown; бинарь не скачивается как «последняя версия» по короткому URL.

### Какой ngrok нужен — только standalone-бинарь

Нужен обычный standalone `ngrok.exe` из официального ZIP-архива (например
`ngrok-v3-windows-amd64.zip`), распакованный в каталог, добавленный в PATH, так чтобы
команда `ngrok` резолвилась именно в этот бинарь, а не в app alias магазина.

**Сборка из Microsoft Store (MSIX) не годится.** Она ставится как упакованное приложение
(версия вида `3.39.11-msix-stable`), и Windows приостанавливает/закрывает упакованные
приложения в фоне — туннель молча умирает через несколько минут без ошибок, хотя `ngrok
version` и первый запуск выглядят рабочими.

### Проверка сборки (fail-closed)

`bootstrap-access.ps1 -Apply -WithNgrok` до каких-либо изменений определяет сборку ngrok
по строке `ngrok version` и по пути, на который резолвится `ngrok`:

- если в версии есть суффикс `-msix-` ИЛИ путь лежит под `...\WindowsApps` (app alias
  магазина) — скрипт отказывается работать (`exit 9`) с сообщением «ngrok MSIX (Microsoft
  Store) build detected…», ничего не меняя;
- если `ngrok` не найден — шаг ngrok пропускается с предупреждением (sshd продолжает работать);
- иначе (standalone) — туннель запускается.

### Запуск, отвязанный от консоли, и автоперезапуск

ngrok запускается не из окна PowerShell, а через отдельный watchdog-процесс
(`state\access\ngrok-watchdog.ps1`), запускаемый отвязанно (`Start-Process powershell.exe
… -WindowStyle Hidden`): он переживает закрытие сеанса PowerShell и при падении ngrok
перезапускает его через 2 секунды. Остановка — через файл-маркер `ngrok-stop.marker`,
который создаёт teardown; watchdog останавливается, и ngrok больше не перезапускается.

### Логи

Логи пишутся в читаемое место в каталоге состояния (`state\access\`):

- `ngrok-watchdog.log` — события watchdog (старт с pid, код выхода, перезапуск);
- `ngrok-<guid>.log` — собственный лог ngrok.

При teardown оба удаляются.

## Проверка со стороны сервера (по отпечатку)

С H2 (`server\connect-laptop2.ps1` или поток `perpl-tunnel-verify`):
```
ssh-keyscan -T 5 -t ed25519 -p <port> <ngrok host>          # получить host key
ssh-keygen -lf <key>                                        # отпечаток SHA256:…
ssh -i <закрытый ключ> -p <port> -o StrictHostKeyChecking=yes -o IdentitiesOnly=yes -o BatchMode=yes perpl_svc_access@<ngrok host> whoami
```
Отпечаток сверяется с переданным по доверенному каналу **до** подключения; при
несовпадении — остановка. `StrictHostKeyChecking=no` не используется.

## Передача пакета по каналу доступа

После сверки отпечатка, с H2 перенести основной пакет на ноутбук (целевая папка
`C:\Perpl_transfer\`):

```
scp -i C:\PPLX_STACK\project\installer-lab\state\laptop2-access-20261219\perpl_laptop2_ed25519 `
    -P <port> `
    -o "UserKnownHostsFile=C:\PPLX_STACK\project\installer-lab\state\known_hosts_laptop2" `
    -o "StrictHostKeyChecking=yes" `
    C:\PPLX_STACK\project\installer-lab\dist\Perpl_onprem-0.2.0.zip `
    perpl_svc_access@<ngrok host>:C:/Perpl_transfer/
```

или через sftp:

```
sftp -i <key> -P <port> -o "UserKnownHostsFile=<known_hosts>" -o "StrictHostKeyChecking=yes" perpl_svc_access@<ngrok host>
put C:\PPLX_STACK\project\installer-lab\dist\Perpl_onprem-0.2.0.zip C:/Perpl_transfer/
```

`<ngrok host>` и `<port>` берутся из строки `NGROK_ENDPOINT`, переданной с ноутбука
доверенным каналом.

## Что проверено

Живой установкой 2026-12-19: туннель ngrok TCP, host key по отпечатку, вход по ключу
(`whoami` → `laptop_02\perpl_svc_access`). Синтетически на H2: 83 unit-теста, PowerShell
AST всех скриптов, `-SelfTest`, структурные инварианты, сборка ZIP.
