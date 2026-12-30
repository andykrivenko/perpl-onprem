# Секреты живого окна FOK: инвентаризация по коду установщика

Версия 1.1.0. Дата 2026-12-30. Владелец: архитектор стека.

Назначение: перечислить по коду установщика все секреты, без которых живая установка на FOK не идёт или идёт с потерей: имя, источник, где живёт, когда нужно в окне, что будет без него и как вносится. Отдельно разобраны три вопроса архитектора: нужен ли `GITHUB_TOKEN_DEV` после публикации репозитория, кто ставит Bearer моста на FOK, и можно ли зарезервировать TCP-адрес ngrok через API вместо кабинета. Документ описательный: кода не меняет, на площадке ничего не выполняет, ни одной находки не закрывает.

Источник — чтение HEAD 30.12.2026: `installer/fok/bootstrap-fok.ps1`, `installer/fok/install-fok.ps1`, `installer/fok/common.psm1`, модули `installer/fok/modules/01-accounts.ps1`, `06-agentsecrets.ps1`, `07-secrets.ps1`, `08-prefect.ps1`, `09-engine.ps1`, `09-bridge.ps1`, `11-tunnel.ps1`, `installer/secrets.py`, `config/example.json`, `config/schema.json`, `tools/start-ngrok-fok.ps1`. Где поведение следует из кода, назван файл и строка.

## 1. Где живут секреты и одно правило

Три носителя, их нельзя путать.

Хранилище узла: `state\secrets\<ИМЯ>.bin`, содержимое `base64(DPAPI CurrentUser)` без дополнительной энтропии. Так пишут модуль 07 и `installer/secrets.py`, читают модули 06, 07, 08, 09 и 11 функцией `Read-PerplSecretValue`. Ключ DPAPI привязан к учётке Windows, поэтому вносить секрет надо под той же учёткой, из-под которой идёт установка; блоб, записанный другой учёткой, не читается, и проверка говорит об этом отдельным сообщением (`installer/fok/common.psm1`, `Assert-PerplSecretReadable`).

Окружение процесса установки: значения приходят переменными в сессию, из которой запускается `bootstrap-fok.ps1`, и в файлы не пишутся. Так приходят `GITHUB_TOKEN_DEV`, `DEEPSEEK_API_KEY`, `NGROK_AUTHTOKEN` (`installer/fok/bootstrap-fok.ps1`, шапка и строка 24).

Окружение служб через nssm: модуль 07 и модуль 11 кладут значения в параметры конкретной службы. В машинное окружение узла секреты не пишутся (решение владельца 30.12.2026, комментарий в `installer/fok/modules/11-tunnel.ps1`). Исключение — строки авторизации Prefect и метки вида `vault:ИМЯ`, которые разворачиваются в окружение службы при её создании.

Правило одно: значение не печатается и в переписку не попадает. В отчётах и журнале — имя, длина, отпечаток (`installer/fok/modules/07-secrets.ps1`, шапка: «Report: presence and length only»).

## 2. Секреты, которые вносит владелец

