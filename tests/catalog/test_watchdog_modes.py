"""Сторож ограничителя: закрытость проверяется по режиму правил (пункт П30).

Поручение архитектора 30.12.2026. Раньше сторож требовал строго 403 с кодом
-32003 всегда. В режиме наблюдения ограничитель не отказывает сам: отказ даёт
мост кодом 401, и честно закрытый вход объявлялся открытым. Теперь решение
принимается по режиму из health (policy_mode, policy_fault):

1. Режим none: закрытость даёт отказ вообще — 401 от моста или 403 от
   ограничителя. Мягкий ответ (200) — красный.
2. Режим enforce и любой отказ правил: строго 403 с кодом -32003.
3. Незнакомый режим без отказа правил — красный: тихое «наверное, наблюдение»
   пропустило бы открытый вход.
4. Отказ правил (policy_fault) — отказ цикла сам по себе, даже если коды
   ответов совпали.

Проверки цикла идут с подменённым сетевым вызовом: важно решение сторожа, а не
живой ограничитель. Каждый сценарий утверждает исход, поэтому возврат к
прежней проверке «всегда 403» делает тесты красными.
"""

import json

import pytest

pytestmark = pytest.mark.unit

DENY403 = json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32003, "message": "forbidden by access policy"}})
OPEN200 = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}})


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


def manifest(module):
    write_json(module.MAN, {"version": 1, "restore_enabled": False, "consecutive_failures_to_restore": 3})


def last_good_matching(module):
    write_json(module.LG, {"records": [{"source": "tools/mcp-limit.js", "sha256": module.sha(module.LIVE)}]})


