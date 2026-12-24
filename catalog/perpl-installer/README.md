# perpl-installer (Prefect flow, by name)

## Назначение
Поток Prefect `perpl-installer` выполняет **prefect-фазу** переносимого установщика
`Perpl_onprem` на ноутбуке: после того как bootstrap-фаза (через `installer.cli`)
поставила Node/Python/Prefect, этот поток по имени выполняет шаги установки
OpenCode, opencode-mcp, mcp-proxy, применяет loopback-конфиг и (опционально)
включает ngrok-вход для MCP.

## Запуск
Только по имени через обёртку Prefect (аналог H2 `prefect-run.cmd` генерируется
в `bin/` на этапе bootstrap):

    <root>\bin\prefect-run.cmd flow perpl-installer --root <root>
    <root>\bin\prefect-run.cmd test perpl-installer

На H2 пакет — drop-in в `catalog\perpl-installer`.

## Фазы
- `bootstrap` (installer.cli, прямой запуск): node, python, prefect.
- `prefect` (этот поток): opencode, opencode-mcp, mcp-proxy, configure, ngrok.

Поток идемпотентен (пропускает уже выполненные шаги по журналу) и останавливается
на любом компоненте без доверенного доказательства подлинности (обхода нет).

## Импорт
Поток импортирует переносимый пакет `installer` из корня пакета (`parents[2]`),
поэтому после распаковки ZIP каталоги `installer/` и `catalog/perpl-installer/`
должны оставаться соседями относительно корня пакета.
