"""Инварианты валидатора конфигурации установщика FOK.

Валидатор — единственное место, где конфигурация проверяется до первого шага.
Тесты держат правило дефекта D9: профиль служебной учётки — факт узла, а не значение
конфигурации. Windows держит фактический каталог профиля в ProfileList по SID, повторная
установка с новым SID получает суффиксное имя (pplx_svc.FOK-AI по прецеденту
perpl_probe.FOK-AI), поэтому путь, записанный в конфигурации, после переустановки указывает
на профиль прошлого прогона. Конфигурация с переменными профиля у Keychain красная, а
установщик разрешает профиль сам на шаге, которому он нужен.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VALIDATOR = ROOT / "installer" / "fok" / "config-validate.ps1"
EXAMPLE = ROOT / "config" / "example.json"
SCHEMA = ROOT / "config" / "schema.json"
PROFILE_VARS = ("USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA")


def _text() -> str:
    return VALIDATOR.read_text(encoding="utf-8")


def test_validator_rejects_profile_variables_in_the_keychain_environment():
    text = _text()
    # Проверка живёт в межполевых: подмножество draft-07 в валидаторе не умеет
    # условий по имени службы, а модуль 06 остановился бы уже после первых шагов.
    assert "AgentSecretsKeychain" in text
    assert "foreach ($derived in @('USERPROFILE', 'HOME', 'APPDATA', 'LOCALAPPDATA'))" in text
    assert "must be removed for AgentSecretsKeychain" in text
    assert "$envNames -contains $derived" in text
    assert text.index("foreach ($derived in @('USERPROFILE'") > text.index(
        "function Get-PerplConfigCrossIssues"
    )


def test_validator_no_longer_requires_profile_variables():
    # Старое требование «HOME, APPDATA и LOCALAPPDATA обязаны стоять в конфигурации»
    # снято вместе с дефектом D9: значения теперь берутся из ProfileList.
    assert "is required for AgentSecretsKeychain" not in _text()


def test_example_config_carries_no_keychain_profile_variables():
    doc = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    keychain = [s for s in doc["services"] if s["name"] == "AgentSecretsKeychain"]
    assert len(keychain) == 1
    environment = keychain[0].get("environment") or {}
    for name in PROFILE_VARS:
        assert name not in environment, "пример конфигурации обязан проходить собственный валидатор"


def test_schema_does_not_offer_profile_variables():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    props = schema["properties"]["services"]["items"]["properties"]["environment"]["properties"]
    for name in PROFILE_VARS:
        assert name not in props, "схема описывает " + name + " как значение конфигурации"


def test_validator_is_ascii():
    raw = VALIDATOR.read_bytes()
    assert [b for b in raw if b > 0x7F] == [], "валидатор пакета обязан быть чистым ASCII"
