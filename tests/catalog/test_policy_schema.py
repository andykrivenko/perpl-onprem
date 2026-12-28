"""config/policy-schema.json: схема правил моста и её образец без единого настоящего отпечатка."""
import json
import re

import pytest
from jsonschema import Draft7Validator

LEVELS = {"product", "author", "run"}
HEX12 = re.compile(r"^[0-9a-f]{12}$")
PLACEHOLDER = re.compile(r"^([0-9a-f])\1{11}$")


@pytest.fixture
def schema(repo_root):
    return json.loads((repo_root / "config" / "policy-schema.json").read_text(encoding="utf-8"))


@pytest.fixture
def example(repo_root):
    return json.loads((repo_root / "config" / "policy.example.json").read_text(encoding="utf-8"))


@pytest.mark.unit
def test_schema_is_valid_draft7(schema):
    Draft7Validator.check_schema(schema)
    assert schema["title"] == "Perpl_onprem bridge policy"


@pytest.mark.unit
def test_example_matches_schema(schema, example):
    errors = sorted(Draft7Validator(schema).iter_errors(example), key=lambda e: list(e.path))
    assert errors == [], [e.message for e in errors]


@pytest.mark.unit
def test_example_has_no_real_fingerprints(example):
    keys = list(example["identities"])
    assert len(keys) >= 3
    for key in keys:
        assert HEX12.match(key), key
        assert PLACEHOLDER.match(key), "образец должен содержать только плейсхолдеры, а не отпечаток: " + key


@pytest.mark.unit
def test_example_covers_all_levels_and_keeps_deny_by_default(example):
    assert {i["level"] for i in example["identities"].values()} == LEVELS
    assert {r["level"] for r in example["rules"]} == LEVELS
    assert all(r["level"] in LEVELS for r in example["rules"])
    assert any(r["allow"] is False and r.get("reason") for r in example["rules"])
    assert example["default"]["allow"] is False
    author = [r["allow"] for r in example["rules"] if r["level"] == "author"]
    assert author[0] is False and True in author, "частный запрет стоит перед общим разрешением"


@pytest.mark.unit
def test_schema_rejects_wrong_fingerprint_unknown_level_and_typo(schema, example):
    broken = json.loads(json.dumps(example))
    broken["identities"]["BRIDGE"] = {"level": "product"}
    assert list(Draft7Validator(schema).iter_errors(broken))
    wrong = json.loads(json.dumps(example))
    wrong["identities"]["aaaaaaaaaaaa"]["level"] = "admin"
    assert list(Draft7Validator(schema).iter_errors(wrong))
    typo = json.loads(json.dumps(example))
    typo["rules"][0]["too"] = "run_step"
    assert list(Draft7Validator(schema).iter_errors(typo))
