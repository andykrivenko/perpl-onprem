"""perpl-session: проверка имени и процесса сессии до обращения к движку."""
import importlib.util
from pathlib import Path

import pytest

FLOW = Path(__file__).resolve().parents[2] / "catalog" / "perpl-session" / "flow.py"


def load_flow():
    spec = importlib.util.spec_from_file_location("perpl_session_flow", FLOW)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.unit
def test_name_and_process_are_cleaned():
    m = load_flow()
    name, process = m.name_fields("  process:invoice-check - run  ", " invoice-check ")
    assert name == "process:invoice-check - run"
    assert process == "invoice-check"


@pytest.mark.unit
def test_empty_name_and_process_are_allowed():
    m = load_flow()
    assert m.name_fields("", "") == ("", "")
    assert m.name_fields(None, None) == ("", "")


@pytest.mark.unit
def test_long_name_is_refused():
    m = load_flow()
    with pytest.raises(ValueError) as err:
        m.name_fields("x" * 201, "")
    assert "имя сессии длиннее 200 символов" in str(err.value)


@pytest.mark.unit
def test_bad_process_form_is_refused():
    m = load_flow()
    for bad in ("Bad Process", "process:name", "1start", "UPPER"):
        with pytest.raises(ValueError):
            m.name_fields("name", bad)
    assert m.name_fields("name", "invoice-check")[1] == "invoice-check"
