# Официальные требования Perplexity (MCP-коннектор)

Собрано 19.12.2026. Разделяем два разных продукта Perplexity, чтобы не перепутать:

1. **Perplexity API Platform** (`api.perplexity.ai`, API-ключи) — НЕ то, что нужно для
   нашего маршрута. Документация: https://docs.perplexity.ai (проверено 19.12.2026).
2. **Perplexity Computer / коннектор MCP** — клиент, который подключается к стороннему
   удалённому MCP-серверу. Это и есть клиентская сторона нашего стека
   (Perplexity → MCP → OpenCode).

## Требования коннектора (факты)

- Подключение идёт к **удалённому** MCP-серверу по **HTTPS URL**.
- Транспорт: **Streamable HTTP** (текущий) или SSE.
- Авторизация: **Bearer-токен** (`Authorization: Bearer <token>`) — подтверждено живым
  коннектором на H2-BR-SRV (`shared\docs\TARGET_STACK.md`, параметр `MCP_PROXY_AUTH_TOKEN`).
- Обязательные заголовки запроса: `Content-Type: application/json` и
  `Accept: application/json, text/event-stream` (см. `shared\docs\MINI_ACCESS.md`).
- Путь в UI (по TARGET_STACK.md): Plugins → Add custom → Add MCP connector → Remote →
  HTTPS URL → Streamable HTTP/SSE → авторизация.

## Что это значит для laptop_2

- Коннектор Perplexity будет указывать на HTTPS-URL, который на laptop_2 публикует ngrok
  (dev domain `*.ngrok-free.app` + путь MCP) либо отдельно согласованный вариант.
- Bearer-токен MCP-входа создаёт владелец на laptop_2, хранит в переменной окружения/DPAPI
  и передаёт коннектору; в артефакты он не попадает и с сервера не копируется.
- Пересечение с ngrok: ngrok официально подтверждает, что Streamable HTTP «работает» для
  удалённых AI-клиентов, а bearer-токен подходит клиентам, умеющим слать заголовок
  (Perplexity умеет).

## Ограничение исследования

Официальная документация `docs.perplexity.ai` описывает API-платформу; отдельной страницы
про UI-коннектор «Add MCP connector» в ней не найдено (проверено 19.12.2026 по индексу
`llms.txt`). Требования коннектора выше опираются на проверенный фактами документ
`shared\docs\TARGET_STACK.md` (сверка 28 утверждений от 18.12.2026) и на официальную
страницу ngrok о подключении MCP к AI-клиентам.
