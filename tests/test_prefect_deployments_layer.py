"""Прослойка процессов в манифесте: расписания, имена и снимок деплойментов.

Причина файла: до прослойки процессов манифест объявлял восемь деплойментов без
единого расписания, а периодические задачи узла держались на задачах планировщика
Windows. Здесь проверяется, что у периодических деплойментов есть расписание, что
имена деплойментов не повторяются и что снимок tools/prefect-deployments.py
читает манифест и отдаёт те же данные, на которые опираются установщик и приёмка.
"""
import ast
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

PERIODIC = {
    "cred-scan": "30 0 * * *",
    "perpl-catalogguard": "0 5 * * *",
    "perpl-heartbeat": "*/10 * * * *",
    "perpl-public-probe": "*/15 * * * *",
    "perpl-limiter-watchdog": "*/5 * * * *",
    "perpl-session-close": "*/10 * * * *",
    "perpl-session-audit": "0 * * * *",
    "perpl-db-backup": "30 2 * * *",
    "perpl-history-cleanup": "15 4 * * *",
}
MANUAL = {"perpl-guardcheck", "perpl-key-probe", "perpl-params-validate",
          "perpl-params-view", "perpl-session"}


@pytest.fixture
def repo_root():
    return Path(__file__).resolve().parents[1]


