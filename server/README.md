# Perpl_onprem — серверная часть подключения H2 -> laptop_2

После того как владелец на ноутбуке запустил `bootstrap-access.ps1 -Apply` и передал на H2
(по отдельному доверенному каналу) **имя/адрес ngrok TCP** + **порт** + **отпечаток host key**,
подключение с H2 выполняется через `server\connect-laptop2.ps1`.

## Порядок (только после реальной проверки endpoint и host key)

1. Получить от ноутбука (доверенным каналом, НЕ по создаваемому SSH): `TargetHost`,
   `TargetPort` и отпечаток host key вида `SHA256:...`. Хост и порт выдаёт ngrok, и они
   регион-зависимые (фактически был `2.tcp.eu.ngrok.io:24316`).
2. Запустить:
   ```
   powershell -NoProfile -ExecutionPolicy Bypass -File .\server\connect-laptop2.ps1 `
     -TargetHost <ngrok host> -TargetPort <ngrok port> `
     -IdentityFile C:\PPLX_STACK\project\installer-lab\state\laptop2-access-20261219\perpl_laptop2_ed25519 `
     -KnownHostsFile C:\PPLX_STACK\project\installer-lab\state\known_hosts_laptop2 `
     -ExpectedFingerprint "SHA256:..."
   ```

## Гарантии

- Отпечаток host key **сверяется** с `-ExpectedFingerprint` до записи в `known_hosts`;
  при несовпадении — fail-closed (exit 4).
- Отдельный `known_hosts` (по умолчанию `state\known_hosts_laptop2`), не глобальный.
- `StrictHostKeyChecking=no` **не используется нигде**.
- Закрытый ключ используется только как `-IdentityFile`; его содержимое не читается
  и не выводится.

Подключение считается готовым только после реального `ssh` к `LAPTOP_02` и сверки host key.
