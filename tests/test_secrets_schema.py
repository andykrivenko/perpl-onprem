"""Задача Н: миграции AgentSecrets и готовность по схеме.

Проверки текстовые, по коду модулей: живой прогон идёт в окне FOK.
Смысл: база хранилища получает схему до создания службы Api, готовность
доказывается наличием ключевых таблиц, а не открытым портом, и приёмка
проверяет те же таблицы прямой выборкой.
"""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECRETS = ROOT / "installer" / "fok" / "modules" / "07-secrets.ps1"
ACCEPTANCE = ROOT / "installer" / "fok" / "modules" / "91-acceptance-82.ps1"
CHECKLIST = ROOT / "installer" / "fok" / "acceptance-8.2-checklist.json"


def secrets_text() -> str:
    raw = SECRETS.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf"), "модуль 07 обязан быть без BOM"
    raw.decode("ascii")  # модуль 07 обязан быть чистым ASCII
    return raw.decode("utf-8")


def acceptance_part(start: str, end: str) -> str:
    text = ACCEPTANCE.read_text(encoding="utf-8-sig")
    head = text.index(start)
    return text[head:text.index(end, head)]


class TestMigrationStep(unittest.TestCase):
    def test_migrate_runs_after_the_database_read_back(self):
        t = secrets_text()
        db_proven = t.index("database $dbName is absent after the create step")
        migrate = t.index("migrate --noinput")
        services = t.index("# 6) AgentSecretsApi and AgentSecretsOpaque")
        self.assertLess(db_proven, migrate)
        self.assertLess(migrate, services)

    def test_command_is_fixed_and_names_manage_py(self):
        t = secrets_text()
        self.assertIn("$managePy = Join-Path $apiSrc 'manage.py'", t)
        self.assertIn("migrate --noinput", t)
        self.assertIn("$apiPy = Join-Path $apiVenv 'Scripts\\python.exe'", t)
        self.assertIn("-WorkingDirectory $apiSrc", t)

    def test_a_missing_manage_py_stops_the_step(self):
        t = secrets_text()
        self.assertIn("manage.py is absent:", t)
        self.assertIn("Api interpreter is absent:", t)

    def test_the_password_travels_only_in_the_child_environment(self):
        t = secrets_text()
        migrate_lines = [ln for ln in t.splitlines() if "Invoke-PerplProcess" in ln and "migrateArgs" in ln]
        self.assertEqual(len(migrate_lines), 1, migrate_lines)
        self.assertIn("-Secret $dbPassword", migrate_lines[0])
        self.assertNotIn("$dbPassword", " ".join(
            ln for ln in t.splitlines() if "migrateArgs =" in ln
        ))
        self.assertIn("'POSTGRES_PASSWORD' = $dbPassword", t)

    def test_the_schema_is_read_back_after_migrate(self):
        t = secrets_text()
        self.assertIn("Api database schema is incomplete after migrate", t)
        self.assertIn("$requiredTables = @(", t)
        for table in ("django_migrations", "projects", "secrets", "secret_versions",
                      "workspaces", "agent_tokens", "audit_logs"):
            self.assertIn("'" + table + "'", t, table)
        self.assertIn("$result.api_schema", t)


class TestReadinessBySchema(unittest.TestCase):
    def step8(self) -> str:
        t = secrets_text()
        return t[t.index("# 8) Start of the two services"):]

    def test_api_readiness_is_proven_by_tables_not_by_a_port(self):
        part = self.step8()
        api = part.index("if ($n -eq 'AgentSecretsApi')")
        tcp = part.index("TcpClient")
        self.assertLess(api, tcp, "ветка Api идёт первой, порт проверяется только у Opaque")
        branch = part[api:tcp]
        self.assertIn("$requiredTables", branch)
        self.assertIn("Invoke-PerplPsqlScript", branch)
        self.assertIn("$ready[$n] = ('schema '", branch)
        self.assertIn("A listening port is not a ready vault", branch)

    def test_the_opaque_service_keeps_its_port_probe(self):
        part = self.step8()
        tail = part[part.index("} else {"):]
        self.assertIn("TcpClient", tail)
        self.assertIn("$ready[$n] = 'tcp'", tail)


class TestAcceptanceCriterion(unittest.TestCase):
    def test_the_check_is_registered_once(self):
        text = ACCEPTANCE.read_text(encoding="utf-8-sig")
        self.assertEqual(text.count("$checks['W82-13']"), 1)

    def test_it_reads_the_same_tables(self):
        part = acceptance_part("# --- W82-13", "# --- Отчёт окна ---")
        for table in ("django_migrations", "projects", "secrets", "secret_versions",
                      "workspaces", "agent_tokens", "audit_logs"):
            self.assertIn("'" + table + "'", part, table)
        self.assertIn("django_migrations;", part)
        self.assertIn("Get-PerplApiDatabaseSetting", part)

    def test_the_password_is_not_printed(self):
        part = acceptance_part("# --- W82-13", "# --- Отчёт окна ---")
        self.assertIn("Read-PerplSecretValue -Name 'POSTGRES_PASSWORD'", part)
        self.assertIn("-Secret $pw13", part)
        self.assertIn("-Arguments $args13", part)
        args_lines = [ln for ln in part.splitlines() if "$args13 =" in ln]
        self.assertEqual(len(args_lines), 1, args_lines)
        self.assertNotIn("pw13", args_lines[0])
        self.assertIn("'PGPASSWORD' = $pw13", part)

    def test_the_checklist_carries_the_criterion(self):
        data = json.loads(CHECKLIST.read_text(encoding="utf-8"))
        crit = next(c for c in data["criteria"] if c["id"] == "W82-13")
        part = acceptance_part("# --- W82-13", "# --- Отчёт окна ---")
        for code in crit["fail_codes"]:
            self.assertIn(code.split(":", 1)[0], part, code)


if __name__ == "__main__":
    unittest.main()
