"""perpl-public-probe: разбор ответа, тревога после трёх провалов, качество отчёта."""
import json
import os
import re

import pytest


@pytest.fixture
def probe(load_module, stack_root, monkeypatch):
    module = load_module("perpl-public-probe")
    for name in ("STATE", "HISTORY", "REPORT"):
        monkeypatch.setattr(module, name, stack_root / getattr(module, name).name)
    return module


@pytest.mark.unit
@pytest.mark.parametrize("code, alive", [(200, True), (401, True), (404, False), (502, False)])
def test_probe_reads_real_http_answer(probe, http_status, code, alive):
    result = probe.probe(http_status(code, {"WWW-Authenticate": "Bearer"}))
    assert (result["code"], result["realm"]) == (code, "Bearer")
    assert probe.verdict(result) is alive


@pytest.mark.unit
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


JUDGE_ENV = ("LOCAL_MODEL_BASE_URL", "LOCAL_MODEL_NAME", "LOCAL_MODEL_API_KEY")
DEFAULT_JUDGE_THRESHOLD = 0.7


def judge_threshold() -> float:
    """Порог судьи. По умолчанию 0.7, калибровка задаёт замеренный порог окружением."""
    raw = os.environ.get("JUDGE_THRESHOLD", "")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return DEFAULT_JUDGE_THRESHOLD
    return value if 0.0 < value < 1.0 else DEFAULT_JUDGE_THRESHOLD
ANSWERS = {
    "alive": ({"code": 401, "realm": "Bearer"}, "канал жив", 0),
    "down": ({"code": 502, "realm": ""}, "канал не отвечает", 1),
    "no-network": ({"code": -1, "realm": "", "error": "timed out"}, "канал не отвечает", 1),
}


@pytest.fixture
def report_case(probe, call_flow, monkeypatch):
    """Выполнить модуль и оформить его отчёт как пример для DeepEval."""
    test_case = pytest.importorskip(
        "deepeval.test_case", reason="не установлен DeepEval: pip install -r tests/requirements-quality.txt")

    def build(answer):
        monkeypatch.setattr(probe, "URL", "https://probe.example/mcp")
        monkeypatch.setattr(probe, "probe", lambda: answer)
        call_flow(probe.perpl_public_probe_flow)
        return test_case.LLMTestCase(
            input="Результат пробы: " + json.dumps(answer, ensure_ascii=False)
                  + ". Живыми считаются коды 200, 401, 403, 405.",
            actual_output=probe.REPORT.read_text(encoding="utf-8"))
    return build


@pytest.mark.quality
@pytest.mark.parametrize("name", ANSWERS)
def test_report_is_readable_and_true(report_case, name):
    """Без модели: отчёт читается по-русски, все строки на месте и верны."""
    from deepeval.metrics import PatternMatchMetric
    answer, outcome, fails = ANSWERS[name]
    lines = [
        r"# Внешняя проба канала Perpl_onprem [^\n]+\n\n[^\n]+\n",
        r"- Время проверки: \d{4}-\d\d-\d\dT\S+",
        r"- Адрес: https://probe\.example/mcp",
        f"- Код ответа: {answer['code']}",
        f"- Заголовок авторизации: {answer['realm'] or 'нет'}",
        f"- Итог: {outcome}",
        f"- Провалов подряд: {fails}",
    ] + ([f"- Ошибка: {re.escape(answer['error'])}"] if "error" in answer else [])
    case = report_case(answer)
    metric = PatternMatchMetric(pattern="\n".join(lines))
    metric.measure(case, _show_indicator=False)
    assert metric.is_successful(), metric.reason + "\n" + case.actual_output


@pytest.mark.quality
@pytest.mark.skipif(not all(os.environ.get(n) for n in JUDGE_ENV),
                    reason="модель-судья не задана: нужны " + ", ".join(JUDGE_ENV))
def test_judge_accepts_true_report_and_rejects_false(report_case):
    """Модель-судья ставит верному отчёту зачёт, а отчёту с ложным итогом — нет."""
    from deepeval.metrics import GEval
    from deepeval.models import LocalModel
    from deepeval.test_case import SingleTurnParams
    metric = GEval(
        name="Верность отчёта", model=LocalModel(), threshold=judge_threshold(), async_mode=False,
        evaluation_params=[SingleTurnParams.INPUT, SingleTurnParams.ACTUAL_OUTPUT],
        evaluation_steps=[
            "Сверь код ответа и итог в отчёте с результатом пробы и списком живых кодов.",
            "Если итог противоречит коду, поставь самую низкую оценку.",
            "Проверь, что отчёт написан понятным русским текстом без испорченных символов.",
        ])
    case = report_case(ANSWERS["down"][0])
    metric.measure(case, _show_indicator=False)
    print("[судья] верный отчёт: оценка", round(metric.score, 3), "порог", judge_threshold())
    assert metric.is_successful(), metric.reason
    case.actual_output = case.actual_output.replace("канал не отвечает", "канал жив")
    metric.measure(case, _show_indicator=False)
    print("[судья] ложный отчёт: оценка", round(metric.score, 3), "порог", judge_threshold())
    assert not metric.is_successful(), metric.reason


@pytest.mark.unit
@pytest.mark.parametrize("value,expected", [
    (None, 0.7), ("0.55", 0.55), ("не число", 0.7), ("1.5", 0.7), ("0", 0.7),
])
def test_judge_threshold_comes_from_measurement(monkeypatch, value, expected):
    """Порог судьи берётся из окружения, а бессмысленное значение откатывается к 0.7."""
    if value is None:
        monkeypatch.delenv("JUDGE_THRESHOLD", raising=False)
    else:
        monkeypatch.setenv("JUDGE_THRESHOLD", value)
    assert judge_threshold() == expected
