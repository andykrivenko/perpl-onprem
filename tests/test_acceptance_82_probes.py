"""Три пробы приёмки 8.2 по правкам аудита 30.12.2026.

W82-06 идёт на защищённую точку API, а не на /api/health; W82-08 с токеном
выполняет рукопожатие MCP initialize с заголовком Accept; W82-11 разбирает
ответ пробы ключа по кодам ok= и счётчику vault:true, а не по словам.
Проверки текстовые, по коду модуля и чек-листу: живой прогон идёт в окне FOK.
"""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "installer" / "fok" / "modules" / "91-acceptance-82.ps1"
CHECKLIST = ROOT / "installer" / "fok" / "acceptance-8.2-checklist.json"
CHECKLIST_MD = ROOT / "installer" / "fok" / "acceptance-8.2-checklist.md"


def module_text() -> str:
    return MODULE.read_text(encoding="utf-8-sig")


def block(start: str, end: str) -> str:
    text = module_text()
    head = text.index(start)
    return text[head:text.index(end, head)]


def criterion(cid: str) -> dict:
    data = json.loads(CHECKLIST.read_text(encoding="utf-8"))
    return next(c for c in data["criteria"] if c["id"] == cid)


class TestPrefectProbe(unittest.TestCase):
    def test_w82_06_probes_protected_endpoint(self):
        part = block("# --- W82-06", "# --- W82-07")
        self.assertIn("http://127.0.0.1:4200/api/flow_runs?limit=1", part)
        self.assertIn("prefect_open_without_auth:", part)

    def test_w82_06_health_is_a_note_not_a_fault(self):
        part = block("# --- W82-06", "# --- W82-07")
        health = [ln for ln in part.splitlines() if "api/health" in ln and not ln.lstrip().startswith("#")]
        self.assertEqual(len(health), 1, health)
        self.assertIn("$rh", health[0])
        self.assertIn("health_liveness:", part)
        self.assertIn("health_code = $rh.code", part)
        self.assertNotIn("$f6 += 'prefect_open_without_auth:200'", part)

    def test_w82_06_checklist_matches_the_module(self):
        crit = criterion("W82-06")
        self.assertEqual(crit["target"], "http://127.0.0.1:4200/api/flow_runs?limit=1")
        self.assertIn("/api/health", crit["expect"])
        row = [ln for ln in CHECKLIST_MD.read_text(encoding="utf-8").splitlines()
               if ln.startswith("| W82-06 |")]
        self.assertEqual(len(row), 1)
        self.assertIn("/api/health", row[0])


class TestPublicPathHandshake(unittest.TestCase):
    def test_w82_08_with_token_does_a_handshake(self):
        part = block("# --- W82-08", "# --- W82-09")
        self.assertIn("'Accept' = 'application/json, text/event-stream'", part)
        self.assertIn('"method":"initialize"', part)
        self.assertIn("Invoke-Perpl82Mcp -Uri $uri -Headers $h8 -Body $init8", part)

    def test_w82_08_with_token_is_not_a_plain_get(self):
        part = block("# --- W82-08", "# --- W82-09")
        self.assertNotIn("Invoke-Perpl82Web -Uri $uri -Headers $h8", part)
        self.assertIn("public_status_with_token:no_result", part)

    def test_w82_08_checklist_matches_the_module(self):
        crit = criterion("W82-08")
        self.assertIn("initialize", crit["what"])
        self.assertIn("заголовком Accept", crit["target"])
        self.assertIn("public_status_with_token:no_result", crit["fail_codes"])


class TestKeyProbeParsing(unittest.TestCase):
    def test_w82_11_reads_codes_not_words(self):
        part = block("# --- W82-11", "# --- Отчёт окна")
        self.assertIn("ok=True", part)
        self.assertIn("$readCount +=", part)
        self.assertIn("$_.Value.vault", part)
        self.assertNotIn("(?i)vault|agentsecrets", part)
        self.assertNotIn("llaves", part)

    def test_w82_11_takes_every_keyprobe_line(self):
        part = block("# --- W82-11", "# --- Отчёт окна")
        self.assertIn("foreach ($pl in $probeLines)", part)
        self.assertNotIn("Select-Object -First 1)[0]", part.split("probeLines", 1)[1])

    def test_w82_11_breakage_is_told_apart_from_owner_login(self):
        part = block("# --- W82-11", "# --- Отчёт окна")
        failed = part.index("probe_failed:")
        owner = part.index("owner_vault_login_absent")
        self.assertLess(failed, owner)

    def test_w82_11_checklist_matches_the_module(self):
        crit = criterion("W82-11")
        self.assertIn("vault:true", crit["expect"])
        self.assertIn("ok=True", crit["expect"])

    def test_w82_09_names_the_engine_config_state(self):
        # Наблюдение приёмки: состояние целевой конфигурации движка берётся из
        # живого перечня источников GET /api/config, а не из файла установки,
        # который движок не читает (блокер 2 P4E 30.12.2026). Красным оно не
        # считается: конфигурацию ставит шаг 09-engine и падает сам, если
        # запрета нет.
        part = block("# --- W82-09", "# --- W82-10")
        self.assertIn("Invoke-Perpl82Web -Uri 'http://127.0.0.1:4096/api/config'", part)
        self.assertIn("$doc9[0].info.permissions", part)
        self.assertIn("ProgramData", part)
        self.assertNotIn("Join-Path $script:Root 'config\\opencode.jsonc'", part, "файл установки движок не читает")
        self.assertIn("engine_config=", part)
        self.assertIn("engine_config = $cfgShell", part)
        self.assertNotIn("$f9 += 'engine_config", part, "наблюдение не делает критерий красным")

    def test_w82_09_reads_the_shell_ban_as_a_pair(self):
        # Запрет и разрешение берутся связками «действие, ресурс, эффект»:
        # слово shell само по себе ничего не доказывает. Источник связок —
        # разобранные permissions из живого ответа движка.
        part = block("# --- W82-09", "# --- W82-10")
        self.assertIn("if ([string]$perm9.action -ne 'shell') { continue }", part)
        self.assertIn("if ([string]$perm9.resource -eq '*' -and [string]$perm9.effect -eq 'deny')", part)
        self.assertIn("if (([string]$perm9.resource) -match 'prefect-run\\.cmd' -and [string]$perm9.effect -eq 'allow')", part)
        for state in ("closed", "closed_for_all", "open"):
            self.assertIn("'" + state + "'", part)

    def test_w82_07_uses_the_live_engine_session_api(self):
        # Живая проба 30.12.2026: /session отвечает 405, сессия открывается
        # POST /api/session под базовой авторизацией, сообщение — /prompt,
        # ответ — список сообщений. Приёмка шла по неверному пути и сессии не
        # создавала.
        part = block("# --- W82-07", "# --- W82-08")
        self.assertIn("Invoke-Perpl82Web -Uri 'http://127.0.0.1:4096/api/session' -Headers $h7 -Method 'POST'", part)
        self.assertIn("Read-PerplSecretValue -Name 'OPENCODE_SERVER_PASSWORD'", part)
        self.assertIn("http://127.0.0.1:4096/api/session/' + $sid + '/prompt'", part)
        self.assertIn("http://127.0.0.1:4096/api/session/' + $sid + '/message'", part)
        self.assertNotIn("-Uri 'http://127.0.0.1:4096/session'", part)


if __name__ == "__main__":
    unittest.main()
