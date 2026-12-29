"""Страховка от утечки значений секретов в снимке конфигураций служб.

Живой дефект 29.12.2026: tools/collect-stack-services-laptop2.ps1 склеивал
вывод nssm через -join '' и искал шаблон '([A-Za-z_][A-Za-z0-9_]*)=' по всему
снимку. Значение с '=' внутри (base64-хвост вида "...=") давало совпадение,
и в поле env_var_names попадали фрагменты значений секретов, а не имена
переменных. Эти тесты держат разбор построчным и проверяют, что опасный
шаблон не вернулся.
"""

from pathlib import Path

COLLECTOR = Path(__file__).resolve().parents[1] / "tools" / "collect-stack-services-laptop2.ps1"


def _text() -> str:
    return COLLECTOR.read_text(encoding="utf-8-sig")


def test_no_generic_name_equals_pattern_on_whole_snapshot():
    # Комментарии не считаются: в них шаблон описан как история дефекта.
    code = "\n".join(
        line for line in _text().splitlines() if not line.lstrip().startswith("#")
    )
    assert "'([A-Za-z_][A-Za-z0-9_]*)='" not in code, (
        "вернулся разбор, при котором хвост значения с '=' попадает в имена"
    )


def test_env_names_parsed_line_by_line_with_uppercase_guard():
    text = _text()
    assert "function ConvertTo-EnvNames" in text
    assert "$clean.IndexOf('=')" in text
    assert "'^[A-Z_][A-Z0-9_]*$'" in text


def test_env_names_reader_does_not_join_lines():
    text = _text()
    start = text.index("function Get-EnvNames")
    end = text.index("function Get-ParamKeys")
    body = text[start:end]
    assert "AppEnvironmentExtra" in body
    assert "-join ''" not in body


def test_param_keys_accept_only_uppercase_names():
    text = _text()
    start = text.index("function ConvertTo-ParamKeys")
    end = text.index("function Get-EnvNames")
    body = text[start:end]
    assert "'^[A-Z_][A-Z0-9_]*$'" in body
    assert "$token.IndexOf('=')" in body


def test_param_keys_strip_nul_before_matching_flags():
    # Живой дефект 29.12: nssm отдаёт UTF-16LE, без вырезания NUL шаблон флагов
    # не совпадал и у служб с --host/--port ключи пропадали из снимка.
    text = _text()
    start = text.index("function ConvertTo-ParamKeys")
    end = text.index("function Get-EnvNames")
    body = text[start:end]
    assert "Convert-NssmText (@($lines) -join ' ')" in body
