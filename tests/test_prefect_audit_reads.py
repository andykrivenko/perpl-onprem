"""Чтение сервера Prefect без текстовых таблиц и без limit больше 200 (D58, D59).

D58: шаг 08 искал пул разбором таблицы `prefect work-pool ls`. Таблица
форматируется под ширину терминала, и при 80 колонках имя обрезается
(«perpl-proc…»), поэтому шаг краснел на существующем пуле. Пул обязан читаться
JSON-разборщиком tools/prefect-deployments.py.

D59: tools/prefect-deployments.py запрашивал read_deployments(limit=500), а сервер
Prefect 3.9.8 отвечает 422 на предел больше 200. Это ломало registered, delete
(откат) и ворота W82-12. Чтение обязано идти страницами по 200.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE_08 = ROOT / "installer" / "fok" / "modules" / "08-prefect.ps1"
TOOL = ROOT / "tools" / "prefect-deployments.py"


def _load_tool():
    spec = importlib.util.spec_from_file_location("pd_audit_reads", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _pwsh() -> str | None:
    import shutil

    found = shutil.which("pwsh")
    if found:
        return found
    fallback = Path("/tmp/pwsh/pwsh")
    return str(fallback) if fallback.exists() else None


def _run_ps(source: str) -> str:
    pwsh = _pwsh()
    if not pwsh:
        raise unittest.SkipTest("pwsh не найден в окружении")
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "harness.ps1"
        script.write_text(source, encoding="utf-8-sig")
        done = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)],
            capture_output=True,
            text=True,
            timeout=180,
        )
        return done.stdout + done.stderr


def _module_08_function(name: str) -> str:
    text = MODULE_08.read_bytes().decode("ascii")
    declaration = "function " + name + " {"
    assert declaration in text, "нет функции " + name
    start = text.index(declaration)
    rest = text[start + 1 :]
    end = rest.find("\nfunction ")
    if end < 0:
        end = rest.find("\nInvoke-PerplStep ")
    if end < 0:
        end = len(rest)
    return text[start : start + 1 + end]


class NotUnderPool(Exception):
    """Имя класса повторяет то, что клиент Prefect бросает на отсутствующий пул."""


NotUnderPool.__name__ = "ObjectNotFound"


class _FakeClient:
    def __init__(self, deployments=None, pool=None, pool_error=None):
        self.deployments = list(deployments or [])
        self.pool = pool
        self.pool_error = pool_error
        self.limits = []
        self.offsets = []
        self.deleted = []

    async def read_deployments(self, limit=None, offset=None):
        self.limits.append(limit)
        self.offsets.append(offset or 0)
        start = offset or 0
        return self.deployments[start : start + limit]

    async def read_work_pool(self, name):
        if self.pool_error is not None:
            raise self.pool_error
        return self.pool

    async def delete_deployment(self, deployment_id):
        self.deleted.append(deployment_id)


class _FakeContext:
    def __init__(self, client):
        self.client = client

    async def __aenter__(self):
        return self.client

    async def __aexit__(self, *exc):
        return False


class PoolJsonReaderTests(unittest.TestCase):
    """D58: пул читается JSON-разборщиком, отсутствие пула — данные, а не отказ."""

    def test_prefect_step_does_not_parse_the_cli_table(self) -> None:
        text = MODULE_08.read_bytes().decode("ascii")
        self.assertNotIn("work-pool ls", text, "таблица CLI не может быть источником истины о пуле")
        function = _module_08_function("Get-PerplWorkPoolState")
        self.assertIn('" pool ', function)
        self.assertIn("ConvertFrom-Json", function)
        self.assertIn("$state.exists", _module_08_function("Ensure-PerplWorkPool"))

    def test_pool_read_uses_the_prefect_interpreter_and_the_tool(self) -> None:
        text = MODULE_08.read_bytes().decode("ascii")
        self.assertIn(
            "Ensure-PerplWorkPool -PrefectExe $prefectExe -PythonExe $venvPy -ToolPath $poolTool",
            text,
        )

    def test_acceptance_reads_the_absence_flag_of_the_pool(self) -> None:
        text = (ROOT / "installer" / "fok" / "modules" / "91-acceptance-82.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("-not [bool]$poolState.exists", text)
        self.assertIn("worker_pool_absent:", text)

    def test_missing_pool_is_data_not_a_failure(self) -> None:
        tool = _load_tool()
        client = _FakeClient(pool_error=NotUnderPool("work pool 'perpl-process' not found"))
        tool._client_module = lambda: (lambda: _FakeContext(client))
        state = asyncio.run(tool.pool_state("perpl-process"))
        self.assertEqual(state["name"], "perpl-process")
        self.assertFalse(state["exists"])

    def test_existing_pool_is_reported_with_its_type(self) -> None:
        tool = _load_tool()

        class Pool:
            name = "perpl-process"
            type = "process"
            is_paused = False

        client = _FakeClient(pool=Pool())
        client.read_workers_for_work_pool = lambda name: _completed([])
        tool._client_module = lambda: (lambda: _FakeContext(client))
        state = asyncio.run(tool.pool_state("perpl-process"))
        self.assertTrue(state["exists"])
        self.assertEqual(state["type"], "process")

    def test_step_creates_only_an_absent_pool_and_proves_it_by_the_same_reader(self) -> None:
        source = (
            "$script:CreateCalls = 0\n"
            "$script:State = '{\"name\":\"perpl-process\",\"exists\":false,\"type\":\"\",\"is_paused\":false,\"workers\":[]}'\n"
            "function Invoke-PerplProcess { param($FilePath, $Arguments, $WorkingDirectory, $TimeoutSec, $Environment, $Secret) "
            "if ($Arguments -like '*work-pool create*') { $script:CreateCalls = $script:CreateCalls + 1; "
            "$script:State = '{\"name\":\"perpl-process\",\"exists\":true,\"type\":\"process\",\"is_paused\":false,\"workers\":[]}' }; "
            "return [pscustomobject]@{ exit = 0; stdout = $script:State; stderr = '' } }\n"
            + _module_08_function("Get-PerplWorkPoolState")
            + "\n"
            + _module_08_function("Ensure-PerplWorkPool")
            + "\n"
            "$client = @{ variables = @{}; secret = @() }\n"
            "$absent = Ensure-PerplWorkPool -PrefectExe 'prefect.exe' -PythonExe 'python.exe' -ToolPath 'tool.py' -PoolName 'perpl-process' -WorkingDirectory '.' -Client $client\n"
            "Write-Output ('ABSENT_CREATED=' + $absent.created + '|TYPE=' + $absent.type)\n"
            "Write-Output ('CREATE_CALLS=' + $script:CreateCalls)\n"
            "$present = Ensure-PerplWorkPool -PrefectExe 'prefect.exe' -PythonExe 'python.exe' -ToolPath 'tool.py' -PoolName 'perpl-process' -WorkingDirectory '.' -Client $client\n"
            "Write-Output ('PRESENT_CREATED=' + $present.created)\n"
            "Write-Output ('CREATE_CALLS_AFTER=' + $script:CreateCalls)\n"
        )
        out = _run_ps(source)
        self.assertIn("ABSENT_CREATED=True|TYPE=process", out)
        self.assertIn("CREATE_CALLS=1", out)
        self.assertIn("PRESENT_CREATED=False", out)
        self.assertIn("CREATE_CALLS_AFTER=1", out)


async def _completed(value):
    return value


class DeploymentsPaginationTests(unittest.TestCase):
    """D59: чтение развёртываний страницами по 200 вместо одного limit=500."""

    def test_tool_has_no_single_request_of_five_hundred(self) -> None:
        text = TOOL.read_text(encoding="utf-8")
        self.assertNotIn("limit=500", text)
        self.assertIn("_PAGE_SIZE = 200", text)

    def test_paged_read_walks_every_page_with_a_limit_the_server_accepts(self) -> None:
        tool = _load_tool()
        deployments = [type("D", (), {"name": "d%d" % i, "id": i})() for i in range(450)]
        client = _FakeClient(deployments=deployments)
        rows = asyncio.run(tool.read_deployments_paged(client))
        self.assertEqual(len(rows), 450)
        self.assertEqual(set(client.limits), {200})
        self.assertEqual(client.offsets, [0, 200, 400])

    def test_delete_finds_a_deployment_beyond_the_first_page(self) -> None:
        tool = _load_tool()
        deployments = [type("D", (), {"name": "filler%d" % i, "id": i})() for i in range(300)]
        deployments.append(type("D", (), {"name": "perpl-proc-nightly", "id": 999})())
        client = _FakeClient(deployments=deployments)
        deleted, absent, skipped = asyncio.run(
            tool.delete_by_names(client, ["perpl-proc-nightly", "never-there"], None)
        )
        self.assertEqual(deleted, ["perpl-proc-nightly"])
        self.assertEqual(client.deleted, [999])
        self.assertEqual(absent, ["never-there"])
        self.assertEqual(skipped, [])


if __name__ == "__main__":
    unittest.main()
