# Матрица зависимостей критичных служб стека Perpl_onprem

Версия 1.5.1. Дата 2026-12-29. Владелец: архитектор стека.

Назначение: описать, из чего состоит критичная инфраструктура узла laptop_2, в каком порядке она поднимается, по какому признаку считается живой и как её поднимать автоматически по образцу сторожа движка. Документ описательный: службы, задачи и конфигурация туннеля не менялись.

## 1. Живой снимок служб

Снимок получен запросом к службам Windows 29.12.2026. Формат строки: имя | состояние | тип запуска | учётная запись | как запущена.

- perpl-engine | Running | Auto | .\perpl_eng | nssm.exe
- perpl-bridge | Running | Auto | .\perpl_svc | nssm.exe
- perpl-limit | Running | Auto | LocalSystem | nssm.exe
- perpl-prefect | Running | Auto | LocalSystem | nssm.exe
- perpl-worker | Running | Auto | LocalSystem | nssm.exe
- perpl-runner | Running | Auto | LocalSystem | nssm.exe
- ngrok | Running | Auto | LocalSystem | ngrok.exe service run --config state\ngrok-service.yml
- AgentSecretsPostgres | Running | Auto | .\pplx_svc | pg_ctl.exe runservice с каталогом state\pgsql-data
- AgentSecretsAPI | Running | Auto | .\pplx_svc | nssm.exe
- AgentSecretsOpaque | Running | Auto | .\pplx_svc | nssm.exe
- AgentSecretsWebInput | Running | Auto | LocalSystem | nssm.exe
- AgentSecretsKeychain | Running | Auto | LocalSystem | nssm.exe

Все двенадцать служб в состоянии Running с типом запуска Auto. Это значит, что после перезагрузки узел поднимает их сам, но порядок подъёма задан только службами Windows, а не нашими правилами.


## 1а. Служба и её процесс

Замер 24.12.2026. Две службы из снимка 29.12 — AgentSecretsWebInput и perpl-runner — в этот замер не входят. Формат: служба | процесс службы | что видно по портам и дочерним процессам.

- perpl-engine | pid 15048 | порт 4096 держит процесс opencode, дочерний к службе
- perpl-bridge | pid 1648 | дочерний процесс не сопоставлен
- perpl-limit | pid 13876 | дочерний процесс не сопоставлен
- perpl-prefect | pid 13888 | дочерние python с командой prefect server start, порт 4200 держит один из них
- perpl-worker | pid 6540 | дочерние python с командой prefect worker start
- ngrok | pid 5376 | процесс ngrok, порт 4040 его
- AgentSecretsPostgres | pid 19736 | pg_ctl, дочерний postgres pid 2924 со своими рабочими процессами
- AgentSecretsAPI | pid 11000 | дочерний процесс не сопоставлен
- AgentSecretsOpaque | pid 17800 | дочерний процесс не сопоставлен
- AgentSecretsKeychain | pid 2364 | дочерний процесс не сопоставлен

Важно для сторожей: службы запущены через nssm, поэтому номер процесса службы и номер процесса, который держит порт, различаются. Сторож должен судить о здоровье по признаку жизни на порту или канале, а перезапускать службу по имени.

## 1б. Сверка дочерних процессов со службами

- perpl-bridge: служба nssm 1648, далее cmd.exe 4040, далее mcp-proxy.exe 5184.
- perpl-limit: служба nssm 13876, далее node.exe 6168, он слушает 8099.
- perpl-engine: служба nssm 15048, далее cmd.exe 760, далее node.exe 12616.
- ngrok: ngrok.exe 5376, дочерних процессов нет.
- AgentSecretsAPI: python.exe 17268, дочерних процессов нет.
- Замер 24.12.2026 по дереву процессов Windows, поле ParentProcessId.

## 1в. Две службы, которых не было в снимке 24.12

Замер 29.12.2026, значения из конфигурации службы Windows: ветка Parameters, ключи Application, AppParameters, AppDirectory.