| Имя | Источник | Где живёт | Когда нужно в окне | Что без него | Как вносится |
|---|---|---|---|---|---|
| `GITHUB_TOKEN_DEV` | владелец, токен GitHub с чтением Contents | только окружение процесса bootstrap, в хранилище не попадает | шаг 2, до первого скачивания пакета | `bootstrap-fok.ps1` падает сразу: «GITHUB_TOKEN_DEV не задан в окружении» (`bootstrap-fok.ps1:24`) | строка 4.1, в том же окне PowerShell, что и bootstrap |
| `MCP_BEARER` | владелец, значение выбирает сам | хранилище узла `state\secrets\MCP_BEARER.bin`; затем значение попадает в `config\ngrok-policy.yml` с ACL «SYSTEM и администраторы полностью, `perpl_svc` чтение» | до старта установки: проверка в `install-fok.ps1` идёт до первого шага, затем значение нужно шагу 11 | отказ до начала работ: «секрет MCP_BEARER отсутствует в хранилище узла» (`install-fok.ps1`, проверка секрета моста); шаг 11 без него останавливается отдельно | строка 4.2 |
| `NGROK_AUTHTOKEN` | владелец, токен аккаунта ngrok площадки FOK | сначала окружение установки, шаг 07 кладёт в хранилище; затем окружение служб `perpl-ngrok-fok` и `perpl-ngrok-bridge` | шаг 07 (перенос в хранилище), шаг 11 (две службы туннелей) | шаг 11 останавливается: «NGROK_AUTHTOKEN не найден ни в хранилище, ни в окружении установки» (`11-tunnel.ps1:26`), шаг откатывается | строка 4.3 (в хранилище) либо 4.3а (в окружение окна bootstrap) |
| `DEEPSEEK_API_KEY` | владелец, ключ DeepSeek площадки FOK | окружение установки, затем хранилище; из хранилища — необязательная метка движка и рабочего | шаг 07, затем шаги 09 и 08 при создании служб | не отказ: имя попадает в отчёт как отсутствующее (`07-secrets.ps1`, `external_absent`), движок поднимается без ключа, приёмка 8.2 по этому пункту не краснеет | строка 4.4 (в хранилище) либо 4.4а (в окружение окна bootstrap) |
| `OPAQUE_SERVER_KEY_MATERIAL` | обычно установщик генерирует сам; владелец вносит только при переносе узла с готовыми записями | хранилище | шаг 07 | без значения модуль генерирует его вендорным бинарём `-print-keys`; отказ возможен только при неверном формате `sk:pk:oprf` | строка 4.5, только для переноса |
| `MCP_PROXY_AUTH_TOKEN`, `OPENCODE_SERVER_PASSWORD` | владелец, если нужны сценариям рабочего | хранилище | необязательные метки `perpl-worker` (`config/example.json`) | не отказ: отсутствие попадает в отчёт, рабочий поднимается без этих переменных | в окне не требуются; при нужде — та же строка 4.2 с другим именем |

Существенная деталь по двум последним строкам: `DEEPSEEK_API_KEY`, `MCP_PROXY_AUTH_TOKEN` и `OPENCODE_SERVER_PASSWORD` объявлены в конфигурации как `optional_markers` (`config/example.json`), и код при отсутствии значения пишет запись `info` и продолжает (`09-engine.ps1`, разбор меток). Жёстких секретов владельца ровно три: `GITHUB_TOKEN_DEV`, `MCP_BEARER`, `NGROK_AUTHTOKEN`.

## 3. Секреты, которые создаёт установщик

Владельца о них не спрашивают; перечислены, чтобы в окне не искать их вручную и не путать с потерянными.

| Имя | Как появляется | Где живёт | Кто использует | Что без него |
|---|---|---|---|---|
| `PREFECT_SERVER_API_AUTH_STRING` | генерируется: `admin:` и 36 hex, длина 42 | хранилище, окружение `perpl-prefect` | сервер Prefect | шаг 07 не отдаст строку, сервер не поднимется с авторизацией |
| `PREFECT_API_AUTH_STRING` | выводится из серверной строки, значение обязано совпасть | хранилище, окружение `perpl-worker` | клиенты Prefect | расхождение даёт 401 на каждом вызове, поэтому модуль останавливается и называет конфликт, а не ротирует молча |
| `PERPL_ENG_PASSWORD`, `PERPL_SVC_PASSWORD`, `PPLX_SVC_PASSWORD` | создаёт шаг 01 вместе с учётками Windows | хранилище | шаги 07, 08, 11 при создании служб от имени учёток | шаг 07 не сможет отдать пароли службам |
| `POSTGRES_PASSWORD` | генерируется 32 случайными байтами в base64; на узле с готовым `.env` Api берётся оттуда | хранилище | шаг 07 при создании роли и базы AgentSecrets Api | роль и Api не поднимутся |
| `OPAQUE_SIDECAR_TOKEN` | генерируется 32 случайными байтами в base64 | хранилище, окружение `AgentSecretsOpaque` | сайдкар OPAQUE | сайдкар не запускается |
| `OPAQUE_SERVER_KEY_MATERIAL` | вендорный бинарь `-print-keys`, формат `sk:pk:oprf` | хранилище | сайдкар OPAQUE | записи, заведённые под одним набором ключей, не аутентифицируются под другим |

