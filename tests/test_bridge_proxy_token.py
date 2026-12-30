"""Мост получает собственный токен прокси: шаг 09 читает секрет из хранилища узла.

Без переменной MCP_PROXY_AUTH_TOKEN проба моста без токена отвечает 406, а сторож
считает живым только 200, 401, 403 и 405: живой мост перезапускался бы до пяти
раз в час, а проверка сторожа в приёмке уходила бы в красный и откатывала всю
установку. Тесты закрепляют правку: шаг задаёт переменную из того же секрета,
что шаг 11 кладёт в политику, значение в отчёт не попадает, сторож считает 401
живым ответом.
"""

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def module_text(name: str) -> str:
    return (ROOT / "installer" / "fok" / "modules" / name).read_text(encoding="utf-8-sig")


class TestBridgeProxyToken(unittest.TestCase):
    """Шаг 09-bridge задаёт мосту MCP_PROXY_AUTH_TOKEN из хранилища узла."""

    def test_bridge_reads_the_bridge_secret_from_the_node_store(self):
        t = module_text("09-bridge.ps1")
        self.assertIn("$tokenName = [string]$cfg.secrets.bridge_token", t)
        self.assertIn("$tokenValue = Read-PerplSecretValue -Name $tokenName", t)

    def test_bridge_gives_the_token_to_the_service_environment(self):
        t = module_text("09-bridge.ps1")
        self.assertIn("$vars['MCP_PROXY_AUTH_TOKEN'] = $tokenValue", t)
        self.assertLess(t.index("$vars['MCP_PROXY_AUTH_TOKEN'] = $tokenValue"), t.index("Set-PerplNssmEnvironment"))

    def test_bridge_stops_without_the_secret_before_touching_the_service(self):
        t = module_text("09-bridge.ps1")
        self.assertIn("секрет моста $tokenName отсутствует в хранилище", t)
        self.assertIn("406", t)
        self.assertLess(t.index("секрет моста $tokenName отсутствует в хранилище"), t.index("Set-PerplNssmEnvironment"))

    def test_bridge_refuses_a_config_without_the_secret_name(self):
        t = module_text("09-bridge.ps1")
        self.assertIn("installer config has no secrets.bridge_token", t)
        self.assertLess(t.index("installer config has no secrets.bridge_token"), t.index("Set-PerplNssmEnvironment"))

    def test_report_keeps_name_and_length_only(self):
        t = module_text("09-bridge.ps1")
        self.assertIn("$result.proxy_token_name = $tokenName", t)
        self.assertIn("$result.proxy_token_length = $tokenValue.Length", t)
        self.assertNotIn("proxy_token_value", t)
        self.assertNotIn("Write-Host $tokenValue", t)
        self.assertNotIn("Write-Output $tokenValue", t)

    def test_bridge_and_tunnel_share_one_secret_name(self):
        # Шаг 11 кладёт тот же секрет в политику ngrok; имя берётся из одного поля.
        self.assertIn("$tokenName = [string]$cfg.secrets.bridge_token", module_text("11-tunnel.ps1"))
        example = json.loads((ROOT / "config" / "example.json").read_text(encoding="utf-8"))
        self.assertEqual(example["secrets"]["bridge_token"], "MCP_BEARER")

    def test_watchdog_counts_401_as_a_live_bridge(self):
        t = (ROOT / "tools" / "watchdog-fok.ps1").read_text(encoding="utf-8-sig")
        line = [l for l in t.splitlines() if "perpl-bridge" in l and "alive" in l][0]
        self.assertIn("(200, 401, 403, 405)", line)
        self.assertIn("401 без токена = жив", t)


if __name__ == "__main__":
    unittest.main()
