"""perpl-public-probe: разбор ответа и тревога после трёх провалов подряд."""
import json

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def probe(load_module, stack_root, monkeypatch):
    module = load_module("perpl-public-probe")
    for name in ("STATE", "HISTORY", "REPORT"):
        monkeypatch.setattr(module, name, stack_root / getattr(module, name).name)
    return module


@pytest.mark.parametrize("code, alive", [(200, True), (401, True), (404, False), (502, False)])
def test_probe_reads_real_http_answer(probe, http_status, code, alive):
    result = probe.probe(http_status(code, {"WWW-Authenticate": "Bearer"}))
    assert (result["code"], result["realm"]) == (code, "Bearer")
    assert probe.verdict(result) is alive


def test_alarm_only_on_third_failure_and_reset_on_success(probe, call_flow, monkeypatch):
    answer = {"code": 502, "realm": ""}
    monkeypatch.setattr(probe, "probe", lambda: answer)
    flow = probe.perpl_public_probe_flow
    assert [call_flow(flow)["fails"] for _ in range(2)] == [1, 2]
    with pytest.raises(RuntimeError):
        call_flow(flow)
    answer["code"] = 401
    assert call_flow(flow)["fails"] == 0
    assert len(probe.HISTORY.read_text(encoding="utf-8").splitlines()) == 4
    assert json.loads(probe.STATE.read_text(encoding="utf-8"))["fails"] == 0
