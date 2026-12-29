"""perpl-session: отказ без владельца и закрытие только просроченных сессий."""
import json
from datetime import datetime, timedelta, timezone

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def session(load_module, stack_root, monkeypatch):
    module = load_module("perpl-session")
    monkeypatch.setattr(module, "REG", str(stack_root / "sessions"))
    monkeypatch.setattr(module, "EFFECTS", str(stack_root / "effects"))
    calls = []

    def engine(method, path, body=None):
        calls.append((method, path))
        return {"code": 200, "body": json.dumps({"data": {"id": "ses_1"}})}

    monkeypatch.setattr(module, "engine", engine)
    module.calls = calls
    return module


@pytest.mark.parametrize("args", [("", 10, 10), ("gate", 0, 10), ("gate", 1441, 10), ("gate", 10, 0)])
def test_invalid_request_never_reaches_engine(session, call_flow, args):
    with pytest.raises(ValueError):
        call_flow(session.create_session_flow, *args)
    assert session.calls == []


def test_only_expired_session_is_closed(session, call_flow, stack_root):
    call_flow(session.create_session_flow, "gate", 10, 5)
    fresh = stack_root / "sessions" / "ses_1.json"
    expired = json.loads(fresh.read_text(encoding="utf-8"))
    expired.update(session_id="ses_old", expires=(datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat())
    (stack_root / "sessions" / "ses_old.json").write_text(json.dumps(expired), encoding="utf-8")

    assert call_flow(session.close_expired_flow) == ["ses_old"]
    assert session.calls[-1] == ("DELETE", "/api/session/ses_old")
    assert json.loads(fresh.read_text(encoding="utf-8"))["state"] == "open"
