# Карта связей кода и документов Perpl_onprem

Артефакт принципа 17 процесса КОНТУР 2.0.0: каждый модуль продукта описан документом или честно объявлен исключением, каждый документ отнесён к продукту или к служебным. Связь доказывается машиной, а не утверждением человека; исключение — объявление пробела с причиной.

## Пересборка и проверка

Карта не правится руками: она собирается из карты модулей, реестра документов и источника связей `manifests/code-doc-links.json`.

- Пересобрать карту: `node tools/code-doc-links-cli.js --write`.
- Проверить карту: `node tools/code-doc-links-cli.js` (эта же проверка стоит воротами в CI).

## Состав

Модулей в карте модулей: 206. Со связью: 154. Без связи, под исключением: 52.

Документов в реестре: 81. Продуктовых: 51. Служебных: 30.

## Правила связей

1. Модуль без связи и без исключения — красный.
2. Исключение без причины или без категории — красный.
3. Исключение, не покрывающее ни одного модуля, — красный: карта не хранит память о прошлом.
4. Исключение, пересекающееся с явной связью, — красный: явная связь сильнее исключения.
5. Связь с несуществующим модулем или документом — красный.
6. Документ, не отнесённый ни к продукту, ни к служебным, — красный.
7. Служебный документ в доказательствах связи — красный: упоминание в журнале не описание.
8. Карта, отличающаяся от пересборки, — красный.

Связь доказывается одним из способов: полный путь модуля в тексте документа; уникальное имя файла длиннее 8 символов без расширения по границам слова; имя каталога задачи для модулей `catalog/<задача>/…`; явная запись в источнике. Явная запись сильнее автоматического сопоставления и нужна там, где правила не видят настоящего описания.

## Связи по модулям

