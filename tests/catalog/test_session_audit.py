"""perpl-session: обход диспетчера не удаляет живую сессию.

Сценарий 5 из разбора 16.7. Сессия, созданная потоком между чтением реестра
и списком движка, раньше попадала в «без записи диспетчера» и удалялась.
Заглушка движка считает удаления; живые службы не поднимаются.
"""
import json

import pytest

pytestmark = pytest.mark.unit


class Engine:
    def __init__(self, ids):
        self.ids = ids
        self.deleted = []
        self.list_code = 200

    def __call__(self, method, path, body=None):
        if method == "GET" and path == "/api/session":
            if self.list_code != 200:
                return {"code": self.list_code, "error": "list refused"}
            return {"code": 200, "body": json.dumps({"data": [{"id": x} for x in self.ids]})}
        if method == "DELETE" and path.startswith("/api/session/"):
            self.deleted.append(path.rsplit("/", 1)[-1])
            return {"code": 200, "body": "{}"}
        return {"code": 404, "body": "{}"}


@pytest.fixture
def session(load_module, stack_root, monkeypatch):
    module = load_module("perpl-session")
    monkeypatch.setattr(module, "REG", str(stack_root / "sessions"))
    monkeypatch.setattr(module, "EFFECTS", str(stack_root / "effects"))
    return module


def audit(module, call_flow, ids):
    stub = Engine(ids)
    module.engine = stub
    return call_flow(module.audit_sessions_flow), stub


def test_session_in_flight_is_not_deleted(session, call_flow):
    """Сессия потока без записи реестра, но с отметкой reserved — живая."""
    key = session.delivery_key("task-5")
    sid = session.effect_id_for(key)
    session.append_event({"ts": "2026-12-30T00:00:00+00:00", "delivery_id": key,
                          "attempt": 1, "event": "reserved", "effect": "session",
                          "effect_id": sid})
    out, stub = audit(session, call_flow, [sid])
    assert stub.deleted == []
    assert out["closed"] == []
    assert out["waiting"] == [sid]


def test_session_without_record_and_without_mark_is_closed(session, call_flow):
    """Настоящий обход диспетчера по-прежнему закрывается."""
    out, stub = audit(session, call_flow, ["ses_stranger"])
    assert stub.deleted == ["ses_stranger"]
    assert out["closed"] == ["ses_stranger"]


def test_refused_list_deletes_nothing(session, call_flow):
    """Отказ движка не превращается в удаление: список не получен — не трогаем."""
    stub = Engine(["ses_a"])
    stub.list_code = 500
    session.engine = stub
    with pytest.raises(RuntimeError):
        call_flow(session.audit_sessions_flow)
    assert stub.deleted == []
