"""База планировщика: схема доказывается чтением файла, а не ответом службы.

Поручение архитектора П24 от 30.12.2026: миграция как шаг установки, успех
подтверждается перечнем появившихся таблиц против ожидаемого списка, ответ
службы успехом не считается. Схему базы планировщика создаёт сам Prefect при
старте службы (миграции Alembic на старте, `migrate_on_start` по умолчанию
включён), поэтому отдельного шага миграции нет — есть шаг доказательства:
модуль 08 читает файл базы инструментом tools/prefect-db-schema.py и сверяет
перечень таблиц и версию схемы.

Проверки инструмента настоящие: они создают временную базу SQLite и запускают
скрипт интерпретатором этой машины. Проверки модуля и сборщика читают файлы:
без PowerShell живой прогон шага невозможен, а текстовые утверждения падают при
откате правки.
"""

import json
import pathlib
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "prefect-db-schema.py"
MODULE = ROOT / "installer" / "fok" / "modules" / "08-prefect.ps1"
BUILDER = ROOT / "tools" / "build-fok-package.ps1"


def run_tool(path):
    """Запустить инструмент и вернуть (код, разобранный отчёт, сырой вывод)."""
    proc = subprocess.run(
        [sys.executable, str(TOOL), str(path)],
        capture_output=True,
        text=True,
        timeout=120,
    )
    raw = proc.stdout.strip()
    report = json.loads(raw) if raw else None
    return proc.returncode, report, raw


def make_db(path, tables, revision=None):
    """Создать базу SQLite с перечнем таблиц и, если задано, версией схемы."""
    con = sqlite3.connect(str(path))
    try:
        for name in tables:
            con.execute('CREATE TABLE "' + name + '" (id integer primary key)')
        if revision is not None:
            con.execute("CREATE TABLE alembic_version (version_num varchar(32) not null)")
            con.execute("INSERT INTO alembic_version (version_num) values (?)", (revision,))
        con.commit()
    finally:
        con.close()


class ToolReadsSchemaTests(unittest.TestCase):
    def test_reports_tables_and_revision(self):
        # Отчёт обязан нести перечень таблиц и версию схемы: по ним установщик
        # решает, мигрирована база или пустая.
        with tempfile.TemporaryDirectory() as d:
            db = pathlib.Path(d) / "prefect.db"
            make_db(db, ["flow", "flow_run", "log"], revision="80b8c25269b8")
            code, report, _ = run_tool(db)
        self.assertEqual(code, 0)
        self.assertTrue(report["exists"])
        self.assertEqual(sorted(report["tables"]), ["alembic_version", "flow", "flow_run", "log"])
        self.assertEqual(report["alembic_version"], "80b8c25269b8")

    def test_missing_file_is_reported_not_crashed(self):
        # Отсутствие файла — состояние с кодом 3 и причиной, а не трейс: установщик
        # обязан назвать путь в отказе, а не падать на разборе пустого вывода.
        with tempfile.TemporaryDirectory() as d:
            db = pathlib.Path(d) / "absent.db"
            code, report, _ = run_tool(db)
        self.assertEqual(code, 3)
        self.assertFalse(report["exists"])
        self.assertEqual(report["error"], "missing")

    def test_empty_base_has_no_tables(self):
        # Пустая база — ровно тот случай, который раньше проходил молча: служба
        # отвечает, а таблиц нет. Отчёт обязан показать пустой перечень.
        with tempfile.TemporaryDirectory() as d:
            db = pathlib.Path(d) / "prefect.db"
            make_db(db, [])
            code, report, _ = run_tool(db)
        self.assertEqual(code, 0)
        self.assertEqual(report["tables"], [])
        self.assertIsNone(report["alembic_version"])

    def test_bad_arguments_exit_two(self):
        proc = subprocess.run([sys.executable, str(TOOL)], capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 2)


class ModuleProvesSchemaTests(unittest.TestCase):
    def setUp(self):
        self.text = MODULE.read_text(encoding="utf-8", errors="replace")

    def test_module_reads_database_file_with_shipped_tool(self):
        # Инструмент едет в пакете и вызывается интерпретатором окружения Prefect:
        # без файла проверка невозможна, поэтому отсутствие — остановка шага.
        self.assertIn(r"tools\prefect-db-schema.py", self.text)
        self.assertIn("scheduler database probe is absent", self.text)
        self.assertIn(r"releases\prefect-venv\Scripts\python.exe", self.text)

    def test_module_stops_on_missing_tables(self):
        # Красный путь: неполная схема останавливает шаг и называет пропавшие
        # таблицы. Ответ службы доказательством не считается — это сказано в тексте.
        self.assertIn("scheduler database schema is incomplete", self.text)
        self.assertIn("The answer of the service is not proof of the schema.", self.text)

    def test_module_checks_alembic_head(self):
        # Версия схемы сверяется с головой закреплённой версии Prefect: иначе
        # база, мигрированная другой версией продукта, прошла бы молча.
        self.assertIn("$expectedRevision = '80b8c25269b8'", self.text)
        self.assertIn("scheduler database is at schema revision", self.text)

    def test_required_table_list_names_core_objects(self):
        # Перечень обязательных таблиц — устойчивое ядро схемы: прогон, задача,
        # развёртывание, пул, журнал, артефакт, переменная, конфигурация.
        for name in ("alembic_version", "flow_run", "task_run", "deployment",
                     "work_pool", "work_queue", "block_document", "log", "artifact",
                     "variable", "configuration"):
            self.assertIn("'" + name + "'", self.text, "нет обязательной таблицы " + name)

    def test_result_carries_schema_evidence(self):
        # Отчёт установки несёт доказательство: сколько таблиц видно, сколько
        # обязательных и на какой версии схемы стоит база.
        self.assertIn("$result.scheduler_schema", self.text)
        self.assertIn("revision = $revision", self.text)


class PackageCarriesProbeTests(unittest.TestCase):
    def test_builder_ships_schema_probe(self):
        # Пакет обязан нести инструмент: установка на узле без него не докажет
        # схему, и шаг остановится на отсутствии файла.
        text = BUILDER.read_text(encoding="utf-8", errors="replace")
        self.assertIn("'prefect-db-schema.py'", text)


if __name__ == "__main__":
    unittest.main()
