"""Инварианты валидатора конфигурации установщика FOK.

Валидатор — единственное место, где конфигурация проверяется до первого шага.
Тесты держат требование урока 29.12.2026: конфигурация без HOME, APPDATA и
LOCALAPPDATA у Keychain красная, потому что хранилище отказывает службе без
профиля учётной записи.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VALIDATOR = ROOT / "installer" / "fok" / "config-validate.ps1"
EXAMPLE = ROOT / "config" / "example.json"


def _text() -> str:
    return VALIDATOR.read_text(encoding="utf-8")


def test_keychain_profile_variables_are_required_by_the_validator():
    text = _text()
    # Требование живёт в межполевых проверках: подмножество draft-07 в
    # валидаторе не умеет условий по имени службы, а модуль 06 остановился бы
    # уже после первых шагов.
    assert "AgentSecretsKeychain" in text
    assert "foreach ($need in @('HOME', 'APPDATA', 'LOCALAPPDATA'))" in text
    assert "is required for AgentSecretsKeychain" in text
    assert "the vault daemon resolves its store from the profile of the service account" in text
    assert text.index("foreach ($need in @('HOME', 'APPDATA', 'LOCALAPPDATA'))") > text.index(
        "function Get-PerplConfigCrossIssues"
    )


def test_example_config_carries_keychain_profile_variables():
    doc = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    keychain = [s for s in doc["services"] if s["name"] == "AgentSecretsKeychain"]
    assert len(keychain) == 1
    environment = keychain[0].get("environment") or {}
    for name in ("HOME", "APPDATA", "LOCALAPPDATA"):
        assert environment.get(name), "пример конфигурации обязан проходить собственный валидатор"


def test_validator_is_ascii():
    raw = VALIDATOR.read_bytes()
    assert [b for b in raw if b > 0x7F] == [], "валидатор пакета обязан быть чистым ASCII"