| Модуль | Документ | Как доказана |
| --- | --- | --- |
| `bin/prefect-run.cmd` | `docs/perpl-etap8-ustanovshchik-fok.md` | уникальное имя файла |
| `bin/prefect-run.cmd` | `docs/perpl-karta-rabot.md` | уникальное имя файла |
| `bin/prefect-run.cmd` | `docs/perpl-okno-zhivogo-progona-fok.md` | уникальное имя файла |
| `bin/prefect-run.cmd` | `docs/perpl-paket-4200-auth-plan.md` | полный путь |
| `bin/prefect-run.cmd` | `docs/perpl-plan-dovodki-laptop2.md` | полный путь |
| `bin/restore-bridge-stage2.ps1` | `docs/perpl-plan-dovodki-laptop2.md` | полный путь |
| `bin/start-mcp-bridge.cmd` | `docs/perpl-dispatcher-bypass-plan.md` | полный путь |
| `bin/start-mcp-bridge.cmd` | `docs/perpl-etap7-3-plaginy.md` | полный путь |
| `bin/start-mcp-bridge.cmd` | `docs/perpl-etap8-ustanovshchik-fok.md` | полный путь |
| `bin/start-mcp-bridge.cmd` | `docs/perpl-fok-runbook.md` | полный путь |
| `bin/start-mcp-bridge.cmd` | `docs/perpl-fok-ustanovka-deystviya.md` | полный путь |
| `bin/start-mcp-bridge.cmd` | `docs/perpl-mcp-proxy-0.15.4-ocenka.md` | полный путь |
| `bin/start-mcp-bridge.cmd` | `docs/perpl-plan-dovodki-laptop2.md` | полный путь |
| `bin/start-mcp-bridge.cmd` | `docs/perpl-razbor-16-7.md` | полный путь |
| `bin/start-opencode-inner.cmd` | `docs/perpl-okno-utrennego-paketa-30-12.md` | полный путь |
| `bin/start-opencode-inner.cmd` | `docs/perpl-plan-dovodki-laptop2.md` | полный путь |
| `bin/start-opencode.cmd` | `docs/perpl-etap8-ustanovshchik-fok.md` | полный путь |
| `bin/start-opencode.cmd` | `docs/perpl-fok-runbook.md` | полный путь |
| `bin/start-opencode.cmd` | `docs/perpl-fok-ustanovka-deystviya.md` | полный путь |
| `bin/start-opencode.cmd` | `docs/perpl-katalog-gruppa3-osnovaniya.md` | полный путь |
| `bin/start-opencode.cmd` | `docs/perpl-plan-dovodki-laptop2.md` | полный путь |
| `bin/start-opencode.cmd` | `docs/perpl-razbor-16-6.md` | полный путь |
| `bin/start-prefect-schedules.cmd` | `docs/perpl-paket-4200-auth-plan.md` | полный путь |
| `bin/start-prefect-server.cmd` | `docs/perpl-karta-rabot.md` | уникальное имя файла |
| `bin/start-prefect-server.cmd` | `docs/perpl-paket-4200-auth-plan.md` | полный путь |
| `bootstrap/bootstrap-access.ps1` | `docs/perpl-katalog-raskladka.md` | уникальное имя файла |
| `catalog/agentsecrets-webinput/flow.py` | `docs/perpl-etap7-3-plaginy.md` | каталог задачи |
| `catalog/agentsecrets-webinput/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/agentsecrets-webinput/flow.py` | `docs/perpl-karta-rabot.md` | полный путь |
| `catalog/agentsecrets-webinput/flow.py` | `docs/perpl-katalog-raskladka.md` | каталог задачи |
| `catalog/agentsecrets-webinput/flow.py` | `docs/perpl-matrica-zavisimostei-sluzhb.md` | полный путь |
| `catalog/agentsecrets-webinput/flow.py` | `docs/perpl-parametry-inventarizaciya.md` | полный путь |
| `catalog/agentsecrets-webinput/flow.py` | `docs/perpl-razvorachivanie-servera.md` | каталог задачи |
| `catalog/as-cli/flow.py` | `docs/perpl-etap7-3-plaginy.md` | каталог задачи |
| `catalog/as-cli/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/as-cli/flow.py` | `docs/perpl-katalog-raskladka.md` | каталог задачи |
| `catalog/as-cli/flow.py` | `docs/perpl-parametry-inventarizaciya.md` | полный путь |
| `catalog/as-seed/flow.py` | `docs/perpl-etap7-3-plaginy.md` | каталог задачи |
| `catalog/as-seed/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/as-seed/flow.py` | `docs/perpl-katalog-raskladka.md` | каталог задачи |
| `catalog/cred-scan/README.md` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | каталог задачи |
| `catalog/cred-scan/README.md` | `docs/perpl-etap7-5-process.md` | каталог задачи |
| `catalog/cred-scan/README.md` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/cred-scan/README.md` | `docs/perpl-etap8-plan-dovodki-ustanovshchika.md` | каталог задачи |
| `catalog/cred-scan/README.md` | `docs/perpl-karta-rabot.md` | каталог задачи |
| `catalog/cred-scan/README.md` | `docs/perpl-katalog-raskladka.md` | каталог задачи |
| `catalog/cred-scan/README.md` | `docs/perpl-opis-10-propuschennyh-testov.json` | каталог задачи |
| `catalog/cred-scan/README.md` | `docs/perpl-paket-4200-auth-plan.md` | каталог задачи |
| `catalog/cred-scan/README.md` | `docs/perpl-parametry-inventarizaciya.md` | каталог задачи |
| `catalog/cred-scan/README.md` | `docs/perpl-plan-dovodki-laptop2.md` | каталог задачи |
| `catalog/cred-scan/README.md` | `docs/perpl-razbor-10-propuschennyh-testov.md` | каталог задачи |
| `catalog/cred-scan/README.md` | `docs/perpl-razbor-shag21-skener-sekretov-v-vorotah-ci.md` | каталог задачи |
| `catalog/cred-scan/README.md` | `docs/perpl-razbor-token-v-remote-url.md` | каталог задачи |
| `catalog/cred-scan/README.md` | `docs/perpl-vorota-testov-kataloga.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_ci.py` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_ci.py` | `docs/perpl-etap7-5-process.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_ci.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_ci.py` | `docs/perpl-etap8-plan-dovodki-ustanovshchika.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_ci.py` | `docs/perpl-karta-rabot.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_ci.py` | `docs/perpl-katalog-raskladka.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_ci.py` | `docs/perpl-opis-10-propuschennyh-testov.json` | каталог задачи |
| `catalog/cred-scan/cred_scan_ci.py` | `docs/perpl-paket-4200-auth-plan.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_ci.py` | `docs/perpl-parametry-inventarizaciya.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_ci.py` | `docs/perpl-plan-dovodki-laptop2.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_ci.py` | `docs/perpl-razbor-10-propuschennyh-testov.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_ci.py` | `docs/perpl-razbor-shag21-skener-sekretov-v-vorotah-ci.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_ci.py` | `docs/perpl-razbor-token-v-remote-url.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_ci.py` | `docs/perpl-vorota-testov-kataloga.md` | полный путь |
| `catalog/cred-scan/cred_scan_scanners.py` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_scanners.py` | `docs/perpl-etap7-5-process.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_scanners.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_scanners.py` | `docs/perpl-etap8-plan-dovodki-ustanovshchika.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_scanners.py` | `docs/perpl-karta-rabot.md` | полный путь |
| `catalog/cred-scan/cred_scan_scanners.py` | `docs/perpl-katalog-raskladka.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_scanners.py` | `docs/perpl-opis-10-propuschennyh-testov.json` | полный путь |
| `catalog/cred-scan/cred_scan_scanners.py` | `docs/perpl-paket-4200-auth-plan.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_scanners.py` | `docs/perpl-parametry-inventarizaciya.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_scanners.py` | `docs/perpl-plan-dovodki-laptop2.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_scanners.py` | `docs/perpl-razbor-10-propuschennyh-testov.md` | полный путь |
| `catalog/cred-scan/cred_scan_scanners.py` | `docs/perpl-razbor-shag21-skener-sekretov-v-vorotah-ci.md` | полный путь |
| `catalog/cred-scan/cred_scan_scanners.py` | `docs/perpl-razbor-token-v-remote-url.md` | каталог задачи |
| `catalog/cred-scan/cred_scan_scanners.py` | `docs/perpl-vorota-testov-kataloga.md` | полный путь |
| `catalog/cred-scan/flow.py` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | каталог задачи |
| `catalog/cred-scan/flow.py` | `docs/perpl-etap7-5-process.md` | каталог задачи |
| `catalog/cred-scan/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/cred-scan/flow.py` | `docs/perpl-etap8-plan-dovodki-ustanovshchika.md` | каталог задачи |
| `catalog/cred-scan/flow.py` | `docs/perpl-karta-rabot.md` | каталог задачи |
| `catalog/cred-scan/flow.py` | `docs/perpl-katalog-raskladka.md` | каталог задачи |
| `catalog/cred-scan/flow.py` | `docs/perpl-opis-10-propuschennyh-testov.json` | каталог задачи |
| `catalog/cred-scan/flow.py` | `docs/perpl-paket-4200-auth-plan.md` | каталог задачи |
| `catalog/cred-scan/flow.py` | `docs/perpl-parametry-inventarizaciya.md` | полный путь |
| `catalog/cred-scan/flow.py` | `docs/perpl-plan-dovodki-laptop2.md` | каталог задачи |
| `catalog/cred-scan/flow.py` | `docs/perpl-razbor-10-propuschennyh-testov.md` | каталог задачи |
| `catalog/cred-scan/flow.py` | `docs/perpl-razbor-shag21-skener-sekretov-v-vorotah-ci.md` | полный путь |
| `catalog/cred-scan/flow.py` | `docs/perpl-razbor-token-v-remote-url.md` | каталог задачи |
| `catalog/cred-scan/flow.py` | `docs/perpl-vorota-testov-kataloga.md` | каталог задачи |
| `catalog/perpl-asbackup-wire/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-asdoctor/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-asdoctor/flow.py` | `docs/perpl-plan-dovodki-laptop2.md` | каталог задачи |
| `catalog/perpl-catalogguard/flow.py` | `docs/perpl-etap7-1-pravila-na-moste.md` | полный путь |
| `catalog/perpl-catalogguard/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-db-backup/flow.py` | `docs/perpl-karta-rabot.md` | полный путь |
| `catalog/perpl-db-backup/flow.py` | `docs/perpl-model-dannyh.md` | полный путь |
| `catalog/perpl-db-backup/flow.py` | `docs/perpl-okno-zhivogo-progona-fok.md` | каталог задачи |
| `catalog/perpl-db-backup/flow.py` | `docs/perpl-paket-admin-laptop2.md` | каталог задачи |
| `catalog/perpl-db-backup/flow.py` | `docs/perpl-plan-dovodki-laptop2.md` | каталог задачи |
| `catalog/perpl-engsvc/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-filehash/flow.py` | `docs/perpl-etap7-4-dokumenty.md` | каталог задачи |
| `catalog/perpl-filehash/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-guardcheck/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-guardcheck/flow.py` | `docs/perpl-etap8-plan-dovodki-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-guardcheck/flow.py` | `docs/perpl-plan-dovodki-laptop2.md` | каталог задачи |
| `catalog/perpl-heartbeat/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-heartbeat/flow.py` | `docs/perpl-etap8-plan-dovodki-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-heartbeat/flow.py` | `docs/perpl-etap8-ustanovshchik-fok.md` | каталог задачи |
| `catalog/perpl-heartbeat/flow.py` | `docs/perpl-karta-rabot.md` | полный путь |
| `catalog/perpl-heartbeat/flow.py` | `docs/perpl-katalog-raskladka.md` | каталог задачи |
| `catalog/perpl-heartbeat/flow.py` | `docs/perpl-matrica-zavisimostei-sluzhb.md` | каталог задачи |
| `catalog/perpl-heartbeat/flow.py` | `docs/perpl-paket-4200-auth-plan.md` | каталог задачи |
| `catalog/perpl-heartbeat/flow.py` | `docs/perpl-razbor-16-7.md` | полный путь |
| `catalog/perpl-heartbeat/flow.py` | `docs/perpl-razbor-shag20-udalenie-i-perestanovka.md` | каталог задачи |
| `catalog/perpl-heartbeat/flow.py` | `docs/perpl-stend-povedencheskih-proverok-18a.md` | полный путь |
| `catalog/perpl-history-cleanup/flow.py` | `docs/perpl-karta-rabot.md` | полный путь |
| `catalog/perpl-history-cleanup/flow.py` | `docs/perpl-model-dannyh.md` | полный путь |
| `catalog/perpl-history-cleanup/flow.py` | `docs/perpl-okno-zhivogo-progona-fok.md` | каталог задачи |
| `catalog/perpl-installer/README.md` | `docs/perpl-etap7-5-process.md` | каталог задачи |
| `catalog/perpl-installer/README.md` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-installer/README.md` | `docs/perpl-etap8-plan-dovodki-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-installer/flow.py` | `docs/perpl-etap7-5-process.md` | каталог задачи |
| `catalog/perpl-installer/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-installer/flow.py` | `docs/perpl-etap8-plan-dovodki-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-installer/test_flow.py` | `docs/perpl-etap7-5-process.md` | каталог задачи |
| `catalog/perpl-installer/test_flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-installer/test_flow.py` | `docs/perpl-etap8-plan-dovodki-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-key-probe/flow.py` | `docs/perpl-etap7-3-plaginy.md` | каталог задачи |
| `catalog/perpl-key-probe/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-key-probe/flow.py` | `docs/perpl-etap8-ustanovshchik-fok.md` | каталог задачи |
| `catalog/perpl-key-probe/flow.py` | `docs/perpl-karta-rabot.md` | полный путь |
| `catalog/perpl-key-probe/flow.py` | `docs/perpl-katalog-raskladka.md` | каталог задачи |
| `catalog/perpl-key-probe/flow.py` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |
| `catalog/perpl-key-probe/flow.py` | `docs/perpl-plan-dovodki-laptop2.md` | каталог задачи |
| `catalog/perpl-limiter-watchdog/flow.py` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | полный путь |
| `catalog/perpl-limiter-watchdog/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-limiter-watchdog/flow.py` | `docs/perpl-etap8-plan-dovodki-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-limiter-watchdog/flow.py` | `docs/perpl-karta-rabot.md` | полный путь |
| `catalog/perpl-limiter-watchdog/flow.py` | `docs/perpl-katalog-raskladka.md` | каталог задачи |
| `catalog/perpl-limiter-watchdog/flow.py` | `docs/perpl-paket-4200-auth-plan.md` | каталог задачи |
| `catalog/perpl-limiter-watchdog/flow.py` | `docs/perpl-razbor-16-7.md` | полный путь |
| `catalog/perpl-limiter-watchdog/flow.py` | `docs/perpl-stend-povedencheskih-proverok-18a.md` | полный путь |
| `catalog/perpl-limitstatus/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-limitstatus/flow.py` | `docs/perpl-katalog-gruppa3-osnovaniya.md` | полный путь |
| `catalog/perpl-mirror/flow.py` | `docs/perpl-etap7-4-dokumenty.md` | каталог задачи |
| `catalog/perpl-mirror/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-mirror/flow.py` | `docs/perpl-katalog-raskladka.md` | каталог задачи |
| `catalog/perpl-mirror/flow.py` | `docs/perpl-plan-dovodki-laptop2.md` | каталог задачи |
| `catalog/perpl-params-edit/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-params-edit/flow.py` | `docs/perpl-params-safe-edit.md` | каталог задачи |
| `catalog/perpl-params-edit/flow.py` | `docs/perpl-plan-dovodki-laptop2.md` | каталог задачи |
| `catalog/perpl-params-validate/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-params-validate/flow.py` | `docs/perpl-etap8-plan-dovodki-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-params-validate/flow.py` | `docs/perpl-plan-dovodki-laptop2.md` | полный путь |
| `catalog/perpl-params-view/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-params-view/flow.py` | `docs/perpl-etap8-plan-dovodki-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-params-view/flow.py` | `docs/perpl-plan-dovodki-laptop2.md` | полный путь |
| `catalog/perpl-preflight/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-promote/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-public-probe/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-public-probe/flow.py` | `docs/perpl-etap8-plan-dovodki-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-public-probe/flow.py` | `docs/perpl-karta-rabot.md` | каталог задачи |
| `catalog/perpl-public-probe/flow.py` | `docs/perpl-katalog-raskladka.md` | каталог задачи |
| `catalog/perpl-public-probe/flow.py` | `docs/perpl-laptop2-params-baseline.json` | полный путь |
| `catalog/perpl-public-probe/flow.py` | `docs/perpl-opis-10-propuschennyh-testov.json` | каталог задачи |
| `catalog/perpl-public-probe/flow.py` | `docs/perpl-paket-4200-auth-plan.md` | каталог задачи |
| `catalog/perpl-public-probe/flow.py` | `docs/perpl-parametry-inventarizaciya.md` | полный путь |
| `catalog/perpl-public-probe/flow.py` | `docs/perpl-plan-dovodki-laptop2.md` | каталог задачи |
| `catalog/perpl-refscan/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-refscan/flow.py` | `docs/perpl-plan-dovodki-laptop2.md` | каталог задачи |
| `catalog/perpl-session/flow.py` | `docs/perpl-dispatcher-bypass-plan.md` | каталог задачи |
| `catalog/perpl-session/flow.py` | `docs/perpl-etap7-2-sessiya-i-urovni.md` | полный путь |
| `catalog/perpl-session/flow.py` | `docs/perpl-etap7-3-plaginy.md` | полный путь |
| `catalog/perpl-session/flow.py` | `docs/perpl-etap7-4-dokumenty.md` | полный путь |
| `catalog/perpl-session/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-session/flow.py` | `docs/perpl-etap8-plan-dovodki-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-session/flow.py` | `docs/perpl-karta-rabot.md` | полный путь |
| `catalog/perpl-session/flow.py` | `docs/perpl-katalog-raskladka.md` | каталог задачи |
| `catalog/perpl-session/flow.py` | `docs/perpl-okno-utrennego-paketa-30-12.md` | каталог задачи |
| `catalog/perpl-session/flow.py` | `docs/perpl-plan-dovodki-laptop2.md` | полный путь |
| `catalog/perpl-session/flow.py` | `docs/perpl-razbor-16-7.md` | полный путь |
| `catalog/perpl-session/flow.py` | `docs/perpl-stend-povedencheskih-proverok-18a.md` | полный путь |
| `catalog/perpl-staging/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-staging/flow.py` | `docs/perpl-plan-dovodki-laptop2.md` | каталог задачи |
| `catalog/perpl-svclist/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `catalog/perpl-taskset/flow.py` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | каталог задачи |
| `installer/access.py` | `docs/perpl-katalog-gruppa3-osnovaniya.md` | полный путь |
| `installer/access.py` | `docs/perpl-katalog-raskladka.md` | полный путь |
| `installer/access.py` | `docs/perpl-plan-dovodki-laptop2.md` | полный путь |
| `installer/fok/acceptance-8.2-checklist.md` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | полный путь |
| `installer/fok/acceptance-8.2-checklist.md` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |
| `installer/fok/acceptance-8.2-checklist.md` | `docs/perpl-paket-revyu-shag23.md` | полный путь |
| `installer/fok/bootstrap-fok.ps1` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | полный путь |
| `installer/fok/bootstrap-fok.ps1` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | полный путь |
| `installer/fok/bootstrap-fok.ps1` | `docs/perpl-etap8-plan-dovodki-ustanovshchika.md` | уникальное имя файла |
| `installer/fok/bootstrap-fok.ps1` | `docs/perpl-etap8-ustanovshchik-fok.md` | уникальное имя файла |
| `installer/fok/bootstrap-fok.ps1` | `docs/perpl-fok-runbook.md` | полный путь |
| `installer/fok/bootstrap-fok.ps1` | `docs/perpl-fok-sekrety-inventarizaciya.md` | полный путь |
| `installer/fok/bootstrap-fok.ps1` | `docs/perpl-fok-ustanovka-deystviya.md` | полный путь |
| `installer/fok/bootstrap-fok.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |
| `installer/fok/bootstrap-fok.ps1` | `docs/perpl-razbor-token-v-remote-url.md` | полный путь |
| `installer/fok/config-validate.ps1` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | полный путь |
| `installer/fok/config-validate.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |
| `installer/fok/config-validate.ps1` | `docs/perpl-progon-shag19-negativnye-ispytaniya.md` | уникальное имя файла |
| `installer/fok/config-validate.ps1` | `docs/perpl-progon-shag20-dva-tsikla-perestanovki.md` | уникальное имя файла |
| `installer/fok/install-fok.ps1` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | полный путь |
| `installer/fok/install-fok.ps1` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | полный путь |
| `installer/fok/install-fok.ps1` | `docs/perpl-etap8-plan-dovodki-ustanovshchika.md` | уникальное имя файла |
| `installer/fok/install-fok.ps1` | `docs/perpl-etap8-ustanovshchik-fok.md` | уникальное имя файла |
| `installer/fok/install-fok.ps1` | `docs/perpl-fok-runbook.md` | полный путь |
| `installer/fok/install-fok.ps1` | `docs/perpl-fok-sekrety-inventarizaciya.md` | полный путь |
| `installer/fok/install-fok.ps1` | `docs/perpl-fok-ustanovka-deystviya.md` | полный путь |
| `installer/fok/install-fok.ps1` | `docs/perpl-karta-rabot.md` | уникальное имя файла |
| `installer/fok/install-fok.ps1` | `docs/perpl-matrica-otkazov-ustanovshchika-fok.md` | полный путь |
| `installer/fok/install-fok.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |
| `installer/fok/install-fok.ps1` | `docs/perpl-progon-shag19-negativnye-ispytaniya.md` | уникальное имя файла |
| `installer/fok/install-fok.ps1` | `docs/perpl-progon-shag20-dva-tsikla-perestanovki.md` | уникальное имя файла |
| `installer/fok/install-fok.ps1` | `docs/perpl-razbor-shag19-negativnye-ispytaniya.md` | полный путь |
| `installer/fok/modules/00-inventory.ps1` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | уникальное имя файла |
| `installer/fok/modules/00-inventory.ps1` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | уникальное имя файла |
| `installer/fok/modules/01-accounts.ps1` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | уникальное имя файла |
| `installer/fok/modules/01-accounts.ps1` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | уникальное имя файла |
| `installer/fok/modules/01-accounts.ps1` | `docs/perpl-fok-sekrety-inventarizaciya.md` | полный путь |
| `installer/fok/modules/01-accounts.ps1` | `docs/perpl-fok-ustanovka-deystviya.md` | уникальное имя файла |
| `installer/fok/modules/01-accounts.ps1` | `docs/perpl-karta-rabot.md` | уникальное имя файла |
| `installer/fok/modules/01-accounts.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |
| `installer/fok/modules/01-accounts.ps1` | `docs/perpl-secedit-sverka-vygruzki.md` | полный путь |
| `installer/fok/modules/02-python.ps1` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | уникальное имя файла |
| `installer/fok/modules/02-python.ps1` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | уникальное имя файла |
| `installer/fok/modules/02-python.ps1` | `docs/perpl-karta-rabot.md` | уникальное имя файла |
| `installer/fok/modules/02-python.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | уникальное имя файла |
| `installer/fok/modules/02-python.ps1` | `docs/perpl-pasport-reliza.json` | полный путь |
| `installer/fok/modules/02-python.ps1` | `docs/perpl-progon-shag19-negativnye-ispytaniya.md` | уникальное имя файла |
| `installer/fok/modules/02-python.ps1` | `docs/perpl-razbor-dolg-pasporta-shag17.md` | полный путь |
| `installer/fok/modules/03-node.ps1` | `docs/perpl-pasport-reliza.json` | полный путь |
| `installer/fok/modules/04-nssm.ps1` | `docs/perpl-fok-ustanovka-deystviya.md` | явная запись |
| `installer/fok/modules/05-ngrok.ps1` | `docs/perpl-pasport-reliza.json` | полный путь |
| `installer/fok/modules/05-ngrok.ps1` | `docs/perpl-razbor-shag18-verifier-inspect.md` | полный путь |
| `installer/fok/modules/06-agentsecrets.ps1` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | уникальное имя файла |
| `installer/fok/modules/06-agentsecrets.ps1` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | уникальное имя файла |
| `installer/fok/modules/06-agentsecrets.ps1` | `docs/perpl-etap8-ustanovshchik-fok.md` | уникальное имя файла |
| `installer/fok/modules/06-agentsecrets.ps1` | `docs/perpl-fok-sekrety-inventarizaciya.md` | уникальное имя файла |
| `installer/fok/modules/06-agentsecrets.ps1` | `docs/perpl-fok-ustanovka-deystviya.md` | уникальное имя файла |
| `installer/fok/modules/06-agentsecrets.ps1` | `docs/perpl-karta-rabot.md` | уникальное имя файла |
| `installer/fok/modules/06-agentsecrets.ps1` | `docs/perpl-model-dannyh.md` | полный путь |
| `installer/fok/modules/06-agentsecrets.ps1` | `docs/perpl-pasport-reliza.json` | полный путь |
| `installer/fok/modules/06-agentsecrets.ps1` | `docs/perpl-razbor-dolg-pasporta-shag17.md` | полный путь |
| `installer/fok/modules/07-secrets.ps1` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | уникальное имя файла |
| `installer/fok/modules/07-secrets.ps1` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | уникальное имя файла |
| `installer/fok/modules/07-secrets.ps1` | `docs/perpl-etap8-ustanovshchik-fok.md` | уникальное имя файла |
| `installer/fok/modules/07-secrets.ps1` | `docs/perpl-fok-pervaya-ploshadka.md` | уникальное имя файла |
| `installer/fok/modules/07-secrets.ps1` | `docs/perpl-fok-sekrety-inventarizaciya.md` | полный путь |
| `installer/fok/modules/07-secrets.ps1` | `docs/perpl-fok-ustanovka-deystviya.md` | уникальное имя файла |
| `installer/fok/modules/07-secrets.ps1` | `docs/perpl-karta-rabot.md` | полный путь |
| `installer/fok/modules/07-secrets.ps1` | `docs/perpl-model-dannyh.md` | полный путь |
| `installer/fok/modules/07-secrets.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |
| `installer/fok/modules/08-prefect.ps1` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | уникальное имя файла |
| `installer/fok/modules/08-prefect.ps1` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | уникальное имя файла |
| `installer/fok/modules/08-prefect.ps1` | `docs/perpl-etap8-ustanovshchik-fok.md` | уникальное имя файла |
| `installer/fok/modules/08-prefect.ps1` | `docs/perpl-fok-pervaya-ploshadka.md` | уникальное имя файла |
| `installer/fok/modules/08-prefect.ps1` | `docs/perpl-fok-sekrety-inventarizaciya.md` | уникальное имя файла |
| `installer/fok/modules/08-prefect.ps1` | `docs/perpl-fok-ustanovka-deystviya.md` | уникальное имя файла |
| `installer/fok/modules/08-prefect.ps1` | `docs/perpl-karta-rabot.md` | полный путь |
| `installer/fok/modules/08-prefect.ps1` | `docs/perpl-model-dannyh.md` | полный путь |
| `installer/fok/modules/08-prefect.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |
| `installer/fok/modules/08-prefect.ps1` | `docs/perpl-pasport-reliza.json` | полный путь |
| `installer/fok/modules/08-prefect.ps1` | `docs/perpl-razbor-dolg-pasporta-shag17.md` | полный путь |
| `installer/fok/modules/08-prefect.ps1` | `docs/perpl-razbor-shag21-skener-sekretov-v-vorotah-ci.md` | уникальное имя файла |
| `installer/fok/modules/09-bridge.ps1` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | уникальное имя файла |
| `installer/fok/modules/09-bridge.ps1` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | уникальное имя файла |
| `installer/fok/modules/09-bridge.ps1` | `docs/perpl-fok-sekrety-inventarizaciya.md` | уникальное имя файла |
| `installer/fok/modules/09-bridge.ps1` | `docs/perpl-karta-rabot.md` | уникальное имя файла |
| `installer/fok/modules/09-bridge.ps1` | `docs/perpl-pasport-reliza.json` | полный путь |
| `installer/fok/modules/09-bridge.ps1` | `docs/perpl-razbor-dolg-pasporta-shag17.md` | полный путь |
| `installer/fok/modules/09-engine.ps1` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | уникальное имя файла |
| `installer/fok/modules/09-engine.ps1` | `docs/perpl-fok-sekrety-inventarizaciya.md` | уникальное имя файла |
| `installer/fok/modules/09-engine.ps1` | `docs/perpl-karta-rabot.md` | уникальное имя файла |
| `installer/fok/modules/09-engine.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | уникальное имя файла |
| `installer/fok/modules/09-engine.ps1` | `docs/perpl-pasport-reliza.json` | полный путь |
| `installer/fok/modules/09-engine.ps1` | `docs/perpl-razbor-dolg-pasporta-shag17.md` | полный путь |
| `installer/fok/modules/09-limit.ps1` | `docs/perpl-fok-ustanovka-deystviya.md` | явная запись |
| `installer/fok/modules/10-watchdogs.ps1` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | уникальное имя файла |
| `installer/fok/modules/10-watchdogs.ps1` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | уникальное имя файла |
| `installer/fok/modules/10-watchdogs.ps1` | `docs/perpl-karta-rabot.md` | полный путь |
| `installer/fok/modules/10-watchdogs.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |
| `installer/fok/modules/10-watchdogs.ps1` | `docs/perpl-storozha-laptop2-ustroystvo.md` | полный путь |
| `installer/fok/modules/11-tunnel.ps1` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | уникальное имя файла |
| `installer/fok/modules/11-tunnel.ps1` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | уникальное имя файла |
| `installer/fok/modules/11-tunnel.ps1` | `docs/perpl-fok-pervaya-ploshadka.md` | уникальное имя файла |
| `installer/fok/modules/11-tunnel.ps1` | `docs/perpl-fok-runbook.md` | полный путь |
| `installer/fok/modules/11-tunnel.ps1` | `docs/perpl-fok-sekrety-inventarizaciya.md` | полный путь |
| `installer/fok/modules/11-tunnel.ps1` | `docs/perpl-fok-ustanovka-deystviya.md` | уникальное имя файла |
| `installer/fok/modules/11-tunnel.ps1` | `docs/perpl-karta-rabot.md` | уникальное имя файла |
| `installer/fok/modules/11-tunnel.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |
| `installer/fok/modules/12-catalog.ps1` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | уникальное имя файла |
| `installer/fok/modules/12-catalog.ps1` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | уникальное имя файла |
| `installer/fok/modules/12-catalog.ps1` | `docs/perpl-etap8-plan-dovodki-ustanovshchika.md` | уникальное имя файла |
| `installer/fok/modules/12-catalog.ps1` | `docs/perpl-karta-rabot.md` | уникальное имя файла |
| `installer/fok/modules/13-profile.ps1` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | уникальное имя файла |
| `installer/fok/modules/13-profile.ps1` | `docs/perpl-etap8-ustanovshchik-fok.md` | уникальное имя файла |
| `installer/fok/modules/13-profile.ps1` | `docs/perpl-fok-ustanovka-deystviya.md` | уникальное имя файла |
| `installer/fok/modules/13-profile.ps1` | `docs/perpl-karta-rabot.md` | уникальное имя файла |
| `installer/fok/modules/13-profile.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | уникальное имя файла |
| `installer/fok/modules/13-profile.ps1` | `docs/perpl-paket-revyu-shag23.md` | полный путь |
| `installer/fok/modules/13-profile.ps1` | `docs/perpl-razbor-shag18-verifier-inspect.md` | полный путь |
| `installer/fok/modules/88-vault-project.ps1` | `docs/perpl-karta-rabot.md` | полный путь |
| `installer/fok/modules/88-vault-project.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | уникальное имя файла |
| `installer/fok/modules/89-vault-seed.ps1` | `docs/perpl-karta-rabot.md` | полный путь |
| `installer/fok/modules/89-vault-seed.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | уникальное имя файла |
| `installer/fok/modules/90-acceptance.ps1` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | уникальное имя файла |
| `installer/fok/modules/90-acceptance.ps1` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | уникальное имя файла |
| `installer/fok/modules/90-acceptance.ps1` | `docs/perpl-fok-runbook.md` | полный путь |
| `installer/fok/modules/90-acceptance.ps1` | `docs/perpl-fok-ustanovka-deystviya.md` | уникальное имя файла |
| `installer/fok/modules/90-acceptance.ps1` | `docs/perpl-karta-rabot.md` | уникальное имя файла |
| `installer/fok/modules/90-acceptance.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |
| `installer/fok/modules/91-acceptance-82.ps1` | `docs/perpl-fok-runbook.md` | полный путь |
| `installer/fok/modules/91-acceptance-82.ps1` | `docs/perpl-fok-ustanovka-deystviya.md` | уникальное имя файла |
| `installer/fok/modules/91-acceptance-82.ps1` | `docs/perpl-karta-rabot.md` | полный путь |
| `installer/fok/modules/91-acceptance-82.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |
| `installer/fok/modules/91-acceptance-82.ps1` | `docs/perpl-secedit-sverka-vygruzki.md` | полный путь |
| `installer/fok/run-bootstrap.cmd` | `docs/perpl-fok-ustanovka-deystviya.md` | уникальное имя файла |
| `installer/fok/run-bootstrap.cmd` | `docs/perpl-okno-zhivogo-progona-fok.md` | уникальное имя файла |
| `installer/fok/stack-lock.ps1` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | полный путь |
| `installer/fok/stack-lock.ps1` | `docs/perpl-fok-runbook.md` | уникальное имя файла |
| `installer/fok/stack-lock.ps1` | `docs/perpl-fok-ustanovka-deystviya.md` | уникальное имя файла |
| `installer/fok/uninstall-fok.ps1` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | полный путь |
| `installer/fok/uninstall-fok.ps1` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | уникальное имя файла |
| `installer/fok/uninstall-fok.ps1` | `docs/perpl-etap8-plan-dovodki-ustanovshchika.md` | уникальное имя файла |
| `installer/fok/uninstall-fok.ps1` | `docs/perpl-etap8-ustanovshchik-fok.md` | уникальное имя файла |
| `installer/fok/uninstall-fok.ps1` | `docs/perpl-fok-runbook.md` | полный путь |
| `installer/fok/uninstall-fok.ps1` | `docs/perpl-fok-ustanovka-deystviya.md` | полный путь |
| `installer/fok/uninstall-fok.ps1` | `docs/perpl-karta-rabot.md` | полный путь |
| `installer/fok/uninstall-fok.ps1` | `docs/perpl-matrica-otkazov-ustanovshchika-fok.md` | полный путь |
| `installer/fok/uninstall-fok.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |
| `installer/fok/uninstall-fok.ps1` | `docs/perpl-progon-shag19-negativnye-ispytaniya.md` | уникальное имя файла |
| `installer/fok/uninstall-fok.ps1` | `docs/perpl-progon-shag20-dva-tsikla-perestanovki.md` | уникальное имя файла |
| `installer/fok/uninstall-fok.ps1` | `docs/perpl-razbor-shag19-negativnye-ispytaniya.md` | полный путь |
| `installer/fok/uninstall-fok.ps1` | `docs/perpl-razbor-shag20-udalenie-i-perestanovka.md` | полный путь |
| `installer/fok/uninstall-fok.ps1` | `docs/perpl-secedit-sverka-vygruzki.md` | полный путь |
| `installer/manifest.py` | `docs/perpl-karta-rabot.md` | полный путь |
| `installer/manifest.py` | `docs/perpl-mcp-proxy-0.15.4-ocenka.md` | полный путь |
| `installer/secrets.py` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | полный путь |
| `installer/secrets.py` | `docs/perpl-fok-sekrety-inventarizaciya.md` | полный путь |
| `installer/secrets.py` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |
| `installer/steps.py` | `docs/perpl-etap8-plan-dovodki-ustanovshchika.md` | полный путь |
| `tools/as_backup.ps1` | `docs/perpl-karta-rabot.md` | полный путь |
| `tools/as_backup.ps1` | `docs/perpl-laptop2-params-baseline.json` | полный путь |
| `tools/as_backup.ps1` | `docs/perpl-parametry-inventarizaciya.md` | полный путь |
| `tools/as_backup.ps1` | `docs/perpl-params-safe-edit.md` | полный путь |
| `tools/as_backup.ps1` | `docs/perpl-plan-dovodki-laptop2.md` | полный путь |
| `tools/backup-db.ps1` | `docs/perpl-model-dannyh.md` | полный путь |
| `tools/boot-report.ps1` | `docs/perpl-paket-4200-auth-plan.md` | полный путь |
| `tools/bridge-plugin.js` | `docs/perpl-etap7-1-pravila-na-moste.md` | полный путь |
| `tools/bridge-plugin.js` | `docs/perpl-etap7-3-plaginy.md` | полный путь |
| `tools/bridge-plugin.js` | `docs/perpl-fok-ustanovka-deystviya.md` | уникальное имя файла |
| `tools/bridge-plugin.js` | `docs/perpl-razvorachivanie-servera.md` | уникальное имя файла |
| `tools/bridge-plugin.test.js` | `docs/perpl-etap7-3-plaginy.md` | полный путь |
| `tools/bridge-policy.js` | `docs/perpl-etap7-1-pravila-na-moste.md` | полный путь |
| `tools/bridge-policy.js` | `docs/perpl-etap7-2-sessiya-i-urovni.md` | полный путь |
| `tools/bridge-policy.js` | `docs/perpl-etap7-3-plaginy.md` | полный путь |
| `tools/bridge-policy.js` | `docs/perpl-etap7-4-dokumenty.md` | полный путь |
| `tools/bridge-policy.js` | `docs/perpl-fok-ustanovka-deystviya.md` | уникальное имя файла |
| `tools/bridge-policy.js` | `docs/perpl-stend-povedencheskih-proverok-18a.md` | полный путь |
| `tools/bridge-policy.test.js` | `docs/perpl-etap7-1-pravila-na-moste.md` | полный путь |
| `tools/build-fok-package.ps1` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | полный путь |
| `tools/build-fok-package.ps1` | `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | полный путь |
| `tools/build-fok-package.ps1` | `docs/perpl-etap8-plan-dovodki-ustanovshchika.md` | полный путь |
| `tools/build-fok-package.ps1` | `docs/perpl-etap8-ustanovshchik-fok.md` | полный путь |
| `tools/build-fok-package.ps1` | `docs/perpl-fok-ustanovka-deystviya.md` | полный путь |
| `tools/build-fok-package.ps1` | `docs/perpl-karta-rabot.md` | полный путь |
| `tools/build-fok-package.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |
| `tools/build-fok-package.ps1` | `docs/perpl-paket-revyu-shag23.md` | полный путь |
| `tools/build-fok-package.ps1` | `docs/perpl-progon-shag19-negativnye-ispytaniya.md` | полный путь |
| `tools/build-fok-package.ps1` | `docs/perpl-progon-shag20-dva-tsikla-perestanovki.md` | полный путь |
| `tools/build-fok-package.ps1` | `docs/perpl-razbor-dolg-pasporta-shag17.md` | полный путь |
| `tools/build-fok-package.ps1` | `docs/perpl-razbor-shag19-negativnye-ispytaniya.md` | полный путь |
| `tools/call-event.js` | `docs/perpl-etap7-6-proverka-i-zhurnal.md` | полный путь |
| `tools/call-event.js` | `docs/perpl-razbor-16-7.md` | полный путь |
| `tools/call-event.js` | `docs/perpl-zhurnal-polya-i-srok.md` | полный путь |
| `tools/call-event.test.js` | `docs/perpl-etap7-6-proverka-i-zhurnal.md` | полный путь |
| `tools/caller-source.js` | `docs/perpl-okno-utrennego-paketa-30-12.md` | полный путь |
| `tools/delivery-attempts.js` | `docs/perpl-fok-ustanovka-deystviya.md` | уникальное имя файла |
| `tools/delivery-attempts.js` | `docs/perpl-karta-rabot.md` | полный путь |
| `tools/delivery-attempts.js` | `docs/perpl-razvorachivanie-servera.md` | уникальное имя файла |
| `tools/delivery-attempts.js` | `docs/perpl-stend-povedencheskih-proverok-18a.md` | полный путь |
| `tools/delivery-attempts.test.js` | `docs/perpl-stend-povedencheskih-proverok-18a.md` | полный путь |
| `tools/delivery-fields.js` | `docs/perpl-fok-ustanovka-deystviya.md` | уникальное имя файла |
| `tools/delivery-fields.js` | `docs/perpl-karta-rabot.md` | полный путь |
| `tools/delivery-fields.js` | `docs/perpl-razvorachivanie-servera.md` | уникальное имя файла |
| `tools/delivery-fields.js` | `docs/perpl-stend-povedencheskih-proverok-18a.md` | полный путь |
| `tools/delivery-fields.js` | `docs/perpl-zhurnal-polya-i-srok.md` | полный путь |
| `tools/delivery-fields.test.js` | `docs/perpl-stend-povedencheskih-proverok-18a.md` | полный путь |
| `tools/delivery-store.js` | `docs/perpl-stend-povedencheskih-proverok-18a.md` | полный путь |
| `tools/delivery-store.test.js` | `docs/perpl-stend-povedencheskih-proverok-18a.md` | полный путь |
| `tools/doc-mirror.js` | `docs/perpl-etap7-7-dokumenty-katalog.md` | полный путь |
| `tools/doc-mirror.test.js` | `docs/perpl-etap7-7-dokumenty-katalog.md` | полный путь |
| `tools/docs-registry-check-cli.js` | `docs/perpl-etap7-7-dokumenty-katalog.md` | полный путь |
| `tools/docs-registry-check-cli.js` | `docs/perpl-razbor-shag21-skener-sekretov-v-vorotah-ci.md` | полный путь |
| `tools/docs-registry-check-cli.test.js` | `docs/perpl-etap7-7-dokumenty-katalog.md` | полный путь |
| `tools/docs-registry-check.js` | `docs/perpl-etap7-7-dokumenty-katalog.md` | полный путь |
| `tools/docs-registry-check.test.js` | `docs/perpl-etap7-7-dokumenty-katalog.md` | полный путь |
| `tools/document-access-log.js` | `docs/perpl-etap7-4-dokumenty.md` | полный путь |
| `tools/document-access-log.js` | `docs/perpl-etap7-7-dokumenty-katalog.md` | полный путь |
| `tools/document-access-log.test.js` | `docs/perpl-etap7-4-dokumenty.md` | полный путь |
| `tools/document-guard.js` | `docs/perpl-etap7-4-dokumenty.md` | полный путь |
| `tools/document-guard.js` | `docs/perpl-etap7-7-dokumenty-katalog.md` | полный путь |
| `tools/document-guard.test.js` | `docs/perpl-etap7-4-dokumenty.md` | полный путь |
| `tools/document-retention.js` | `docs/perpl-etap7-4-dokumenty.md` | полный путь |
| `tools/document-retention.js` | `docs/perpl-etap7-7-dokumenty-katalog.md` | полный путь |
| `tools/document-retention.test.js` | `docs/perpl-etap7-4-dokumenty.md` | полный путь |
| `tools/gen-mcp-proxy-hashes.py` | `docs/perpl-fok-ustanovka-deystviya.md` | полный путь |
| `tools/gen-mcp-proxy-hashes.py` | `docs/perpl-karta-rabot.md` | полный путь |
| `tools/gen-mcp-proxy-hashes.py` | `docs/perpl-pasport-reliza.json` | полный путь |
| `tools/gen-prefect-hashes.py` | `docs/perpl-fok-runbook.md` | полный путь |
| `tools/install-watchdog.ps1` | `docs/perpl-storozha-laptop2-ustroystvo.md` | полный путь |
| `tools/mcp-limit-delivery.test.js` | `docs/perpl-karta-rabot.md` | полный путь |
| `tools/mcp-limit-delivery.test.js` | `docs/perpl-stend-povedencheskih-proverok-18a.md` | полный путь |
| `tools/mcp-limit-policy-allow.test.js` | `docs/perpl-stend-povedencheskih-proverok-18a.md` | полный путь |
| `tools/mcp-limit-policy-content.test.js` | `docs/perpl-stend-povedencheskih-proverok-18a.md` | полный путь |
| `tools/mcp-limit-policy-refusal.test.js` | `docs/perpl-stend-povedencheskih-proverok-18a.md` | полный путь |
| `tools/mcp-limit-upstream.test.js` | `docs/perpl-stend-povedencheskih-proverok-18a.md` | полный путь |
| `tools/mcp-limit.js` | `docs/perpl-dispatcher-bypass-plan.md` | полный путь |
| `tools/mcp-limit.js` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | уникальное имя файла |
| `tools/mcp-limit.js` | `docs/perpl-etap7-1-pravila-na-moste.md` | полный путь |
| `tools/mcp-limit.js` | `docs/perpl-etap7-2-sessiya-i-urovni.md` | полный путь |
| `tools/mcp-limit.js` | `docs/perpl-etap7-3-plaginy.md` | полный путь |
| `tools/mcp-limit.js` | `docs/perpl-etap7-6-proverka-i-zhurnal.md` | полный путь |
| `tools/mcp-limit.js` | `docs/perpl-fok-ustanovka-deystviya.md` | полный путь |
| `tools/mcp-limit.js` | `docs/perpl-karta-rabot.md` | полный путь |
| `tools/mcp-limit.js` | `docs/perpl-laptop2-params-baseline.json` | полный путь |
| `tools/mcp-limit.js` | `docs/perpl-okno-utrennego-paketa-30-12.md` | полный путь |
| `tools/mcp-limit.js` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |
| `tools/mcp-limit.js` | `docs/perpl-plan-dovodki-laptop2.md` | полный путь |
| `tools/mcp-limit.js` | `docs/perpl-razbor-16-6.md` | полный путь |
| `tools/mcp-limit.js` | `docs/perpl-razbor-16-7.md` | полный путь |
| `tools/mcp-limit.js` | `docs/perpl-razvorachivanie-servera.md` | полный путь |
| `tools/mcp-limit.js` | `docs/perpl-stend-povedencheskih-proverok-18a.md` | полный путь |
| `tools/mcp-limit.js` | `docs/perpl-vorota-testov-kataloga.md` | полный путь |
| `tools/narrow-rights.ps1` | `docs/perpl-karta-rabot.md` | уникальное имя файла |
| `tools/params-levels.js` | `docs/perpl-etap7-2-sessiya-i-urovni.md` | полный путь |
| `tools/params-levels.js` | `docs/perpl-karta-rabot.md` | полный путь |
| `tools/params-levels.test.js` | `docs/perpl-etap7-2-sessiya-i-urovni.md` | полный путь |
| `tools/perpl-health-check.ps1` | `docs/perpl-karta-rabot.md` | полный путь |
| `tools/perpl-health-check.ps1` | `docs/perpl-paket-revyu-shag23.md` | полный путь |
| `tools/perpl-inspect-verify.ps1` | `docs/perpl-paket-revyu-shag23.md` | полный путь |
| `tools/perpl-inspect-verify.ps1` | `docs/perpl-razbor-dolg-pasporta-shag17.md` | полный путь |
| `tools/perpl-inspect-verify.ps1` | `docs/perpl-razbor-shag18-verifier-inspect.md` | полный путь |
| `tools/perpl-w82-taskform-matrix.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |
| `tools/perpl-w82-workdir-ab.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |
| `tools/plugin-credits.js` | `docs/perpl-etap7-3-plaginy.md` | полный путь |
| `tools/plugin-credits.test.js` | `docs/perpl-etap7-3-plaginy.md` | полный путь |
| `tools/plugin-guard.js` | `docs/perpl-etap7-3-plaginy.md` | полный путь |
| `tools/plugin-guard.js` | `docs/perpl-fok-ustanovka-deystviya.md` | уникальное имя файла |
| `tools/plugin-guard.test.js` | `docs/perpl-etap7-3-plaginy.md` | полный путь |
| `tools/plugin-guard.test.js` | `docs/perpl-razbor-shag21-skener-sekretov-v-vorotah-ci.md` | полный путь |
| `tools/plugin-thread.js` | `docs/perpl-etap7-3-plaginy.md` | полный путь |
| `tools/plugin-thread.js` | `docs/perpl-fok-ustanovka-deystviya.md` | уникальное имя файла |
| `tools/plugin-thread.test.js` | `docs/perpl-etap7-3-plaginy.md` | полный путь |
| `tools/prefect-db-schema.py` | `docs/perpl-model-dannyh.md` | полный путь |
| `tools/prefect-deploy-heartbeat.py` | `docs/perpl-razbor-16-7.md` | полный путь |
| `tools/prefect-deployments.py` | `docs/perpl-karta-rabot.md` | полный путь |
| `tools/process-approval-gate-cli.js` | `docs/perpl-etap7-5-process.md` | полный путь |
| `tools/process-approval-gate-cli.test.js` | `docs/perpl-etap7-5-process.md` | полный путь |
| `tools/process-approval-gate.js` | `docs/perpl-etap7-5-process.md` | полный путь |
| `tools/process-approval-gate.test.js` | `docs/perpl-etap7-5-process.md` | полный путь |
| `tools/process-approval.js` | `docs/perpl-etap7-5-process.md` | полный путь |
| `tools/process-approval.test.js` | `docs/perpl-etap7-5-process.md` | полный путь |
| `tools/process-step-guard.js` | `docs/perpl-etap7-5-process.md` | полный путь |
| `tools/process-step-guard.test.js` | `docs/perpl-etap7-5-process.md` | полный путь |
| `tools/process-verify.js` | `docs/perpl-etap7-5-process.md` | полный путь |
| `tools/process-verify.test.js` | `docs/perpl-etap7-5-process.md` | полный путь |
| `tools/session-counters.js` | `docs/perpl-etap7-6-proverka-i-zhurnal.md` | полный путь |
| `tools/session-counters.test.js` | `docs/perpl-etap7-6-proverka-i-zhurnal.md` | полный путь |
| `tools/session-counters.test.js` | `docs/perpl-razbor-16-7.md` | полный путь |
| `tools/session-map.js` | `docs/perpl-etap7-2-sessiya-i-urovni.md` | полный путь |
| `tools/session-map.js` | `docs/perpl-etap7-3-plaginy.md` | полный путь |
| `tools/session-map.js` | `docs/perpl-fok-ustanovka-deystviya.md` | уникальное имя файла |
| `tools/session-map.js` | `docs/perpl-karta-rabot.md` | полный путь |
| `tools/session-map.js` | `docs/perpl-razbor-16-7.md` | полный путь |
| `tools/session-map.test.js` | `docs/perpl-etap7-2-sessiya-i-urovni.md` | полный путь |
| `tools/session-report.js` | `docs/perpl-etap7-6-proverka-i-zhurnal.md` | полный путь |
| `tools/session-report.test.js` | `docs/perpl-etap7-6-proverka-i-zhurnal.md` | полный путь |
| `tools/session-report.test.js` | `docs/perpl-razbor-16-7.md` | полный путь |
| `tools/session-request.js` | `docs/perpl-etap7-2-sessiya-i-urovni.md` | полный путь |
| `tools/session-request.js` | `docs/perpl-etap7-3-plaginy.md` | полный путь |
| `tools/session-request.js` | `docs/perpl-karta-rabot.md` | полный путь |
| `tools/session-request.js` | `docs/perpl-razbor-16-7.md` | полный путь |
| `tools/session-request.js` | `docs/perpl-stend-povedencheskih-proverok-18a.md` | полный путь |
| `tools/session-request.test.js` | `docs/perpl-etap7-2-sessiya-i-urovni.md` | полный путь |
| `tools/session-request.test.js` | `docs/perpl-stend-povedencheskih-proverok-18a.md` | полный путь |
| `tools/stamp-lines.js` | `docs/perpl-okno-utrennego-paketa-30-12.md` | полный путь |
| `tools/stand-run.js` | `docs/perpl-stend-povedencheskih-proverok-18a.md` | полный путь |
| `tools/stand-scenarios.js` | `docs/perpl-stend-povedencheskih-proverok-18a.md` | полный путь |
| `tools/start-ngrok-bridge-fok.ps1` | `docs/perpl-etap8-ustanovshchik-fok.md` | полный путь |
| `tools/start-ngrok-bridge-fok.ps1` | `docs/perpl-fok-pervaya-ploshadka.md` | полный путь |
| `tools/start-ngrok-bridge-fok.ps1` | `docs/perpl-fok-ustanovka-deystviya.md` | полный путь |
| `tools/start-ngrok-fok.ps1` | `docs/perpl-fok-pervaya-ploshadka.md` | полный путь |
| `tools/start-ngrok-fok.ps1` | `docs/perpl-fok-runbook.md` | полный путь |
| `tools/start-ngrok-fok.ps1` | `docs/perpl-fok-sekrety-inventarizaciya.md` | полный путь |
| `tools/start-ngrok-fok.ps1` | `docs/perpl-fok-ustanovka-deystviya.md` | полный путь |
| `tools/start-ngrok-fok.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |
| `tools/validate-fok-config.ps1` | `docs/perpl-fok-runbook.md` | полный путь |
| `tools/validate-fok-config.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |
| `tools/watchdog-fok.ps1` | `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | полный путь |
| `tools/watchdog-fok.ps1` | `docs/perpl-fok-runbook.md` | полный путь |
| `tools/watchdog-fok.ps1` | `docs/perpl-fok-ustanovka-deystviya.md` | полный путь |
| `tools/watchdog-fok.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |
| `tools/watchdog-fok.ps1` | `docs/perpl-storozha-laptop2-ustroystvo.md` | полный путь |
| `tools/watchdog.ps1` | `docs/perpl-karta-rabot.md` | полный путь |
| `tools/watchdog.ps1` | `docs/perpl-paket-4200-auth-plan.md` | полный путь |
| `tools/watchdog.ps1` | `docs/perpl-storozha-laptop2-ustroystvo.md` | полный путь |
| `tools/window-dryrun.ps1` | `docs/perpl-okno-zhivogo-progona-fok.md` | полный путь |

## Исключения по модулям

### README каталога

- `**/README.md` — Справочный файл самого каталога: описывает соседние файлы, входящих ссылок из документов не требует. Модулей: 5.
- `**/README-access.md` — Справочный файл самого каталога: описывает соседние файлы, входящих ссылок из документов не требует. Модулей: 1.

### инструмент ворот адресов

- `tools/netaddr-scan.js` — Инструмент ворот живых адресов: собственного документа не имеет, правило и белый список живут в манифесте и в шапке файла, поэтому связи с документом у него нет и быть не может. Модулей: 1.
- `tools/netaddr-scan-cli.js` — Инструмент ворот живых адресов: собственного документа не имеет, правило и белый список живут в манифесте и в шапке файла, поэтому связи с документом у него нет и быть не может. Модулей: 1.

### инструмент ворот карты

- `tools/module-map.js` — Инструмент ворот: его результат — служебный документ карты, а служебные документы в доказательства не входят. Модулей: 1.
- `tools/module-map-cli.js` — Инструмент ворот: его результат — служебный документ карты, а служебные документы в доказательства не входят. Модулей: 1.
- `tools/code-doc-links.js` — Инструмент ворот: его результат — служебный документ карты, а служебные документы в доказательства не входят. Модулей: 1.
- `tools/code-doc-links-cli.js` — Инструмент ворот: его результат — служебный документ карты, а служебные документы в доказательства не входят. Модулей: 1.

### проверка инструмента

- `tools/*.test.js` — Проверка инструмента: поведение закреплено самим тестом, назначение названо в карте модулей. Модулей: 41.

### разовая диагностика на узле

- `tools/perpl-w82-taskform-matrix.ps1` — Дифференциальная матрица формы разового задания: разовая диагностика на laptop_2 по слову владельца, назначение и повод названы в шапке файла; описание в документе окна появится после исполнения. Модулей: 1.

### ручной скрипт узла

- `bin/*.ps1` — Скрипт работ на узле: запускается вручную, назначение и повод названы в шапке файла и в карте модулей, отдельного документа в реестре нет. Модулей: 2.
- `bin/*.cmd` — Скрипт работ на узле: запускается вручную, назначение и повод названы в шапке файла и в карте модулей, отдельного документа в реестре нет. Модулей: 6.
- `bootstrap/*.ps1` — Скрипт работ на узле: запускается вручную, назначение и повод названы в шапке файла и в карте модулей, отдельного документа в реестре нет. Модулей: 3.
- `server/*.ps1` — Скрипт работ на узле: запускается вручную, назначение и повод названы в шапке файла и в карте модулей, отдельного документа в реестре нет. Модулей: 1.
- `tools/collect-*.ps1` — Скрипт работ на узле: запускается вручную, назначение и повод названы в шапке файла и в карте модулей, отдельного документа в реестре нет. Модулей: 2.
- `tools/db-*.ps1` — Скрипт работ на узле: запускается вручную, назначение и повод названы в шапке файла и в карте модулей, отдельного документа в реестре нет. Модулей: 2.
- `tools/drill-*.ps1` — Скрипт работ на узле: запускается вручную, назначение и повод названы в шапке файла и в карте модулей, отдельного документа в реестре нет. Модулей: 2.
- `tools/install-*.ps1` — Скрипт работ на узле: запускается вручную, назначение и повод названы в шапке файла и в карте модулей, отдельного документа в реестре нет. Модулей: 3.
- `tools/ngrok-rollback.ps1` — Скрипт работ на узле: запускается вручную, назначение и повод названы в шапке файла и в карте модулей, отдельного документа в реестре нет. Модулей: 1.
- `tools/ngrok-safe-apply4.ps1` — Скрипт работ на узле: запускается вручную, назначение и повод названы в шапке файла и в карте модулей, отдельного документа в реестре нет. Модулей: 1.
- `tools/node-return-batch-fok.ps1` — Скрипт работ на узле: запускается вручную, назначение и повод названы в шапке файла и в карте модулей, отдельного документа в реестре нет. Модулей: 1.
- `tools/server-mode-power.ps1` — Скрипт работ на узле: запускается вручную, назначение и повод названы в шапке файла и в карте модулей, отдельного документа в реестре нет. Модулей: 1.

### служебный инструмент стека

- `tools/as_pty.py` — Служебный инструмент стека: назначение и повод названы в шапке файла и в карте модулей, отдельного документа в реестре нет. Модулей: 1.
- `tools/as_init_pty.py` — Служебный инструмент стека: назначение и повод названы в шапке файла и в карте модулей, отдельного документа в реестре нет. Модулей: 1.
- `tools/gen-agentsecrets-hashes.py` — Служебный инструмент стека: назначение и повод названы в шапке файла и в карте модулей, отдельного документа в реестре нет. Модулей: 1.
- `tools/prefect-deployments.py` — Служебный инструмент стека: назначение и повод названы в шапке файла и в карте модулей, отдельного документа в реестре нет. Модулей: 1.
- `tools/prefect-schedules.py` — Служебный инструмент стека: назначение и повод названы в шапке файла и в карте модулей, отдельного документа в реестре нет. Модулей: 1.
- `tools/shell-permission-log.js` — Служебный инструмент стека: назначение и повод названы в шапке файла и в карте модулей, отдельного документа в реестре нет. Модулей: 1.

### часть установщика

- `installer/*.py` — Служебный модуль установщика: часть одного инструмента, порядок установки описан общими документами установки. Модулей: 14.
- `installer/fok/run-bootstrap.cmd` — Служебный модуль установщика: часть одного инструмента, порядок установки описан общими документами установки. Модулей: 1.

## Документы продукта

| Документ | Входящих связей |
| --- | --- |
| `docs/perpl-dispatcher-bypass-plan.md` | 3 |
| `docs/perpl-dosye-shag22-ustanovshchik-fok.md` | 28 |
| `docs/perpl-etap7-1-pravila-na-moste.md` | 5 |
| `docs/perpl-etap7-2-sessiya-i-urovni.md` | 9 |
| `docs/perpl-etap7-3-plaginy.md` | 18 |
| `docs/perpl-etap7-4-dokumenty.md` | 10 |
| `docs/perpl-etap7-5-process.md` | 17 |
| `docs/perpl-etap7-6-proverka-i-zhurnal.md` | 7 |
| `docs/perpl-etap7-7-dokumenty-katalog.md` | 9 |
| `docs/perpl-etap8-inventarizaciya-ustanovshchika.md` | 47 |
| `docs/perpl-etap8-plan-dovodki-ustanovshchika.md` | 20 |
| `docs/perpl-etap8-ustanovshchik-fok.md` | 14 |
| `docs/perpl-fok-pervaya-ploshadka.md` | 5 |
| `docs/perpl-fok-runbook.md` | 13 |
| `docs/perpl-fok-sekrety-inventarizaciya.md` | 11 |
| `docs/perpl-fok-ustanovka-deystviya.md` | 30 |
| `docs/perpl-karta-rabot.md` | 46 |
| `docs/perpl-katalog-gruppa3-osnovaniya.md` | 3 |
| `docs/perpl-katalog-raskladka.md` | 15 |
| `docs/perpl-laptop2-params-baseline.json` | 3 |
| `docs/perpl-matrica-otkazov-ustanovshchika-fok.md` | 2 |
| `docs/perpl-matrica-zavisimostei-sluzhb.md` | 2 |
| `docs/perpl-mcp-proxy-0.15.4-ocenka.md` | 2 |
| `docs/perpl-model-dannyh.md` | 7 |
| `docs/perpl-okno-utrennego-paketa-30-12.md` | 5 |
| `docs/perpl-okno-zhivogo-progona-fok.md` | 31 |
| `docs/perpl-opis-10-propuschennyh-testov.json` | 5 |
| `docs/perpl-paket-4200-auth-plan.md` | 12 |
| `docs/perpl-paket-admin-laptop2.md` | 1 |
| `docs/perpl-paket-revyu-shag23.md` | 5 |
| `docs/perpl-parametry-inventarizaciya.md` | 8 |
| `docs/perpl-params-safe-edit.md` | 2 |
| `docs/perpl-pasport-reliza.json` | 8 |
| `docs/perpl-plan-dovodki-laptop2.md` | 24 |
| `docs/perpl-progon-shag19-negativnye-ispytaniya.md` | 5 |
| `docs/perpl-progon-shag20-dva-tsikla-perestanovki.md` | 4 |
| `docs/perpl-razbor-10-propuschennyh-testov.md` | 4 |
| `docs/perpl-razbor-16-6.md` | 2 |
| `docs/perpl-razbor-16-7.md` | 11 |
| `docs/perpl-razbor-dolg-pasporta-shag17.md` | 7 |
| `docs/perpl-razbor-shag18-verifier-inspect.md` | 3 |
| `docs/perpl-razbor-shag19-negativnye-ispytaniya.md` | 3 |
| `docs/perpl-razbor-shag20-udalenie-i-perestanovka.md` | 2 |
| `docs/perpl-razbor-shag21-skener-sekretov-v-vorotah-ci.md` | 7 |
| `docs/perpl-razbor-token-v-remote-url.md` | 5 |
| `docs/perpl-razvorachivanie-servera.md` | 5 |
| `docs/perpl-secedit-sverka-vygruzki.md` | 3 |
| `docs/perpl-stend-povedencheskih-proverok-18a.md` | 20 |
| `docs/perpl-storozha-laptop2-ustroystvo.md` | 4 |
| `docs/perpl-vorota-testov-kataloga.md` | 5 |
| `docs/perpl-zhurnal-polya-i-srok.md` | 2 |

## Служебные документы

### обзор практики

- `docs/perpl-dostup-sessiya-i-tri-urovnya.md` — Практика и процедуры: описание подходов и порядка действий, а не файлов продукта.
- `docs/perpl-langgraph-rol-v-steke.md` — Практика и процедуры: описание подходов и порядка действий, а не файлов продукта.
- `docs/perpl-panel-parametrov-praktika.md` — Практика и процедуры: описание подходов и порядка действий, а не файлов продукта.
- `docs/perpl-plaginy-dokumenty-tokeny.md` — Практика и процедуры: описание подходов и порядка действий, а не файлов продукта.
- `docs/perpl-sessiya-i-urovni-parametrov.md` — Практика и процедуры: описание подходов и порядка действий, а не файлов продукта.
- `docs/perpl-procedura-rotacii-tokena.md` — Практика и процедуры: описание подходов и порядка действий, а не файлов продукта.

### план и задание

- `docs/perpl-bridge-limits-plan.md` — План, задание, состав пакета или черновик: документ работы, а не описание модуля.
- `docs/perpl-migrate-package-v2.md` — План, задание, состав пакета или черновик: документ работы, а не описание модуля.
- `docs/perpl-plan-stabilizacii.md` — План, задание, состав пакета или черновик: документ работы, а не описание модуля.
- `docs/perpl-p4e-task1.md` — План, задание, состав пакета или черновик: документ работы, а не описание модуля.
- `docs/perpl-fok-deployment-draft.md` — План, задание, состав пакета или черновик: документ работы, а не описание модуля.
- `docs/perpl-paket-repozitoriya-6-1.md` — План, задание, состав пакета или черновик: документ работы, а не описание модуля.

### разбор и отчёт

- `docs/opencode-mcp-origin.md` — Разбор, отчёт и приложение: исследование или наблюдение, а не описание файла.
- `docs/perpl-razbor-shuma-mosta.md` — Разбор, отчёт и приложение: исследование или наблюдение, а не описание файла.
- `docs/perpl-flow-appendix.md` — Разбор, отчёт и приложение: исследование или наблюдение, а не описание файла.

### скрипт, зарегистрированный как документ

- `docs/perpl-as-init-service-profile.ps1` — Рабочий скрипт, зарегистрированный в реестре документов: это исполняемый файл, а не текст описания.
- `docs/perpl-as-login-service-profile.ps1` — Рабочий скрипт, зарегистрированный в реестре документов: это исполняемый файл, а не текст описания.
- `docs/perpl-as-restore-login.ps1` — Рабочий скрипт, зарегистрированный в реестре документов: это исполняемый файл, а не текст описания.
- `docs/perpl-as-restore-system.ps1` — Рабочий скрипт, зарегистрированный в реестре документов: это исполняемый файл, а не текст описания.
- `docs/perpl-api-read.ps1` — Рабочий скрипт, зарегистрированный в реестре документов: это исполняемый файл, а не текст описания.
- `docs/perpl-s0-snapshot.ps1` — Рабочий скрипт, зарегистрированный в реестре документов: это исполняемый файл, а не текст описания.

### служебная карта ворот

- `docs/module-map.md` — Карта модулей и карта связей: сами перечни, их содержание и есть учёт, описывать нечего.
- `docs/code-doc-links.md` — Карта модулей и карта связей: сами перечни, их содержание и есть учёт, описывать нечего.

### схема данных

- `docs/perpl-params-schema.json` — Схема данных: машинный формат, связан с данными площадки, а не с модулем кода.
- `docs/perpl-pasport-reliza-schema.json` — Схема данных: машинный формат, связан с данными площадки, а не с модулем кода.
- `docs/perpl-profil-uzla-schema.json` — Схема данных: машинный формат, связан с данными площадки, а не с модулем кода.

### требования и концепция

- `docs/kontur.md` — Требования, процесс и границы: тексты о продукте в целом, отдельные файлы в них не описаны.
- `docs/ngrok-requirements.md` — Требования, процесс и границы: тексты о продукте в целом, отдельные файлы в них не описаны.
- `docs/perplexity-requirements.md` — Требования, процесс и границы: тексты о продукте в целом, отдельные файлы в них не описаны.
- `docs/perpl-zamysel-i-granicy.md` — Требования, процесс и границы: тексты о продукте в целом, отдельные файлы в них не описаны.

Служебные документы не участвуют в доказательствах связей: упоминание имени файла в журнале, оглавлении или карте не является описанием модуля.
