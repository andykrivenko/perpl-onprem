"""Раскладка параметров по уровням: чтение уровней из схемы и сверка с baseline.

Тесты не трогают код модуля правки: они читают схему параметров и baseline и
проверяют, что у каждого параметра есть уровень core или agent, что уровней без
параметра нет и что набор допустимых уровней берётся из схемы, а не задан в тесте.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SCHEMA = Path("docs/perpl-params-schema.json")
BASELINE = Path("docs/perpl-laptop2-params-baseline.json")

# Служебные поля baseline: это не параметры, уровня у них нет по построению.
META = {
    "captured",
    "captured_from",
    "version",
    "level_legend",
    "levels",
    "session_value_overrides",
    "session_value_overrides_note",
    "document_params",
    "network_note",
    "parameter_view",
    "sources",
}


def _load(root: Path, rel: Path) -> dict:
    path = root / rel
    assert path.is_file(), f"нет файла {rel}"
    return json.loads(path.read_text(encoding="utf-8"))


def _leaves(node, prefix: str = "") -> list:
    """Пути листовых параметров: только словари, без списков и скаляров."""
    out = []
    if isinstance(node, dict):
        for key, value in node.items():
            path = f"{prefix}.{key}" if prefix else key
            if isinstance(value, dict) and value:
                out.extend(_leaves(value, path))
            else:
                out.append(path)
    return out


def _allowed_levels(schema: dict) -> set:
    levels = schema["properties"]["levels"]
    return set(levels["additionalProperties"]["enum"])


def test_schema_level_enum_is_core_and_agent(repo_root: Path) -> None:
    schema = _load(repo_root, SCHEMA)
    assert _allowed_levels(schema) == {"core", "agent"}
    assert schema["properties"]["levels"]["description"]


def test_legend_covers_allowed_levels(repo_root: Path) -> None:
    schema = _load(repo_root, SCHEMA)
    baseline = _load(repo_root, BASELINE)
    assert set(baseline["level_legend"]) == _allowed_levels(schema)


def test_every_level_value_comes_from_schema(repo_root: Path) -> None:
    schema = _load(repo_root, SCHEMA)
    baseline = _load(repo_root, BASELINE)
    allowed = _allowed_levels(schema)
    bad = {k: v for k, v in baseline["levels"].items() if v not in allowed}
    assert bad == {}
    bad_doc = [
        item["key"]
        for item in baseline["document_params"]["items"]
        if item["level"] not in allowed
    ]
    assert bad_doc == []


def test_every_parameter_has_level(repo_root: Path) -> None:
    baseline = _load(repo_root, BASELINE)
    params = _leaves({k: v for k, v in baseline.items() if k not in META})
    levels = baseline["levels"]
    missing = [p for p in params if p not in levels]
    assert params, "в baseline не найдено ни одного параметра"
    assert missing == []


def test_no_level_without_parameter(repo_root: Path) -> None:
    baseline = _load(repo_root, BASELINE)
    params = set(_leaves({k: v for k, v in baseline.items() if k not in META}))
    orphans = [k for k in baseline["levels"] if k not in params]
    assert orphans == []


def test_document_params_carry_both_levels(repo_root: Path) -> None:
    baseline = _load(repo_root, BASELINE)
    items = baseline["document_params"]["items"]
    assert len(items) == 12
    assert all(item.get("level") for item in items)
    assert {item["level"] for item in items} == {"core", "agent"}
    assert all(item["key"] not in baseline["levels"] for item in items)