## 4. Готовые строки для владельца

Строки написаны так, чтобы значение не появилось ни на экране, ни в истории команд: ввод идёт `Read-Host -AsSecureString`, на экран выводится только длина. Все строки вносят секрет под текущей учёткой Windows, поэтому выполнять их надо под той же учёткой, из-под которой пойдёт установка. Формат записи совпадает с тем, что пишут модуль 07 и `installer/secrets.py`, байт в байт: `base64(DPAPI CurrentUser)` без энтропии.

### 4.1 `GITHUB_TOKEN_DEV` в окно установки

Вносится только в текущее окно PowerShell: переменная процесса, на диск не попадает. Строку 4.1 и запуск bootstrap надо выполнять в одном и том же окне.

```
powershell -ExecutionPolicy Bypass -Command "$s = Read-Host -AsSecureString 'GITHUB_TOKEN_DEV'; $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s); $env:GITHUB_TOKEN_DEV = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($b); [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b); 'GITHUB_TOKEN_DEV: задан в этом окне, длина ' + $env:GITHUB_TOKEN_DEV.Length"
```

Проверка наличия, без значения:

```
powershell -ExecutionPolicy Bypass -Command "if ($env:GITHUB_TOKEN_DEV) { 'GITHUB_TOKEN_DEV: присутствует, длина ' + $env:GITHUB_TOKEN_DEV.Length } else { 'GITHUB_TOKEN_DEV: не задан'; exit 1 }"
```

### 4.2 `MCP_BEARER` в хранилище узла

```
powershell -ExecutionPolicy Bypass -Command "Add-Type -AssemblyName System.Security; $d = 'C:\Perpl_onprem\state\secrets'; New-Item -ItemType Directory -Path $d -Force | Out-Null; $s = Read-Host -AsSecureString 'MCP_BEARER'; $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s); $v = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($b); [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b); $blob = [Security.Cryptography.ProtectedData]::Protect([Text.Encoding]::UTF8.GetBytes($v), $null, 'CurrentUser'); [IO.File]::WriteAllText((Join-Path $d 'MCP_BEARER.bin'), [Convert]::ToBase64String($blob)); 'MCP_BEARER: записан, длина ' + $v.Length"
```

Проверка: файл на месте и расшифровывается под этой учёткой.

```
powershell -ExecutionPolicy Bypass -Command "Add-Type -AssemblyName System.Security; $p = 'C:\Perpl_onprem\state\secrets\MCP_BEARER.bin'; if (-not (Test-Path -LiteralPath $p)) { 'MCP_BEARER: файла нет'; exit 1 }; $blob = [Convert]::FromBase64String((Get-Content -LiteralPath $p -Raw).Trim()); $v = [Text.Encoding]::UTF8.GetString([Security.Cryptography.ProtectedData]::Unprotect($blob, $null, 'CurrentUser')); 'MCP_BEARER: присутствует, длина ' + $v.Length"
```

Если проверка падает на расшифровке, секрет внесён под другой учёткой Windows: повторить 4.2 под учёткой установки.

### 4.3 `NGROK_AUTHTOKEN` в хранилище узла

```
powershell -ExecutionPolicy Bypass -Command "Add-Type -AssemblyName System.Security; $d = 'C:\Perpl_onprem\state\secrets'; New-Item -ItemType Directory -Path $d -Force | Out-Null; $s = Read-Host -AsSecureString 'NGROK_AUTHTOKEN'; $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s); $v = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($b); [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b); $blob = [Security.Cryptography.ProtectedData]::Protect([Text.Encoding]::UTF8.GetBytes($v), $null, 'CurrentUser'); [IO.File]::WriteAllText((Join-Path $d 'NGROK_AUTHTOKEN.bin'), [Convert]::ToBase64String($blob)); 'NGROK_AUTHTOKEN: записан, длина ' + $v.Length"
```

