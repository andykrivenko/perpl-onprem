# Обновление mcp-proxy 0.15.2 → 0.15.4: оценка

Дата 2026-12-28. Вывод: обновлять можно, ломающих изменений для нашего запуска
не найдено. Закреплённая версия в этой ветке не менялась.

## Что изменилось

- [0.15.3](https://github.com/sparfenyuk/mcp-proxy/releases/tag/v0.15.3), 21.12.2026:
  восстановление клиентского StreamableHTTP-соединения, скрытие адресов в журнале,
  строгая проверка порта и имён серверов.
- [0.15.4](https://github.com/sparfenyuk/mcp-proxy/releases/tag/v0.15.4), 24.12.2026:
  передача прогресса для prompts и resources, необязательные `--no-json-response`,
  `--session-idle-timeout`, `--max-sessions`, закрытие дочернего процесса по SIGTERM.

## Совместимость с нашим мостом

- Python 3.10+ и MCP SDK 1.x поддерживаются, ответы по умолчанию и пути прежние —
  это прямо указано в [описании 0.15.4](https://github.com/sparfenyuk/mcp-proxy/releases/tag/v0.15.4).
- Объявленные зависимости [0.15.2](https://pypi.org/pypi/mcp-proxy/0.15.2/json) и
  [0.15.4](https://pypi.org/pypi/mcp-proxy/0.15.4/json) одинаковы. При чистой
  установке списки пакетов различались только самим mcp-proxy.
- Аргументы из `bin/start-mcp-bridge.cmd` приняты без изменений.
- Новые отказы касаются порта вне 0–65535, повторных имён `--named-server` и пустых
  Basic-реквизитов. Мост ничего из этого не использует.

## Проверка запуском

Linux, Python 3.14, Node 20, настоящий opencode-mcp 4.0.0, без движка OpenCode:

| Проверка | 0.15.2 | 0.15.4 |
|---|---|---|
| Запрос без токена | 401, realm mcp-proxy | 401, realm mcp-proxy |
| initialize с токеном | 200, application/json | 200, application/json |
| tools/list | 67 | 67, ответ побайтно тот же |
| Вызов opencode_health | ответ получен (движок недоступен) | ответ получен (движок недоступен) |
| Процесс node после SIGTERM | остался | закрыт |

Последнее улучшение на Windows не действует: в
[коде 0.15.4](https://github.com/sparfenyuk/mcp-proxy/blob/v0.15.4/src/mcp_proxy/mcp_server.py)
обработчик SIGTERM для win32 отключён.

## Чего проверка не доказывает

Не проверены Windows, служба nssm, Node 22.24.0, ngrok и работа с живым движком.
Версия 0.15.4 вышла за четыре дня до оценки, опыта эксплуатации мало.

## Как обновлять

1. Сменить версию в `installer/manifest.py`, `manifests/components.json`,
   `manifests/components.md` и `README.md`. SHA256 wheel 0.15.4 в `installer/manifest.py`:
   `fff7eddd2de9299d14820350633b61eff69c77806325135944513572dfcbc9bb`
   ([PyPI](https://pypi.org/pypi/mcp-proxy/0.15.4/json)).
2. На узле поставить новую версию в отдельное окружение рядом со старым, проверить
   на свободном порту и только затем переключить службу. Откат — прежний путь.
3. Новые флаги при обновлении не включать, чтобы не смешивать два изменения.
