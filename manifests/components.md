# Манифест закрепляемых компонентов Perpl_onprem

Машиночитаемая версия — `manifests/components.json`; авторитетная для установщика —
встроенный манифест в `installer/manifest.py` (тот же состав, без H2-путей и секретов).
Совпадение зеркала с авторитетным манифестом проверяет тест
`tests/test_installer.py::TestManifest::test_components_json_mirrors_the_authoritative_manifest`:
правится зеркало только вместе с `installer/manifest.py`.

## Закреплённые версии и источники

| Компонент | Версия | Источник | Подлинность (integrity.method) |
|---|---|---|---|
| Node.js | 22.24.0 | nodejs.org (zip) | `sha256` (пин `4263b6f7…e3366`) |
| Python | 3.13.18 | python-build-standalone (GitHub, tar.gz) | `sha256` (пин `92289fa6…c212b`) |
| Prefect | 3.9.8 | PyPI | `pkg` (пин версии) |
| OpenCode | 2.6.4 | GitHub Releases `anomalyco/opencode` v2.6.4 | `sha256` (пин архива `7c414402…d7b760`) |
| opencode-mcp | 4.0.0 | npm → `AlaeddineMessadi/opencode-mcp` | `pkg` (пин 4.0.0, npm shasum `dbd7044b…be4418`) |
| mcp-proxy | 0.15.2 | `sparfenyuk/mcp-proxy` | `pkg` |
| ngrok | latest | ngrok.com/download | `manual`, необязательный |

## Политика подлинности

- `sha256` / `shasums-official` / `pkg` — проверяемо до исполнения.
- `none` — **непроверяемо** → установщик останавливается (обхода нет). Сейчас все
  обязательные компоненты имеют доверенное доказательство, поэтому `none` — чистая
  защитная ветка, а не путь по умолчанию.
- Зафиксированные значения: npm-тарбол `opencode-mcp@4.0.0`
  `shasum dbd7044b82603c137b8e35a5e7598cd212be4418` и переносимый CPython
  `sha256 92289fa6f7d1a60d0f2d16518af4e18061a6a2f9408876ff8b74a7c7e87c212b`.

## Происхождение (проверено)

- `opencode-mcp` = `AlaeddineMessadi/opencode-mcp` (не `mageyuki`) — см. `docs/opencode-mcp-origin.md`.
- `mcp-proxy` = `sparfenyuk/mcp-proxy`; остальное — официальные источники.

## Секреты

Ни токенов, ни ключей, ни паролей в манифесте и в пакете нет. authtoken ngrok и
MCP Bearer вводятся владельцем на месте (getpass, без эха/истории/логов) и хранятся
только через DPAPI; с сервера H2 ничего не копируется.