Проверка — та же, что 4.2, с именем `NGROK_AUTHTOKEN`:

```
powershell -ExecutionPolicy Bypass -Command "Add-Type -AssemblyName System.Security; $p = 'C:\Perpl_onprem\state\secrets\NGROK_AUTHTOKEN.bin'; if (-not (Test-Path -LiteralPath $p)) { 'NGROK_AUTHTOKEN: файла нет'; exit 1 }; $blob = [Convert]::FromBase64String((Get-Content -LiteralPath $p -Raw).Trim()); $v = [Text.Encoding]::UTF8.GetString([Security.Cryptography.ProtectedData]::Unprotect($blob, $null, 'CurrentUser')); 'NGROK_AUTHTOKEN: присутствует, длина ' + $v.Length"
```

### 4.3а `NGROK_AUTHTOKEN` в окружение окна установки

Если секрет решено не класть в хранилище заранее, он приходит переменной в то же окно, что и bootstrap. Значение живёт до закрытия окна.

```
powershell -ExecutionPolicy Bypass -Command "$s = Read-Host -AsSecureString 'NGROK_AUTHTOKEN'; $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s); $env:NGROK_AUTHTOKEN = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($b); [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b); 'NGROK_AUTHTOKEN: задан в этом окне, длина ' + $env:NGROK_AUTHTOKEN.Length"
```

### 4.4 `DEEPSEEK_API_KEY` в хранилище узла

Строка отличается от 4.3 только именем; проверка — по образцу 4.3.

```
powershell -ExecutionPolicy Bypass -Command "Add-Type -AssemblyName System.Security; $d = 'C:\Perpl_onprem\state\secrets'; New-Item -ItemType Directory -Path $d -Force | Out-Null; $s = Read-Host -AsSecureString 'DEEPSEEK_API_KEY'; $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s); $v = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($b); [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b); $blob = [Security.Cryptography.ProtectedData]::Protect([Text.Encoding]::UTF8.GetBytes($v), $null, 'CurrentUser'); [IO.File]::WriteAllText((Join-Path $d 'DEEPSEEK_API_KEY.bin'), [Convert]::ToBase64String($blob)); 'DEEPSEEK_API_KEY: записан, длина ' + $v.Length"
```

```
powershell -ExecutionPolicy Bypass -Command "Add-Type -AssemblyName System.Security; $p = 'C:\Perpl_onprem\state\secrets\DEEPSEEK_API_KEY.bin'; if (-not (Test-Path -LiteralPath $p)) { 'DEEPSEEK_API_KEY: файла нет'; exit 1 }; $blob = [Convert]::FromBase64String((Get-Content -LiteralPath $p -Raw).Trim()); $v = [Text.Encoding]::UTF8.GetString([Security.Cryptography.ProtectedData]::Unprotect($blob, $null, 'CurrentUser')); 'DEEPSEEK_API_KEY: присутствует, длина ' + $v.Length"
```

### 4.4а `DEEPSEEK_API_KEY` в окружение окна установки

```
powershell -ExecutionPolicy Bypass -Command "$s = Read-Host -AsSecureString 'DEEPSEEK_API_KEY'; $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s); $env:DEEPSEEK_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($b); [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b); 'DEEPSEEK_API_KEY: задан в этом окне, длина ' + $env:DEEPSEEK_API_KEY.Length"
```

### 4.5 `OPAQUE_SERVER_KEY_MATERIAL` при переносе узла

Нужен только когда записи OPAQUE заведены на прежнем узле и должны работать на новом: значение в формате `sk:pk:oprf` берётся у прежнего узла. Строка та же, что 4.2, с именем `OPAQUE_SERVER_KEY_MATERIAL`; проверка — по образцу 4.3. В обычной установке строку не выполнять: модуль 07 сгенерирует значение сам.

### 4.6 Почему в хранилище, а не только в окружение

