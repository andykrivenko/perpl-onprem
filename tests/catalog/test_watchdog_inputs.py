"""Сторож ограничителя: входы читаются с проверкой, красный цикл валит прогон.

Поручение архитектора 30.12.2026 (пункт П20). Три требования проверяются здесь:

1. Манифест сторожа читается с проверкой наличия и разбора: отсутствие — красный
   отказ с явным текстом, а не падение трейсом. Манифест кладёт установка,
   модуль 09-limit, поэтому его пропажа — отказ развёртывания.
2. Отсутствие эталона (limiter-last-good.json) на первом цикле — состояние, а не
   крэш: сверка помечается несостоявшейся, запись журнала и состояния остаются,
   в записи стоит пометка с причиной.
3. Падающий цикл обязан поднимать исключение, иначе в Prefect прогон остаётся
   зелёным, а сторож молча копит отказы.

Живого ограничителя в стенде нет: пробы живости и отказа получают отказ
соединения, поэтому цикл в этих тестах заведомо красный — это и нужно для
третьего требования.
"""

import json
import os

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def wd(load_module, tmp_path, monkeypatch):
    module = load_module("perpl-limiter-watchdog")
    live = tmp_path / "mcp-limit.js"
    live.write_text("// live limiter stand\n", encoding="utf-8")
    monkeypatch.setattr(module, "MAN", str(tmp_path / "limiter-watchdog-manifest.json"))
    monkeypatch.setattr(module, "LG", str(tmp_path / "limiter-last-good.json"))
    monkeypatch.setattr(module, "LIVE", str(live))
    monkeypatch.setattr(module, "STF", str(tmp_path / "limiter-watchdog-state.json"))
    monkeypatch.setattr(module, "JRN", str(tmp_path / "limiter-watchdog.jsonl"))
    monkeypatch.setattr(module, "ALM", str(tmp_path / "limiter-watchdog-alarm.txt"))
    monkeypatch.setattr(module, "DRY", str(tmp_path / "watchdog-dryrun.flag"))
    monkeypatch.setattr(module, "POL", str(tmp_path / "access-policy.json"))
    return module


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False, indent=2))


def manifest(module, restore=False):
    write_json(module.MAN, {"version": 1, "restore_enabled": restore, "consecutive_failures_to_restore": 3})


def journal_records(module):
    with open(module.JRN, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def test_a_missing_manifest_is_a_named_refusal_with_its_path(wd):
    with pytest.raises(RuntimeError) as err:
        wd._run_cycle()
    text = str(err.value)
    assert "manifest_missing" in text, "отказ обязан называть причину, а не падать трейсом"
    assert wd.MAN in text, "отказ обязан называть путь манифеста"
    assert "модуль 09-limit" in text, "отказ обязан называть, кто кладёт манифест"
    assert not os.path.isfile(wd.JRN), "цикл без манифеста не пишет журнал"


def test_a_corrupt_manifest_is_a_named_refusal(wd):
    with open(wd.MAN, "w", encoding="utf-8") as f:
        f.write("{")
    with pytest.raises(RuntimeError) as err:
        wd._run_cycle()
    assert "manifest_unreadable" in str(err.value)


def test_a_missing_last_good_is_a_state_with_a_note_not_a_crash(wd):
    manifest(wd)
    with pytest.raises(RuntimeError) as err:
        wd._run_cycle()
    assert "cycle failed" in str(err.value), "красный цикл обязан валить прогон"
    rec = journal_records(wd)[-1]
    assert rec["last_good_match"] is False, "без эталона сверка не состоялась"
    assert "last_good_missing" in str(rec.get("last_good_note")), (
        "пометка обязана называть причину: эталона ещё нет"
    )


def test_a_matched_last_good_clears_the_note(wd):
    manifest(wd)
    live_sha = wd.sha(wd.LIVE)
    write_json(wd.LG, {"records": [{"source": "tools/mcp-limit.js", "sha256": live_sha}]})
    with pytest.raises(RuntimeError):
        wd._run_cycle()
    rec = journal_records(wd)[-1]
    assert rec["last_good_match"] is True
    assert rec.get("last_good_note") == "", "при совпадении пометки быть не должно"


def test_a_failed_cycle_raises_so_the_prefect_run_is_red(wd, capsys):
    manifest(wd)
    write_json(wd.LG, {"records": []})
    with pytest.raises(RuntimeError) as err:
        wd._run_cycle()
    assert "limiter watchdog cycle failed" in str(err.value)
    assert "health=" in str(err.value) and "deny_path=" in str(err.value), (
        "отказ обязан называть проверки цикла и их коды"
    )
    out = capsys.readouterr().out
    assert "RESULT fail" in out, "строка RESULT остаётся для журнала и разбора"
