"""perpl-limiter-watchdog: кандидат восстановления рядом с модулями, от которых зависит.

Находка P4E 30.12.2026 (жёлтое F, П34): do_restore готовил кандидата в
state/tmp, а ограничитель подключает ./bridge-plugin.js с его зависимостями,
./delivery-fields.js и ./delivery-attempts.js по каталогу самого файла. Проверка
синтаксиса такую копию пропускала, проба порта падала на первом require, и
возврат файла не срабатывал никогда: отказ выглядел как незапустившийся
ограничитель. Живой прогон на узле: копия в state/tmp даёт
"Cannot find module './bridge-plugin.js'" и отказ test_port_fail:not_started,
копия рядом с рабочим файлом поднимается и отвечает health=200 deny=401.

Проверки статические по расположению файлов: узел в тестах не запускается, но
каталог кандидата и уборка за ним проверяются по факту, а не по самоотчёту.
"""

import json
import os
import re

import pytest

pytestmark = pytest.mark.unit

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STAMP = "20261230T000000Z"
CANDIDATE_PREFIX = "mcp-limit.watchdog-cand-"
BACKUP_PREFIX = "mcp-limit.js.bak-watchdog-"
HEALTH_JSON = {"ok": True, "policy_mode": "none", "policy_fault": ""}