def load_tool(repo_root):
    path = repo_root / "tools" / "prefect-deployments.py"
    spec = importlib.util.spec_from_file_location("prefect_deployments_tool", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def snapshot(repo_root):
    import yaml

    text = (repo_root / "prefect.yaml").read_text(encoding="utf-8")
    return load_tool(repo_root).summarise(yaml.safe_load(text))


def test_snapshot_reads_every_deployment(repo_root, snapshot):
    assert snapshot["count"] == len(snapshot["deployments"])
    assert snapshot["count"] == len(PERIODIC) + len(MANUAL)
    names = {d["name"] for d in snapshot["deployments"]}
    assert names == set(PERIODIC) | MANUAL


def test_every_periodic_deployment_has_its_schedule(snapshot):
    by_name = {d["name"]: d for d in snapshot["deployments"]}
    wrong = []
    for name, cron in PERIODIC.items():
        got = by_name[name]["cron"]
        if got != [cron]:
            wrong.append(name + ": " + repr(got))
    assert not wrong, "расписание не совпало: " + ", ".join(wrong)


def test_manual_deployments_have_no_schedule(snapshot):
    by_name = {d["name"]: d for d in snapshot["deployments"]}
    scheduled = [n for n in MANUAL if by_name[n]["schedules"]]
    assert not scheduled, "у ручных деплойментов появилось расписание: " + ", ".join(sorted(scheduled))


def test_every_deployment_targets_the_process_pool(snapshot):
    wrong = [d["name"] for d in snapshot["deployments"] if d["pool"] != "perpl-process"]
    assert not wrong, "чужой пул работы: " + ", ".join(wrong)


def test_names_are_unique(snapshot):
    names = [d["name"] for d in snapshot["deployments"]]
    assert len(names) == len(set(names))


def test_new_flows_declare_the_deployment_function(repo_root):
    expected = {
        "catalog/perpl-db-backup/flow.py": "perpl_db_backup",
        "catalog/perpl-history-cleanup/flow.py": "perpl_history_cleanup",
    }
    for rel, fn in expected.items():
        tree = ast.parse((repo_root / rel).read_text(encoding="utf-8"))
        names = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        assert fn in names, rel + ": нет функции " + fn


def core_doc(repo_root):
    return json.loads((repo_root / "build" / "fok-core-flows.json").read_text(encoding="utf-8"))


def catalog_dirs(repo_root):
    return sorted(p.name for p in (repo_root / "catalog").iterdir() if p.is_dir())


def test_every_catalog_flow_is_classified_once(repo_root):
    doc = core_doc(repo_root)
    core = doc["core_catalog"]
    local = doc["local_catalog"]
    assert not set(core) & set(local), "поток одновременно ядерный и локальный: " + ", ".join(sorted(set(core) & set(local)))
    assert len(core) == len(set(core)) and len(local) == len(set(local))
    present = catalog_dirs(repo_root)
    assert sorted(core + local) == present, "классификация не совпала с каталогом: " + ", ".join(
        sorted(set(core + local) ^ set(present)))


def test_registration_list_equals_the_core_deployments(repo_root, snapshot):
    doc = core_doc(repo_root)
    registered = sorted(d["name"] for d in snapshot["deployments"])
    assert registered == sorted(doc["core_deployments"])


def test_no_local_flow_is_registered(repo_root, snapshot):
    doc = core_doc(repo_root)
    registered = {d["name"] for d in snapshot["deployments"]}
    leak = sorted(set(doc["local_catalog"]) & registered)
    assert not leak, "локальный поток зарегистрирован: " + ", ".join(leak)


def test_core_deployments_are_core_catalog_flows(repo_root):
    doc = core_doc(repo_root)
    not_core = [n for n in doc["core_deployments"]
                if not any(n == c or n.startswith(c + "-") for c in doc["core_catalog"])]
    assert not not_core, "деплоймент не из ядерного каталога: " + ", ".join(not_core)


def test_builder_takes_only_core_flows_into_the_package(repo_root):
    t = (repo_root / "tools" / "build-fok-package.ps1").read_text(encoding="utf-8-sig")
    assert "build\\fok-core-flows.json" in t
    assert "$coreCatalog = @($coreDoc.core_catalog)" in t
    assert "$localCatalog = @($coreDoc.local_catalog)" in t
    assert "$top = $inner.Split([char]92)[0]" in t
    assert "if ($coreCatalog -notcontains $top) { continue }" in t


def test_builder_refuses_an_unclassified_flow(repo_root):
    t = (repo_root / "tools" / "build-fok-package.ps1").read_text(encoding="utf-8-sig")
    assert "поток не разделён на ядерный и локальный: " in t
    assert "артефакт называет ядерным отсутствующий поток: " in t


def test_local_flows_carry_no_registered_deployment(repo_root, snapshot):
    # П4 аудита P4E 30.12.2026: perpl-installer стал локальным, потому что зовёт
    # пакет installer, которого в пакете площадки нет. Функция потока у него
    # осталась, поэтому проверка называет единственное исключение поимённо и
    # требует, чтобы оно не было зарегистрировано развёртыванием. Любой новый
    # локальный поток с функцией потока обязан появиться здесь отдельной строкой,
    # а не проехать молча.
    doc = core_doc(repo_root)
    declared = []
    for name in doc["local_catalog"]:
        path = repo_root / "catalog" / name / "flow.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for n in ast.walk(tree):
            if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in n.decorator_list:
                if "flow(" in ast.unparse(dec) or ast.unparse(dec) == "flow":
                    declared.append(name + ":" + n.name)
    assert sorted(declared) == ["perpl-installer:perpl_installer_flow"], (
        "локальные функции потока разошлись с ожиданием: " + ", ".join(declared))
    registered = {d["name"] for d in snapshot["deployments"]}
    assert "perpl-installer" not in registered, "локальный perpl-installer зарегистрирован развёртыванием"


class FakeDeployment:
    def __init__(self, name, did):
        self.name = name
        self.id = did


class FakeClient:
    """Клиент Prefect без сети: помнит, какие развёртывания удалены."""

    def __init__(self, deployments):
        self._deployments = list(deployments)
        self.deleted = []

    async def read_deployments(self, limit=None):
        return list(self._deployments)

    async def delete_deployment(self, deployment_id):
        self.deleted.append(deployment_id)
        self._deployments = [d for d in self._deployments if d.id != deployment_id]


def test_rollback_removes_only_the_deployments_the_step_added(repo_root):
    # Требование задачи М: «регистрация упала — откат снял развёртывания».
    # Регистрация упала на середине: первый деплоймент успел зарегистрироваться.
    # Откат обязан снять его, не тронуть жившее до установки и пережить
    # отсутствие того, что зарегистрировать не успели.
    import asyncio

    import importlib.util as iu

    spec = iu.spec_from_file_location("prefect_deployments_rollback", repo_root / "tools" / "prefect-deployments.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)

    expected = ["cred-scan", "perpl-db-backup", "perpl-heartbeat"]
    before = ["perpl-heartbeat"]
    client = FakeClient([FakeDeployment("perpl-heartbeat", "id-heartbeat"),
                         FakeDeployment("cred-scan", "id-cred-scan")])
    deleted, absent, skipped = asyncio.run(tool.delete_by_names(client, expected, before))
    assert deleted == ["cred-scan"]
    assert absent == ["perpl-db-backup"]
    assert skipped == ["perpl-heartbeat"]
    assert client.deleted == ["id-cred-scan"]


def test_rollback_keeps_a_preexisting_deployment_of_the_same_name(repo_root):
    import asyncio
    import importlib.util as iu

    spec = iu.spec_from_file_location("prefect_deployments_rollback2", repo_root / "tools" / "prefect-deployments.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)

    client = FakeClient([FakeDeployment("perpl-heartbeat", "id-heartbeat")])
    deleted, absent, skipped = asyncio.run(tool.delete_by_names(client, ["perpl-heartbeat"], ["perpl-heartbeat"]))
    assert deleted == [] and absent == [] and skipped == ["perpl-heartbeat"]
    assert client.deleted == []


def test_registration_step_registers_the_manifest_and_reads_it_back(repo_root):
    t = (repo_root / "installer" / "fok" / "modules" / "08-prefect.ps1").read_bytes().decode("ascii")
    assert "Invoke-PerplStep -Name 'deployments'" in t
    assert "'--no-prompt deploy --all'" in t
    assert '" snapshot \"' in t
    assert '" registered' in t
    assert "deployments are not registered: " in t
    assert "the server holds deployments outside the manifest: " in t


def test_registration_rollback_deletes_what_the_step_added(repo_root):
    t = (repo_root / "installer" / "fok" / "modules" / "08-prefect.ps1").read_bytes().decode("ascii")
    assert "Register-PerplRollback -Undo {" in t
    assert '" delete --names ' in t
    assert "' --except '" in t
    assert "names = $expected; before = $before" in t


def test_auth_value_never_stands_on_a_command_line(repo_root):
    t = (repo_root / "installer" / "fok" / "modules" / "08-prefect.ps1").read_bytes().decode("ascii")
    assert "Read-PerplSecretValue -Name 'PREFECT_API_AUTH_STRING'" in t
    for line in t.splitlines():
        if "-Arguments" in line:
            assert "AUTH_STRING" not in line, "секрет в аргументах: " + line.strip()
    assert "'PREFECT_API_AUTH_STRING' = $auth" in t
    assert "-Secret $client.secret" in t


def test_work_pool_is_created_before_the_worker_starts(repo_root):
    t = (repo_root / "installer" / "fok" / "modules" / "08-prefect.ps1").read_bytes().decode("ascii")
    dispatcher = t.index("$started['perpl-prefect'] = (Start-PerplService")
    readiness = t.index("/api/flow_runs?limit=1")
    pool = t.index("Ensure-PerplWorkPool -PrefectExe $prefectExe")
    worker = t.index("$started['perpl-worker'] = (Start-PerplService")
    assert dispatcher < readiness < pool < worker
    assert "work-pool create --type process " in t
    assert "work pool $PoolName did not appear after create" in t


def test_builder_ships_the_manifest_and_the_snapshot_tool(repo_root):
    t = (repo_root / "tools" / "build-fok-package.ps1").read_text(encoding="utf-8-sig")
    assert "@{ src = 'prefect.yaml'; dst = 'prefect.yaml' }" in t
    assert "'prefect-deployments.py'" in t


def test_new_catalog_directories_are_allowed_for_packaging(repo_root):
    rules = [l.strip() for l in (repo_root / "build" / "allowlist.txt").read_text(encoding="utf-8").splitlines()
             if l.strip() and not l.startswith("#")]
    for name in ("catalog/perpl-db-backup/", "catalog/perpl-history-cleanup/"):
        assert name in rules, "нет разрешения на каталог " + name


def test_tool_prints_the_snapshot_of_the_real_manifest(repo_root):
    r = subprocess.run([sys.executable, str(repo_root / "tools" / "prefect-deployments.py"),
                        str(repo_root / "prefect.yaml")],
                       capture_output=True, text=True, errors="replace")
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["count"] == len(PERIODIC) + len(MANUAL)
    assert any(d["name"] == "perpl-db-backup" and d["cron"] == ["30 2 * * *"] for d in data["deployments"])


def test_tool_reports_a_missing_file(repo_root, tmp_path):
    r = subprocess.run([sys.executable, str(repo_root / "tools" / "prefect-deployments.py"),
                        str(tmp_path / "нет.yaml")],
                       capture_output=True, text=True, errors="replace")
    assert r.returncode == 2
    assert "не читается" in r.stderr


def test_tool_reports_a_broken_manifest(repo_root, tmp_path):
    bad = tmp_path / "prefect.yaml"
    bad.write_text("deployments: [\n", encoding="utf-8")
    r = subprocess.run([sys.executable, str(repo_root / "tools" / "prefect-deployments.py"), str(bad)],
                       capture_output=True, text=True, errors="replace")
    assert r.returncode == 4
    assert "не разобран" in r.stderr


def test_tool_reports_an_empty_manifest(repo_root, tmp_path):
    empty = tmp_path / "prefect.yaml"
    empty.write_text("name: пусто\n", encoding="utf-8")
    r = subprocess.run([sys.executable, str(repo_root / "tools" / "prefect-deployments.py"), str(empty)],
                       capture_output=True, text=True, errors="replace")
    assert r.returncode == 5
    assert "ни одного деплоймента" in r.stderr
