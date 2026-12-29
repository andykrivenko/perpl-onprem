"""Внутренние секреты установщика: генерация и повторное использование.

Решение архитектора 29.12.2026 по P1: строка авторизации Prefect — внутренний
секрет loopback, установщик создаёт её сам. Ручной ввод владельца (SECRET_NAMES)
и автогенерация (GENERATED_SECRET_NAMES) живут раздельно, значение не попадает
в отчёт и не ротируется тихо при повторном запуске.
"""

import string

import pytest

from installer.secrets import (
    GENERATED_SECRET_NAMES,
    PREFECT_AUTH_LENGTH,
    SECRET_NAMES,
    ensure_generated_secret,
    generate_prefect_auth_string,
)
from installer.secrets import MemorySecretStore

PREFECT_NAME = "PREFECT_SERVER_API_AUTH_STRING"


def test_generated_list_is_separate_from_manual_input():
    assert PREFECT_NAME in GENERATED_SECRET_NAMES
    overlap = set(GENERATED_SECRET_NAMES) & set(SECRET_NAMES)
    assert overlap == set(), f"ручной и автоматический ввод смешаны: {overlap}"


def test_auth_string_is_ascii_with_colon_and_node_length():
    value = generate_prefect_auth_string()
    assert len(value) == PREFECT_AUTH_LENGTH == 42
    assert value.isascii(), "значение должно быть ASCII"
    assert all(ch in string.printable for ch in value)
    assert ":" in value, "формат узла: логин и двоеточие внутри"
    assert value.startswith("admin:")


def test_two_generations_differ():
    assert generate_prefect_auth_string() != generate_prefect_auth_string()


def test_existing_value_is_reused_not_rotated():
    store = MemorySecretStore()
    first = ensure_generated_secret(store, PREFECT_NAME)
    second = ensure_generated_secret(store, PREFECT_NAME)
    assert first == second, "тихая ротация запрещена"
    assert store.load(PREFECT_NAME) == first
    assert len(first) == PREFECT_AUTH_LENGTH


def test_manual_secret_name_is_rejected():
    store = MemorySecretStore()
    with pytest.raises(ValueError):
        ensure_generated_secret(store, "NGROK_AUTHTOKEN")
