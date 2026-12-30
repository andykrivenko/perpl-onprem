"""Задача Е: ворота тестов Node в tools идут на Windows с Node 22.

Набор в tools написан на встроенном node:test, внешних зависимостей нет, поэтому
ворота — только установка Node и запуск. Здесь закреплено, что проверка не уедет
на ubuntu, где проверки путей и обёрток .cmd смысла не имеют, что версия Node
закреплена 22, и что шаблон запуска стоит в кавычках: на Node 22 шаблон
разворачивает сам node:test, а путь каталогом (node --test tools/) он не
принимает и падает с "Could not find".
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "node-tests.yml"
TOOLS = ROOT / "tools"


class TestNodeToolsWorkflow(unittest.TestCase):
    def text(self) -> str:
        return WORKFLOW.read_text(encoding="utf-8-sig")

    def test_workflow_exists_and_has_a_readable_name(self):
        self.assertTrue(WORKFLOW.is_file(), "ворот тестов Node нет в репозитории")
        self.assertIn("name: node-tools-tests", self.text())

    def test_runs_on_windows_and_never_on_ubuntu(self):
        t = self.text()
        self.assertIn("runs-on: windows-latest", t)
        self.assertNotIn("runs-on: ubuntu", t, "набор проверяет пути и .cmd, ubuntu не подходит")

    def test_node_version_is_pinned_to_22(self):
        t = self.text()
        self.assertIn("uses: actions/setup-node@v4", t)
        self.assertIn("node-version: '22'", t)

    def test_the_run_line_keeps_the_mandatory_quotes(self):
        t = self.text()
        self.assertIn('run: node --test "tools/*.test.js"', t)
        self.assertNotIn("run: node --test tools/", t, "путь каталогом на Node 22 не работает")
        runs = [ln.strip() for ln in t.splitlines() if ln.strip().startswith("run:")]
        self.assertEqual(len(runs), 1, runs)

    def test_there_are_no_external_dependencies_to_install(self):
        t = self.text()
        for forbidden in ("npm ci", "npm install", "npm test", "yarn", "pnpm"):
            self.assertNotIn(forbidden, t, f"набору не нужна установка зависимостей: {forbidden}")
        self.assertFalse((ROOT / "package.json").exists(), "package.json в репозитории не нужен")

    def test_the_gate_runs_on_pull_requests_and_on_main(self):
        t = self.text()
        self.assertIn("pull_request:", t)
        self.assertIn("branches: [main]", t)

    def test_the_suite_it_gates_is_not_empty(self):
        files = sorted(TOOLS.glob("*.test.js"))
        self.assertGreaterEqual(len(files), 30, f"файлов проверок в tools: {len(files)}")
        self.assertIn("docs-registry-check.test.js", [p.name for p in files])
        # Проверка не должна закрепить чужой шаблон: имя шаблона одно и то же.
        self.assertIsNotNone(re.search(r"tools/\*\.test\.js", self.text()))


if __name__ == "__main__":
    unittest.main()
