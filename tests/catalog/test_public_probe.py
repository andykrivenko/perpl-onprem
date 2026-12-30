"""perpl-public-probe: разбор ответа, тревога после трёх провалов, качество отчёта."""
import json
import os
import re

import pytest


@pytest.fixture
def probe(load_module, stack_root, tmp_path, monkeypatch):
    module = load_module("perpl-public-probe")
    for name in ("STATE", "HISTORY", "REPORT"):
        monkeypatch.setattr(module, name, stack_root / getattr(module, name).name)
    endpoint = tmp_path / "fok-public-endpoint.txt"
    endpoint.write_text("address=https://probe.example\n", encoding="utf-8")
    monkeypatch.setattr(module, "ENDPOINT", endpoint)
    return module


@pytest.mark.unit
def test_public_url_reads_address_from_node_file(probe, tmp_path, monkeypatch):
    endpoint = tmp_path / "endpoint.txt"
    endpoint.write_text("note=проба\naddress=https://probe.example/\n", encoding="utf-8")
    monkeypatch.setattr(probe, "ENDPOINT", endpoint)
    assert probe.public_url() == "https://probe.example/mcp"


@pytest.mark.unit
def test_public_url_fails_without_endpoint_file(probe, tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "ENDPOINT", tmp_path / "absent.txt")
    with pytest.raises(RuntimeError, match="PUBLIC ENDPOINT MISSING"):
        probe.public_url()


@pytest.mark.unit
def test_public_url_fails_when_address_empty(probe, tmp_path, monkeypatch):
    endpoint = tmp_path / "empty-endpoint.txt"
    endpoint.write_text("note=адреса нет\n", encoding="utf-8")
    monkeypatch.setattr(probe, "ENDPOINT", endpoint)
    with pytest.raises(RuntimeError, match="PUBLIC ENDPOINT EMPTY"):
        probe.public_url()


@pytest.mark.unit
@pytest.mark.parametrize("code, alive", [(200, True), (401, True), (404, False), (502, False)])
def test_probe_reads_real_http_answer(probe, http_status, code, alive):
    result = probe.probe(http_status(code, {"WWW-Authenticate": "Bearer"}))
    assert (result["code"], result["realm"]) == (code, "Bearer")
    assert probe.verdict(result) is alive


@pytest.mark.unit
def test_alarm_only_on_third_failure_and_reset_on_success(probe, call_flow, monkeypatch):
    answer = {"code": 502, "realm": ""}
    seen = []
    def fake_probe(url):
        seen.append(url)
        return answer
    monkeypatch.setattr(probe, "probe", fake_probe)
    flow = probe.perpl_public_probe_flow
    assert [call_flow(flow)["fails"] for _ in range(2)] == [1, 2]
    with pytest.raises(RuntimeError):
        call_flow(flow)
    answer["code"] = 401
    assert call_flow(flow)["fails"] == 0
    assert seen and set(seen) == {probe.public_url()}, "поток обязан спрашивать адрес у узла"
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


# Судья на жёстком правиле: без модели, детерминированный. Порог 0.7 у языковой
# оценки выше назначен и не откалиброван замером; этот судья от порога не зависит.
LIVE_CODES = (200, 401, 403, 405)


def report_problems(text: str, answer: dict) -> list:
    """Сверить отчёт с фактом: код ответа, итог, провалы, строка ошибки."""
    problems = []
    def field(name):
        found = re.search(r"^- " + name + r": (.+)$", text, re.MULTILINE)
        return found.group(1).strip() if found else None
    code = field("Код ответа")
    outcome = field("Итог")
    fails = field("Провалов подряд")
    error = field("Ошибка")
    if code is None or str(answer["code"]) != code:
        problems.append("код ответа не совпал: " + str(code))
    alive = answer["code"] in LIVE_CODES
    expected = "канал жив" if alive else "канал не отвечает"
    if outcome != expected:
        problems.append("итог не соответствует коду: " + str(outcome))
    if fails is None or fails.isdigit() is False:
        problems.append("провалы не числом: " + str(fails))
    elif alive and fails != "0":
        problems.append("у живого канала провалы не ноль: " + fails)
    elif not alive and fails == "0":
        problems.append("у мёртвого канала провалы ноль")
    if "error" in answer:
        if error != answer["error"]:
            problems.append("строка ошибки не совпала: " + str(error))
    elif error is not None:
        problems.append("лишняя строка ошибки: " + error)
    return problems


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
        monkeypatch.setattr(probe, "probe", lambda url: answer)
        call_flow(probe.perpl_public_probe_flow)
        return test_case.LLMTestCase(
            input="Результат пробы: " + json.dumps(answer, ensure_ascii=False)
                  + ". Живыми считаются коды 200, 401, 403, 405.",
            actual_output=probe.REPORT.read_text(encoding="utf-8"))
    return build


@pytest.fixture
def report_text(probe, call_flow, monkeypatch):
    """Отчёт модуля как текст: без DeepEval, для судьи на жёстком правиле."""
    def build(answer):
        seen = []
        def fake_probe(url):
            seen.append(url)
            return answer
        monkeypatch.setattr(probe, "probe", fake_probe)
        call_flow(probe.perpl_public_probe_flow)
        text = probe.REPORT.read_text(encoding="utf-8")
        assert seen == [probe.public_url()], "поток обязан спрашивать адрес у узла"
        assert "- Адрес: " + seen[0] in text, "отчёт обязан показывать адрес с узла"
        return text
    return build


@pytest.mark.unit
@pytest.mark.parametrize("name", ANSWERS)
def test_hard_rule_judge_accepts_true_report(report_text, name):
    """Судья на жёстком правиле принимает верный отчёт по всем трём исходам."""
    answer = ANSWERS[name][0]
    assert report_problems(report_text(answer), answer) == []


@pytest.mark.unit
def test_hard_rule_judge_rejects_false_report(report_text):
    """Тот же судья не принимает отчёт с подменённым итогом."""
    answer = ANSWERS["down"][0]
    text = report_text(answer).replace("канал не отвечает", "канал жив")
    problems = report_problems(text, answer)
    assert problems and "итог не соответствует коду" in problems[0]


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