По коду оба пути ведут к одному результату, разница в устойчивости. Модуль 07 читает `DEEPSEEK_API_KEY` и `NGROK_AUTHTOKEN` из окружения процесса и кладёт в хранилище; при пустом окружении он пишет имя в отчёт как отсутствующее и не останавливается (`07-secrets.ps1`, блок внешних секретов). Шаг 11 берёт `NGROK_AUTHTOKEN` сначала из хранилища и только потом из окружения (`11-tunnel.ps1:23-26`). Значит значение, заранее лежащее в хранилище, работает и после закрытия окна, и при повторном прогоне, а значение из окружения живёт до закрытия окна. Для живого окна предпочтителен путь 4.2–4.4; путь через окружение (4.1, 4.3а, 4.4а) остаётся для случая, когда секрет нельзя писать на диск заранее.

## 5. `GITHUB_TOKEN_DEV` после публикации репозитория

Что делает код. `bootstrap-fok.ps1` требует переменную до первого сетевого запроса: `if (-not $env:GITHUB_TOKEN_DEV) { throw 'GITHUB_TOKEN_DEV не задан в окружении' }` (`bootstrap-fok.ps1:24`). Дальше он скачивает файлы пакета через `api.github.com` и добавляет заголовок `Authorization` со значением токена (`bootstrap-fok.ps1:38`). Токен нужен только на этом шаге: в установщик он не передаётся и в хранилище не попадает.

Что изменила публикация репозитория. Права на чтение публичного репозитория токен больше не даёт: содержимое читается анонимно. Но код по-прежнему требует переменную и падает без неё, поэтому «токен не нужен» верно по правам и неверно по коду. Два выхода: А — владелец выдаёт токен с правом чтения Contents, код не меняется, окно не блокируется; Б — правка загрузчика: заголовок `Authorization` добавляется только при непустой переменной, и анонимное чтение публичного репозитория становится штатным. Выбор за архитектором; в этом документе ничего не меняется. Замечание к варианту Б: анонимные запросы к `api.github.com` имеют свой предел частоты, поэтому при частых прогонах предпочтителен токен даже после публикации.

## 6. Кто ставит Bearer моста на FOK

Цепочка по коду. Владелец вносит значение в хранилище узла (строка 4.2). Установщик до первого шага проверяет, что секрет есть и читается под учёткой установки, и без него не начинает работу (`install-fok.ps1`, проверка секрета моста: «секрет MCP_BEARER отсутствует в хранилище узла…»). Шаг 11 читает значение из хранилища, подставляет его в шаблон `tools\ngrok-bridge-policy.yml.template` вместо метки `{{BRIDGE_TOKEN}}`, пишет готовый `config\ngrok-policy.yml` и ставит на него ACL: SYSTEM и администраторы полностью, `perpl_svc` чтение (`11-tunnel.ps1`, блок политики моста). Служба `perpl-ngrok-bridge` стартует с этой политикой, и запрос без корректного Bearer отбивается на краю ngrok, а не в приложении. Пустое значение или значение с кавычкой либо переводом строки останавливают шаг: политика без секрета пропускала бы запросы без Bearer.

Находка, которую надо назвать прямо. Сообщение проверки советует «внесите его до установки через `installer/secrets.py`». Такая команда теперь есть: в конце `installer/secrets.py` стоит точка входа `if __name__ == "__main__": raise SystemExit(main())`, а запуск `python installer\secrets.py MCP_BEARER` спрашивает значение с двойным вводом и кладёт его в `state\secrets` тем же DPAPI-форматом, что пишут модуль 07 и прежние функции модуля; на экран выводятся только имя, длина и отпечаток SHA-256, значение не печатается. Вне Windows модуль отказывает с кодом возврата 3 и ничего не пишет: хранилище узла рассчитано на DPAPI текущей учётной записи Windows. Строка 4.2 остаётся вторым путём: формат файла совпадает с тем, что пишут модуль 07 и `installer/secrets.py`, поэтому проверка и шаг 11 читают его одинаково.

## 7. Резервирование TCP-адреса ngrok: API или кабинет

