"""perpl-session: реестр эффектов и повтор при неизвестном исходе.

Сценарии 1 и 2 из разбора 16.7. Заглушка движка считает созданные сессии и
умеет терять ответ, часы и номера попыток не участвуют. Живые службы не
поднимаются: движок подменён, корни реестра сессий и журнала эффектов —
временный каталог.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


class Engine:
    """Заглушка движка: создаёт сессии по переданному id и считает вызовы."""

    def __init__(self):
        self.created = []
        self.calls = []
        self.lose_first = False
        self.list_code = 200

    def posts(self):
        return [c for c in self.calls if c[0] == "POST"]

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if method == "POST" and path == "/api/session":
            sid = (body or {}).get("id") or "ses_auto_" + str(len(self.created) + 1)
            if sid not in [c["id"] for c in self.created]:
                self.created.append({"id": sid, "title": (body or {}).get("title")})
            if self.lose_first and len(self.posts()) == 1:
                return {"code": 0, "error": "timed out"}
            return {"code": 200, "body": json.dumps({"data": {"id": sid}})}
        if method == "GET" and path == "/api/session":
            if self.list_code != 200:
                return {"code": self.list_code, "error": "list refused"}
            return {"code": 200, "body": json.dumps({"data": [{"id": c["id"]} for c in self.created]})}
        return {"code": 404, "body": "{}"}


@pytest.fixture
def session(load_module, stack_root, monkeypatch):
    module = load_module("perpl-session")
    monkeypatch.setattr(module, "REG", str(stack_root / "sessions"))
    monkeypatch.setattr(module, "EFFECTS", str(stack_root / "effects"))
    stub = Engine()
    monkeypatch.setattr(module, "engine", stub)
    module.stub = stub
    return module


def create(module, call_flow, task_id="task-1", owner="gate"):
    return call_flow(module.create_session_flow, owner, 10, 5, task_id, "", "", "", "")


def test_retry_uses_the_same_mark_and_creates_one_session(session, call_flow):
    """Ключ поручения уходит в тело создания сессии — предпосылка проверки."""
    rec = create(session, call_flow)
    body = session.stub.posts()[0][2]
    assert body["id"] == rec["session_id"]
    assert "task-1" in body["title"]


def test_lost_response_does_not_create_second_session(session, call_flow):
    """Сценарий 1: ответ потерян, поток повторился — сессия одна."""
    session.stub.lose_first = True
    with pytest.raises(RuntimeError):
        create(session, call_flow)
    rec = create(session, call_flow)
    assert len(session.stub.created) == 1
    assert len(session.stub.posts()) == 1
    assert rec["session_id"] == session.stub.created[0]["id"]
    done = [e for e in session.read_events() if e["event"] == "done"]
    assert len(done) == 1
    assert done[0]["effect_id"] == rec["session_id"]
    assert done[0]["found"] is True


def test_repeat_with_unknown_outcome_finds_the_existing_effect(session, call_flow):
    """Сценарий 2: reserved без done — повтор спрашивает движок, а не создаёт."""
    key = session.delivery_key("task-2")
    planned = session.effect_id_for(key)
    session.stub.created.append({"id": planned, "title": ""})
    session.append_event({"ts": "2026-12-30T00:00:00+00:00", "delivery_id": key,
                          "attempt": 1, "event": "reserved", "effect": "session",
                          "effect_id": planned})
    rec = create(session, call_flow, task_id="task-2")
    assert session.stub.posts() == []
    assert rec["session_id"] == planned
    assert [e["event"] for e in session.read_events()] == ["reserved", "done"]
    assert session.read_events()[-1]["found"] is True


def test_retry_creates_with_the_same_id_when_effect_is_absent(session, call_flow):
    """Повтор после reserved без эффекта безопасен: тот же id в теле запроса."""
    key = session.delivery_key("task-3")
    planned = session.effect_id_for(key)
    session.append_event({"ts": "2026-12-30T00:00:00+00:00", "delivery_id": key,
                          "attempt": 1, "event": "reserved", "effect": "session",
                          "effect_id": planned})
    rec = create(session, call_flow, task_id="task-3")
    assert session.stub.posts()[0][2]["id"] == planned
    assert rec["session_id"] == planned
    assert [e["event"] for e in session.read_events()] == ["reserved", "reserved", "done"]


def test_known_success_returns_record_without_touching_engine(session, call_flow):
    """Повтор при известном успехе возвращает запись, а не создаёт сессию."""
    first = create(session, call_flow, task_id="task-4")
    calls = len(session.stub.calls)
    again = create(session, call_flow, task_id="task-4")
    assert again == first
    assert len(session.stub.calls) == calls


def test_no_mark_means_no_promise(session, call_flow):
    """Без ключа поручения повтор честно не обещает идемпотентность."""
    create(session, call_flow, task_id="")
    create(session, call_flow, task_id="")
    assert len(session.stub.created) == 2
    assert {e["delivery_id"] for e in session.read_events()} == {""}


def test_journal_keeps_every_line_under_concurrent_writers(session, stack_root, repo_root):
    """Один писатель на строку: блокировка не теряет записи нескольких процессов."""
    flow = repo_root / "catalog" / "perpl-session" / "flow.py"
    effects = stack_root / "effects"
    code = (
        "import importlib.util, sys\n"
        "flow_path, effects, worker, count = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])\n"
        "spec = importlib.util.spec_from_file_location('flow_under_test', flow_path)\n"
        "m = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(m)\n"
        "m.EFFECTS = effects\n"
        "for i in range(count):\n"
        "    m.append_event({'worker': worker, 'n': i})\n"
    )
    workers, count = 4, 40
    procs = [subprocess.Popen([sys.executable, "-c", code, str(flow), str(effects), "w" + str(w), str(count)])
             for w in range(workers)]
    for p in procs:
        assert p.wait(timeout=120) == 0
    lines = [json.loads(x) for x in (effects / "effects.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    assert len(lines) == workers * count
    assert len({(x["worker"], x["n"]) for x in lines}) == workers * count