- AgentSecretsWebInput: Application C:/Perpl_onprem/releases/prefect-venv/Scripts/python.exe, AppParameters "C:\Perpl_onprem\catalog\agentsecrets-webinput\flow.py" serve, AppDirectory C:\Perpl_onprem\catalog\agentsecrets-webinput.
- perpl-runner: Application C:\Perpl_onprem\releases\node\node-v22.24.0-win-x64\node.exe, AppParameters C:\Perpl_onprem\state\runner\runner.js, AppDirectory C:\Perpl_onprem\state\runner.

Что именно делают эти две службы, по живым данным не установлено, а в документах стека их назначение не описано: в профиле узла по ним зафиксированы только имя, учётная запись и автозапуск. Признак жизни и зависимости для них не определены.

## 2. Порядок подъёма по смыслу зависимостей

Порядок выведен из ролей служб. Замер 29.12.2026 по свойству ServicesDependedOn: жёсткая зависимость прописана только у AgentSecretsPostgres — RPCSS, у остальных одиннадцати служб список зависимостей пуст. Значит, порядок подъёма нашими правилами в службах не задан.

1. AgentSecretsPostgres: хранилище данных, без него остальные части хранилища бесполезны.
2. AgentSecretsAPI и AgentSecretsOpaque: прикладная часть хранилища поверх базы.
3. AgentSecretsKeychain: выдача ключей по именованному каналу, нужна движку и мосту.
4. perpl-engine: движок, читает ключ из хранилища при старте.
5. perpl-bridge и perpl-limit: мост и ограничитель запросов.
6. perpl-prefect и perpl-worker: расписания и работник заданий.
7. ngrok: внешний вход, поднимается последним, чтобы не публиковать неготовый узел.

Место в этом порядке для AgentSecretsWebInput и perpl-runner не определено: назначение этих двух служб в документах стека не описано, см. раздел 1в.

## 3. Признак жизни

- Движок: ответ HTTP на порту 4096. Живыми считаются коды 200, 401, 403, 405, порог три отказа подряд (параметр probe в baseline).
- Prefect: ответ по адресу http://127.0.0.1:4200/api (параметр network.prefect_api_url).
- Ограничитель: слушает порт 8099 (параметр limitguard.listen_port), вышестоящий порт 8100.
- Мост и ограничитель: замер 24.12.2026 показал по одному слушателю на порт: 8099 держит процесс node, 8100 держит процесс python. Значит, записи baseline про 8099 и 8100 описывают одну цепочку, а не две службы на одном порте. Какой именно службе принадлежит каждый процесс, не сопоставлено: для сторожей это надо добавить отдельно.
- Туннель: локальный веб-адрес 127.0.0.1:4040 (параметр network.ngrok_web_addr).
- Хранилище ключей: именованный канал \\.\pipe\keychain-auth. Признак исправности — проверка допуска возвращает длину ключа больше нуля; пустая длина означает отказ.
- Хранилище данных: состояние Running у AgentSecretsPostgres и ответ прикладной части хранилища.

## 4. Автоподъём, который есть сейчас