Что даёт ngrok. Адрес резервируется двумя путями: в кабинете на странице TCP Addresses либо запросом `POST https://api.ngrok.com/reserved_addrs` с заголовком `Authorization: Bearer <ключ API>` и `Ngrok-Version: 2`, телом `{"description": "...", "region": "..."}`; в ответе поле `addr` вида `1.tcp.ngrok.io:12345` ([Create reserved address](https://ngrok.com/docs/api-reference/reservedaddrs/create), [TCP Addresses](https://ngrok.com/docs/gateway/domains/tcp-addresses)). Имя и порт выдаёт ngrok, выбрать свои нельзя ([ngrok CLI, reserved-addrs](https://ngrok.com/docs/gateway/agent/cli-api)). Для записи нужна область прав `tcp-addrs:write`, а сами зарезервированные TCP-адреса доступны на платном тарифе pay-as-you-go ([Secure Remote Access with ngrok](https://ngrok.com/docs/gateway/device-gateway/remote-access), [Configure Secure Access to Remote IoT Devices](https://ngrok.com/docs/gateway/device-gateway/agent)).

Вывод по API. API полностью заменяет кабинет, и строка 7.1 делает то же, что кнопка. Но нужен именно ключ API аккаунта ngrok с областью `tcp-addrs:write`, а не authtoken агента, которым живёт туннель: это разные учётные данные. Плюс нужен платный тариф.

Ограничение по коду, без которого резервирование бесполезно. Служба управления запускает `ngrok tcp 5985` без указания адреса (`tools/start-ngrok-fok.ps1`), а внешний адрес шаг 11 снимает из локального API на порту 4040 и пишет в `state\ops` (`11-tunnel.ps1`, ожидание туннеля). Комментарий модуля фиксирует решение владельца: бесплатный тариф, адрес меняется после перезапуска, адреса переснимаются. Значит зарезервированный адрес сам по себе стек к нему не привяжет: обёртку службы надо менять на запуск с зарезервированным адресом, и это правка кода, а не действие окна. Пока такой правки нет, резервирование — отдельный шаг владельца с отдельным решением, и на живое окно он не влияет.

Строка 7.1 — резервирование адреса через API, значение ключа не печатается:

```
powershell -ExecutionPolicy Bypass -Command "$s = Read-Host -AsSecureString 'NGROK_API_KEY'; $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s); $k = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($b); [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b); $h = @{ Authorization = 'Bearer ' + $k; 'Ngrok-Version' = '2' }; $body = @{ description = 'perpl-fok-winrm'; region = 'eu' } | ConvertTo-Json; $r = Invoke-RestMethod -Method Post -Uri 'https://api.ngrok.com/reserved_addrs' -Headers $h -ContentType 'application/json' -Body $body; 'reserved: ' + $r.addr"
```

Проверка — список зарезервированных адресов, без значений ключа:

```
powershell -ExecutionPolicy Bypass -Command "$s = Read-Host -AsSecureString 'NGROK_API_KEY'; $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s); $k = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($b); [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b); $h = @{ Authorization = 'Bearer ' + $k; 'Ngrok-Version' = '2' }; $r = Invoke-RestMethod -Method Get -Uri 'https://api.ngrok.com/reserved_addrs' -Headers $h; $r.reserved_addrs | ForEach-Object { $_.addr + '  ' + $_.description }"
```

Регион в строке 7.1 стоит `eu` как ближайший к площадке по умолчанию; допустимые значения перечислены в справке ngrok, и владелец вправе назвать другой.

## 8. Что этим не доказано

Строки раздела 4 и 7.1 на FOK не выполнялись: окно ещё не начато, живого прогона не было. Проверены они чтением кода и формата хранилища, а не запуском на Windows; первая живая проверка — при исполнении окна, и она же подтвердит, что формат совпал. Откат для них не нужен: запись одного файла в `state\secrets` заменяется повторной записью, переменные окружения живут до закрытия окна.

Выбор между А и Б по `GITHUB_TOKEN_DEV` (раздел 5) и решение о правке обёртки туннеля под зарезервированный адрес (раздел 7) остаются за архитектором: в этом документе варианты названы, ни один не выбран.

Длины и отпечатки значений не приводятся: на FOK они ещё не внесены, а придуманные числа хуже отсутствующих.
