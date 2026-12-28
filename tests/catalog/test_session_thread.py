"""perpl-session: проверка идентификатора беседы при создании сессии."""
import importlib.util
from pathlib import Path

import pytest

FLOW = Path(__file__).resolve().parents[2] / "catalog" / "perpl-session" / "flow.py"


def load_flow():
    spec = importlib.util.spec_from_file_location("perpl_session_flow_thread", FLOW)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.unit
def test_thread_id_is_cleaned_and_kept():
    m = load_flow()
    assert m.thread_field("  thr_0000000000000001  ") == "thr_0000000000000001"


@pytest.mark.unit
def test_empty_thread_id_is_allowed():
    m = load_flow()
    assert m.thread_field("") == ""
    assert m.thread_field(None) == ""


@pytest.mark.unit
def test_bad_thread_id_form_is_refused():
    m = load_flow()
    for bad in ("short", "has space here", "thr/0000000001", "худой-идентификатор"):
        with pytest.raises(ValueError):
            m.thread_field(bad)


@pytest.mark.unit
def test_create_flow_takes_thread_id_at_the_end_of_the_signature():
    import inspect

    m = load_flow()
    inner = inspect.unwrap(m.create_session_flow.fn) if hasattr(m.create_session_flow, "fn") else m.create_session_flow
    names = list(inspect.signature(inner).parameters)
    assert names[-1] == "thread_id"
    assert names[:7] == ["owner", "ttl_minutes", "tool_limit", "task_id", "directory", "name", "process"]