def journal_records(module):
    with open(module.JRN, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def fake_http(module, monkeypatch, policy_mode, policy_fault, deny):
    """Подменить сеть сторожа: health с заданным режимом и заданный ответ на вызов."""

    def fake(method, url, body=None, timeout=4, ua="perpl-watchdog-1"):
        if url.endswith("/__limit/health"):
            health = {"ok": True, "mode": "count", "policy_mode": policy_mode}
            if policy_fault is not None:
                health["policy_fault"] = policy_fault
            return 200, json.dumps(health, ensure_ascii=False)
        return deny

    monkeypatch.setattr(module, "http", fake)


def checks_of(rec):
    return {c["id"]: c for c in rec["checks"]}


@pytest.mark.parametrize(
    "mode,fault,code,body,expected",
    [
        ("none", "", 401, '{"error":"token required"}', True),
        ("none", "", 403, DENY403, True),
        ("none", "", 200, OPEN200, False),
        ("enforce", "", 403, DENY403, True),
        ("enforce", "", 403, '{"error":"no code"}', False),
        ("enforce", "", 401, '{"error":"token required"}', False),
        ("enforce", "policy-mode-invalid", 403, DENY403, True),
        ("none", "policy-missing", 403, DENY403, True),
        ("none", "policy-missing", 401, '{"error":"token required"}', False),
        ("enforced", "", 403, DENY403, False),
        ("", "", 403, DENY403, False),
    ],
)
def test_closed_ok_decides_by_mode_not_by_code(wd, mode, fault, code, body, expected):
    ok, note = wd.closed_ok(mode, fault, code, body)
    assert ok is expected, f"режим {mode!r} с отказом правил {fault!r} и ответом {code}: {note}"
    assert note, "пояснение к решению обязано быть: разбор не должен гадать по коду"


def test_health_mode_absent_field_is_not_read_as_none(wd):
    mode, fault = wd.health_mode(json.dumps({"ok": True, "mode": "count"}))
    assert mode == "", "отсутствие поля режима не равно режиму наблюдения"
    assert fault == ""


def test_none_mode_with_bridge_401_is_a_closed_input(wd, monkeypatch):
    manifest(wd)
    last_good_matching(wd)
    fake_http(wd, monkeypatch, "none", "", (401, '{"error":"token required"}'))
    wd._run_cycle()
    rec = journal_records(wd)[-1]
    assert rec["status"] == "ok", "в наблюдении закрытый вход даёт 401 от моста — это не отказ"
    assert checks_of(rec)["deny_path"]["ok"] is True
    assert "none 401" in checks_of(rec)["deny_path"]["note"]
    assert checks_of(rec)["policy_fault"]["ok"] is True


def test_none_mode_with_limiter_403_is_a_closed_input(wd, monkeypatch):
    manifest(wd)
    last_good_matching(wd)
    fake_http(wd, monkeypatch, "none", "", (403, DENY403))
    wd._run_cycle()
    assert journal_records(wd)[-1]["status"] == "ok"


def test_none_mode_with_soft_answer_is_red(wd, monkeypatch):
    manifest(wd)
    last_good_matching(wd)
    fake_http(wd, monkeypatch, "none", "", (200, OPEN200))
    with pytest.raises(RuntimeError) as err:
        wd._run_cycle()
    assert "deny_path=200" in str(err.value), "мягкий ответ в наблюдении обязан быть красным"
    rec = journal_records(wd)[-1]
    assert checks_of(rec)["deny_path"]["ok"] is False


def test_enforce_mode_still_requires_403_with_code(wd, monkeypatch):
    manifest(wd)
    last_good_matching(wd)
    fake_http(wd, monkeypatch, "enforce", "", (401, '{"error":"token required"}'))
    with pytest.raises(RuntimeError) as err:
        wd._run_cycle()
    assert "deny_path=401" in str(err.value)


def test_enforce_mode_with_full_refusal_is_green(wd, monkeypatch):
    manifest(wd)
    last_good_matching(wd)
    fake_http(wd, monkeypatch, "enforce", "", (403, DENY403))
    wd._run_cycle()
    rec = journal_records(wd)[-1]
    assert rec["status"] == "ok"
    assert checks_of(rec)["deny_path"]["ok"] is True


def test_unknown_mode_without_fault_is_red(wd, monkeypatch):
    manifest(wd)
    last_good_matching(wd)
    fake_http(wd, monkeypatch, "enforced", "", (403, DENY403))
    with pytest.raises(RuntimeError) as err:
        wd._run_cycle()
    assert "deny_path=403" in str(err.value), (
        "незнакомый режим нельзя читать как наблюдение: даже полный отказ не доказывает закрытость"
    )
    rec = journal_records(wd)[-1]
    assert "mode_unknown" in checks_of(rec)["deny_path"]["note"]


def test_policy_fault_is_a_cycle_failure_by_itself(wd, monkeypatch, capsys):
    manifest(wd)
    last_good_matching(wd)
    fake_http(wd, monkeypatch, "none", "policy-mode-invalid", (403, DENY403))
    with pytest.raises(RuntimeError) as err:
        wd._run_cycle()
    assert "policy_fault=policy-mode-invalid" in str(err.value), (
        "отказ правил обязан валить цикл независимо от кодов ответов"
    )
    rec = journal_records(wd)[-1]
    assert rec["status"] == "fail"
    assert checks_of(rec)["policy_fault"]["ok"] is False
    assert checks_of(rec)["deny_path"]["ok"] is True, "сама закрытость при этом может быть в порядке"


def test_policy_fault_is_named_in_the_journal_record(wd, monkeypatch):
    manifest(wd)
    last_good_matching(wd)
    fake_http(wd, monkeypatch, "enforce", "policy-unreadable", (403, DENY403))
    with pytest.raises(RuntimeError):
        wd._run_cycle()
    rec = journal_records(wd)[-1]
    assert checks_of(rec)["policy_fault"]["status"] == "policy-unreadable"
    assert rec["consecutive"] == 1, "отказ правил считается отказом цикла"


def test_stub_upstream_refuses_a_call_without_token(wd):
    import http.client

    stub = wd.StubUpstream(0)
    stub.__enter__()
    try:
        port = stub.httpd.server_address[1]
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("POST", "/mcp", body="{}", headers={"Content-Type": "application/json"})
        answer = conn.getresponse()
        body = answer.read().decode("utf-8")
        conn.close()
        assert answer.status == 401, "заглушка моста обязана отказывать без токена"
        assert "stub bridge" in body
    finally:
        stub.__exit__()


def test_stub_upstream_steps_aside_when_the_port_is_taken(wd):
    import socket

    holder = socket.socket()
    holder.bind(("127.0.0.1", 0))
    holder.listen(1)
    port = holder.getsockname()[1]
    try:
        stub = wd.StubUpstream(port)
        stub.__enter__()
        try:
            assert stub.httpd is None, "занятый порт означает живой мост: заглушка не поднимается и не мешает пробе"
        finally:
            stub.__exit__()
    finally:
        holder.close()
