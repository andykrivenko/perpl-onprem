# installer-lab — Perpl_onprem (переносимый установщик для laptop_2)

Статус: **переносимый установщик реализован и проверен на H2** (без установки на H2,
без запуска инсталляторов, без служб/реестра/сети/внешних endpoint'ов). Это подготовка
поставки, НЕ развёртывание и НЕ установка на ноутбук. Изменялись только файлы в
`project/installer-lab` и создан изолированный каталог `catalog/perpl-installer-validation`
(безопасная проверка/сборка по имени). Существующие службы, сеть, настройки, ACL, конфиги
и обёртка H2 не менялись; ПО и AgentSecrets на H2 не устанавливались; секреты не читались;
к ноутбуку не подключались; ничего не публиковалось.

## Вход и фазы

Единый локальный запуск с чистой Windows x64 (без предустановленного Python/Node/Prefect):

```
powershell -NoProfile -ExecutionPolicy Bypass -File .\bootstrap\bootstrap.ps1 -Root C:\Perpl_onprem           # диагностика, БЕЗ изменений
powershell -NoProfile -ExecutionPolicy Bypass -File .\bootstrap\bootstrap.ps1 -Root C:\Perpl_onprem -Apply -Yes # применение
```

- `bootstrap.ps1` (PowerShell): диагностика по умолчанию → явное подтверждение → скачивание
  закреплённой переносимой сборки CPython 3.13.18 (python-build-standalone) → сверка её
  **SHA-256** с пином до распаковки → распаковка в `releases\python` → передача управления.
  MSI не используется: он падает с exit 1601 в неинтерактивной сессии (SSH/без рабочего стола).
- `installer/` (Python stdlib): сверка контрольных сумм Node/OpenCode/opencode-mcp/mcp-proxy/
  Prefect **до исполнения**, установка, loopback-конфиг, опциональный ngrok. Обхода проверок
  нет (нет `--allow-unverified`).
- `catalog/perpl-installer/flow.py` — Prefect-поток `perpl-installer` (по имени) для
  `prefect`-фазы на ноутбуке.

## Разделение (релизы / настройки / состояние / данные)

`releases/` · `config/` · `state/` (журнал, версии, DPAPI-блобы) · `data/` (не удаляется).
Повторный запуск идемпотентен; сбой → откат без потери `data/`.

## Доверенные контрольные суммы / подписи (закреплены 19.12.2026)

| Компонент | Версия | Доказательство | Источник |
|---|---|---|---|
| Python | 3.13.18 | sha256 `92289fa6…c212b` | python-build-standalone (GitHub) |
| Node | 22.24.0 | sha256 `4263b6f7…e3366` | nodejs.org SHASUMS256.txt |
| OpenCode | 2.6.4 | sha256 `7c414402…7b760` | GitHub release v2.6.4 digest |
| opencode-mcp | 4.0.0 | npm pin (shasum `dbd7044b…4418`) | npm registry |
| mcp-proxy | 0.15.2 | PyPI pin (wheel sha256) | pypi.org |
| Prefect | 3.9.8 | PyPI pin (wheel sha256) | pypi.org |

## Опциональный ngrok (только MCP)

Отключён до: явного согласия, установленных authtoken + MCP Bearer (ввод `getpass`, без
эха/истории/логов; хранение DPAPI), проверенной авторизации (`401` без токена) и **реально**
ограниченного профиля (проверяется применённый `opencode.jsonc`, а не флаг). ngrok не даёт
удалённого администрирования и прямой оболочки.

## Приёмка отдельного коннектора

`instructions/OWNER-STEPS.md`: новый, отдельный коннектор в Perplexity (не трогая рабочий
коннектор H2) с проверкой `tools/list` (без `shell`/`execute`).

## Проверка на H2 (факты, через изолированный Prefect-пакет по имени)

Изолированный пакет `C:\PPLX_STACK\catalog\perpl-installer-validation` (flow + test) выполняет
без установки: синтетические unit-тесты, PowerShell AST, проверки конфигов и сборку ZIP.

- `prefect-run.cmd test perpl-installer-validation` → **81 тест, все ok** (синтетика
  установщика + доступа + проверки пакета).
- `prefect-run.cmd flow perpl-installer-validation` → поток `perpl-installer-validation`,
  состояние **Completed**, `overall_ok: true` (свежий run id — в `reports\validation.json`).
  Внутри: 67 unit-тестов ok; PowerShell AST `bootstrap.ps1`, `diag-laptop.ps1`,
  `bootstrap-access.ps1`, `generate-access-key.ps1` ok; конфиги и структурные инварианты ok;
  сборка и проверка распаковки обоих ZIP ok (нет секретов/кэша/данных H2).

Сборка (локально, без сети): `python build\build.py` → `dist/`.

## Временный доступ к laptop_2 (отдельный пакет)

`bootstrap/bootstrap-access.ps1` (+ `generate-access-key.ps1`, `installer/access.py`,
`bootstrap/README-access.md`) — временный SSH/SFTP-канал для передачи собранного пакета.
Собирается отдельным ZIP `dist/Perpl_access-0.2.0.zip` + `SHA256SUMS.access` +
`contents-access.txt`. Это проверенный канал доступа; см. README-access.md.

## Передача владельцу (без публичной публикации)

Артефакты лежат локально на H2:
- `C:\PPLX_STACK\project\installer-lab\dist\Perpl_onprem-0.2.0.zip`;
- `dist\SHA256SUMS` (SHA-256 архива), `dist\contents.txt` (перечень состава);
- пакет доступа `dist\Perpl_access-0.2.0.zip` + `dist\SHA256SUMS.access`.

Публикации нет; наружу ничего не выкладывается. Доставка выполняется по временному
SSH/SFTP-каналу доступа (см. `bootstrap/README-access.md`) либо прямым копированием
владельцем с H2. Актуальная версия архива доступа — `dist\Perpl_access-0.2.0.zip`.

## Сквозной порядок: первый доступ и установка на новой машине

1. **Открыть доступ** по `bootstrap/README-access.md`: предпосылки (OpenSSH Server + ngrok в
   PATH), `bootstrap-access.ps1 -Apply -WithNgrok` → три строки `NGROK_ENDPOINT` /
   `HOST_KEY_FINGERPRINT` / `HOSTNAME`.
2. **Сверить отпечаток host key на H2** (`ssh-keyscan` + `ssh-keygen -lf` или поток
   `perpl-tunnel-verify`), без `StrictHostKeyChecking=no`.
3. **Передать `Perpl_onprem-0.2.0.zip` на ноутбук** по этому каналу (scp/sftp — см.
   `bootstrap/README-access.md`, раздел «Передача пакета по каналу»).
4. **Выполнить шаги 0–5 из `instructions/OWNER-STEPS.md`**: сверка SHA-256, диагностика,
   применение, локальная проверка, ngrok для MCP, приёмка отдельного коннектора.

## Что остаётся проверяемым только на чистой Windows/локальном запуске

- Точная версия/редакция Windows и разрядность ноутбука.
- Фактический прогон `bootstrap.ps1` на Windows x64 (сверка SHA-256 переносимого CPython,
  реальные загрузки и распаковка) — на H2 не выполняется.
- Тариф/домен ngrok владельца (free dev domain vs платный reserved).
- AgentSecrets в этот этап не входит; полнота продукта без него не утверждается.