@pytest.fixture
def prepared(load_module, tmp_path, monkeypatch):
    """Раскладка узла: рабочий файл, целая копия эталона и запись индекса."""
    module = load_module("perpl-limiter-watchdog")
    root = tmp_path
    (root / "tools").mkdir()
    (root / "state" / "tmp").mkdir(parents=True)
    (root / "state" / "ops").mkdir(parents=True)
    (root / "state" / "params").mkdir(parents=True)
    live = root / "tools" / "mcp-limit.js"
    live.write_text("// damaged working file\n", encoding="utf-8")
    copy = root / "state" / "ops" / "mcp-limit.last-good.js"
    copy.write_text("// good copy of the limiter\n", encoding="utf-8")
    lg = root / "state" / "params" / "limiter-last-good.json"
    lg.write_text(
        json.dumps({"records": [{"source": "state/ops/mcp-limit.last-good.js", "sha256": module.sha(str(copy))}]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(module, "ROOT", str(root))
    monkeypatch.setattr(module, "LIVE", str(live))
    monkeypatch.setattr(module, "LG", str(lg))
    return module, root, live


def candidates_next_to(live):
    folder = os.path.dirname(str(live))
    return sorted(n for n in os.listdir(folder) if n.startswith(CANDIDATE_PREFIX))


def test_candidate_is_staged_in_the_directory_of_the_working_file(prepared, monkeypatch):
    """Кандидат лежит там же, где рабочий файл: иначе его require не находит соседей."""
    module, root, live = prepared
    seen = {}

    def fake_syntax(path):
        seen["path"] = path
        return 0

    monkeypatch.setattr(module, "syntax", fake_syntax)
    monkeypatch.setattr(module, "testport", lambda p: (True, "ok"))
    verdict, detail = module.do_restore(True, STAMP)
    assert verdict == "dryrun_ok", (verdict, detail)
    assert "path" in seen, "проверка синтаксиса обязана идти по подготовленному кандидату"
    assert os.path.dirname(seen["path"]) == os.path.dirname(str(live)), (
        "кандидат готовится в каталоге рабочего файла, а не в state/tmp: %s" % seen["path"]
    )
    name = os.path.basename(seen["path"])
    assert name.startswith(CANDIDATE_PREFIX), name
    assert name.endswith(".js"), "без расширения .js node --check файл не принимает"
    assert not os.path.exists(os.path.join(str(root), "state", "tmp", "watchdog-restore-cand.js")), (
        "прежний путь в state/tmp не должен использоваться"
    )


def test_the_working_module_loads_its_siblings_from_the_same_directory():
    """Соседи ограничителя лежат рядом с ним: этим и объясняется каталог кандидата."""
    path = os.path.join(REPO, "tools", "mcp-limit.js")
    text = open(path, "r", encoding="utf-8").read()
    local = re.findall(r"require\('\./([^']+)'\)", text)
    assert local, "ограничитель подключает соседние модули по относительному пути"
    for name in local:
        sibling = os.path.join(REPO, "tools", name)
        assert os.path.isfile(sibling), "модуль %s обязан лежать рядом с ограничителем" % name


def test_candidate_is_removed_after_a_successful_probe(prepared, monkeypatch):
    """После пробы в каталоге модулей не остаётся кандидата: иначе он попадает в сборку."""
    module, root, live = prepared
    monkeypatch.setattr(module, "syntax", lambda p: 0)
    monkeypatch.setattr(module, "testport", lambda p: (True, "ok"))
    verdict, detail = module.do_restore(True, STAMP)
    assert verdict == "dryrun_ok", (verdict, detail)
    assert candidates_next_to(live) == [], "кандидат обязан быть убран после пробы"


def test_candidate_is_removed_after_a_failed_probe(prepared, monkeypatch):
    """Отказ пробы тоже не оставляет кандидата: уборка не зависит от исхода."""
    module, root, live = prepared
    monkeypatch.setattr(module, "syntax", lambda p: 1)
    verdict, detail = module.do_restore(True, STAMP)
    assert verdict == "copy_syntax_fail", (verdict, detail)
    assert candidates_next_to(live) == [], "кандидат обязан быть убран и при отказе"


def backups_next_to(live):
    folder = os.path.dirname(str(live))
    return sorted(n for n in os.listdir(folder) if n.startswith(BACKUP_PREFIX))


def stub_restore(module, monkeypatch, syntax_results=(0, 0), restart_results=((0, ""), (0, "")), health=None):
    """Заглушки живого пути возврата: синтаксис, проба порта, перезапуск, HTTP."""
    results = list(syntax_results)

    def fake_syntax(path):
        return results.pop(0) if results else 0

    restarts = {"calls": 0}

    def fake_restart():
        i = restarts["calls"]
        restarts["calls"] += 1
        return restart_results[i] if i < len(restart_results) else (0, "")

    body = json.dumps(health if health is not None else HEALTH_JSON).encode("utf-8")

    def fake_http(method, url, data=None, timeout=None, ua=None):
        if method == "GET":
            return 200, body
        return 401, b""

    monkeypatch.setattr(module, "syntax", fake_syntax)
    monkeypatch.setattr(module, "testport", lambda p: (True, "ok"))
    monkeypatch.setattr(module, "nssm_restart", fake_restart)
    monkeypatch.setattr(module, "http", fake_http)
    monkeypatch.setattr(module, "closed_ok", lambda mode, fault, c, b: (True, ""))


def test_backup_is_removed_after_applied_restore(prepared, monkeypatch):
    """После успешного возврата бэкап убран из tools: уборка своим вызовом, а не cmd del."""
    module, root, live = prepared
    stub_restore(module, monkeypatch)
    verdict, detail = module.do_restore(False, STAMP)
    assert verdict == "restore_applied", (verdict, detail)
    assert backups_next_to(live) == [], "после успешного возврата бэкап обязан быть убран"


@pytest.mark.parametrize(
    "verdict,stubs",
    [
        ("backup_fail", {"sha_broken": True}),
        ("syntax_fail_reverted", {"syntax_results": (0, 1)}),
        ("restart_fail_reverted", {"restart_results": ((1, "boom"), (0, ""))}),
        ("restore_failed_reverted", {"health": {"ok": False}}),
        ("restore_failed_restart_failed", {"health": {"ok": False}, "restart_results": ((0, ""), (1, "boom"))}),
    ],
)
def test_backup_is_removed_after_each_refusal(prepared, monkeypatch, verdict, stubs):
    """Любой отказ после создания бэкапа тоже не оставляет его в tools."""
    module, root, live = prepared
    stubs = dict(stubs)
    if stubs.pop("sha_broken", False):
        real = module.sha
        monkeypatch.setattr(
            module,
            "sha",
            lambda p: "0" * 64 if ".bak-watchdog-" in str(p) else real(p),
        )
    stub_restore(module, monkeypatch, **stubs)
    got, detail = module.do_restore(False, STAMP)
    assert got == verdict, (got, detail)
    assert backups_next_to(live) == [], "после отказа %s бэкап обязан быть убран" % verdict