- Движок: задача \perpl-watchdog-engine, период 2 минуты, льготное время на запуск 5 минут, защита от повторов 3 минуты, журнал logs\watchdog-engine.log. Живые тики 10:28:18 и 10:30:19 с записью CHECK state=ok.
- Снимок планировщика 29.12.2026 по образцу имени сторожа дал десять задач: perpl-watchdog без суффикса службы в состоянии Ready и девять задач по именам служб — perpl-watchdog-api Running, perpl-watchdog-bridge Running, perpl-watchdog-engine Running, perpl-watchdog-keychain Ready, perpl-watchdog-ngrok Running, perpl-watchdog-opaque Running, perpl-watchdog-pgsql Ready, perpl-watchdog-prefect Ready, perpl-watchdog-worker Ready. Состояния приведены как есть на момент снимка. Какая служба стоит за задачей perpl-watchdog без суффикса, по имени не определяется.
- Значит, утверждение прежней версии «остальные девять служб автоподъёма не имеют» живым снимком не подтверждается: задачи-сторожа по именам служб есть для девяти служб из двенадцати. По имени задачи perpl-watchdog-pgsql соответствует службе AgentSecretsPostgres, это сопоставление по имени, а не по содержимому задачи.
- Журналы сторожей в state\ops есть по девяти именам служб: AgentSecretsAPI, AgentSecretsKeychain, AgentSecretsOpaque, AgentSecretsPostgres, perpl-bridge, perpl-engine, perpl-ngrok, perpl-prefect, perpl-worker. Свежие записи 29.12.2026 у пяти: AgentSecretsAPI 1:09:25, AgentSecretsKeychain 1:10:47, perpl-bridge 1:11:13, perpl-engine 1:11:07, perpl-ngrok 1:11:15. Последние записи остальных: AgentSecretsOpaque 27.12.2026 12:21:15, AgentSecretsPostgres 25.12.2026 23:25:49, perpl-prefect 27.12.2026 12:21:04, perpl-worker 25.12.2026 23:05:36. То есть задача-сторож есть, но её записи в журнале давно не обновлялись — работает ли она, по журналу не видно.
- Для perpl-limit журнала сторожа по имени службы нет, есть отдельный limiter-watchdog.jsonl. Для perpl-runner и AgentSecretsWebInput журнала сторожа нет.
- Задачи-сторожа запускают механизм из state\ops\watchdog-service.b64 действием задачи с ключом -Command: скрипт собирается в памяти, файла .ps1 на диске нет, потому что антивирус 360 удаляет файлы сторожей (карта работ, строка L16). Источник для сторожа движка — state\ops\watchdog-engine.b64.
- В планировщике также стоят отключёнными задачи perpl-heartbeat, perpl-mcp-bridge, perpl-ngrok, perpl-opencode, perpl-prefect. Их отключённое состояние — не дефект, а следствие перевода на службы.

## 5. Что предлагается сделать (проект, не выполнено)

1. Одна задача-сторож на каждую критичную службу по образцу сторожа движка: проверка признака жизни, перезапуск через nssm после трёх отказов подряд, льготное время после старта, защита от повторов, запись в отдельный журнал.
2. Проверять в порядке зависимостей: сначала AgentSecretsPostgres, затем AgentSecretsKeychain, затем движок, затем мост и ограничитель, затем Prefect и работник, затем туннель.
3. Запретить сторожам перезапускать службы из оболочки самого движка: это уже реализовано в сторожа движка отдельным кодом отказа, правило надо перенести на новые сторожа.
4. Развести порт моста и порт ограничителя, иначе признаки жизни двух служб неразличимы.
5. Ввести общий журнал подъёмов и единый счётчик повторов, чтобы отличить разовый сбой от петли перезапусков.

## 6. Границы документа

Документ только описывает состояние и предлагает порядок. Ни одна служба, задача и настройка туннеля не изменялась. Любое изменение оформляется отдельным пакетом с копией, проверкой и откатом.

## 7. Чем подтверждается

- Снимок служб и задач: запрос к службам Windows и планировщику на узле 24.12.2026, десять служб Running Auto, список задач с состояниями.
- Снимок 29.12.2026 по службам, задачам и журналам: запрос Win32_Service по образцу имён perpl, ngrok, AgentSecrets дал двенадцать служб Running Auto с учётными записями; Get-ScheduledTask по образцу имени watchdog дал десять задач с состояниями; перечень файлов state\ops по образцу имени watchdog дал журналы и даты их последней правки. Параметры запуска двух служб из раздела 1в сняты из ветки Parameters конфигурации службы Windows. Свойство ServicesDependedOn снято тем же снимком: пустой список у одиннадцати служб, RPCSS у AgentSecretsPostgres.
- Сторож движка: журнал logs\watchdog-engine.log, записи CHECK state=ok в 10:28:18 и 10:30:19.
- Замер портов 24.12.2026: 8099 node, 8100 python, 4096 opencode, 4040 ngrok, 4200 python, 8702 python; на каждом порту ровно один слушатель.
- Порты и пороги: baseline параметров стека, версия 4 от 24.12.2026.
- Проверка допуска хранилища: прогон гейта, verdict=OK, длина ключа больше нуля.
