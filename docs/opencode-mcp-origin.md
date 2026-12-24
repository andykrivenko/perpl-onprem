# Происхождение фактически используемого opencode-mcp

Проверено 19.12.2026. Задача: не подменить пакет одноимённым чужим и зафиксировать,
какой именно `opencode-mcp` реально используется в стеке.

## Вывод

Фактически установленный пакет — **`opencode-mcp@4.0.0` из репозитория
[`AlaeddineMessadi/opencode-mcp`](https://github.com/AlaeddineMessadi/opencode-mcp)**,
автор Alaeddine Messadi, лицензия MIT, `engines.node >= 22.0.0`.

Это **не** пакет `mageyuki/opencode-mcp`, на который ошибочно ссылается
`shared\docs\PREFECT_ONLY.md` (строка 51).

## Доказательства

1. Локальный манифест `C:\PPLX_STACK\mcp4\node_modules\opencode-mcp\package.json`:
   - `"repository": { "type": "git", "url": "git+https://github.com/AlaeddineMessadi/opencode-mcp.git" }`
   - `"author": "Alaeddine Messadi"`, `"license": "MIT"`, `"version": "4.0.0"`, `"engines": { "node": ">=22.0.0" }`.

2. Реестр npm `https://registry.npmjs.org/opencode-mcp/latest` (получено 19.12.2026):
   - `repository.url = "git+https://github.com/AlaeddineMessadi/opencode-mcp.git"`
   - `author = { "name": "Alaeddine Messadi" }`, `_npmUser = "almessadi"`
   - `dist.shasum = "dbd7044b82603c137b8e35a5e7598cd212be4418"`
   - `dist.tarball = "https://registry.npmjs.org/opencode-mcp/-/opencode-mcp-4.0.0.tgz"`.

3. `shared\docs\TARGET_STACK.md` (строка 171) в списке источников указывает именно
   `AlaeddineMessadi/opencode-mcp`; отчёт миграции `shared\reports\migration-2x-20261218.md`
   фиксирует установку командой `npm install --prefix C:\PPLX_STACK\mcp4 opencode-mcp@4.0.0`.

## Расхождение

`shared\docs\PREFECT_ONLY.md` строка 51 ссылается на
`https://github.com/mageyuki/opencode-mcp/blob/HEAD/docs/configuration.md`.
Это **другой** репозиторий с тем же именем пакета. Фактический установленный пакет —
`AlaeddineMessadi/opencode-mcp`. Утверждение «профиль инструментов моста не является
границей безопасности» само по себе верно и для обоих пакетов (оно есть в документации
`AlaeddineMessadi/opencode-mcp`), но ссылка-источник в PREFECT_ONLY.md указывает не на тот
репозиторий.

В рамках подготовки пакета мы ничего не меняем в существующих документах (запрет задачи);
расхождение фиксируется здесь как факт для владельца.

## Правило для установки на laptop_2

Ставить строго `opencode-mcp@4.0.0` из npm (тот самый `AlaeddineMessadi/opencode-mcp`).
Не подменять пакетом `mageyuki/opencode-mcp` или любым иным одноимённым пакетом.
Фиксировать версию и сверять `shasum` npm-тарбола.
