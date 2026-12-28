"""config/call-event-schema.json: схема события вызова и образец из двух событий."""
import copy
import json

import pytest
from jsonschema import Draft7Validator

CALL_FIELDS = {
    "ts",
    "call_id",
    "run_id",
    "session",
    "identity",
    "role",
    "tool",
    "arguments",
    "object",
    "decision",
    "result",
    "code",
}


@pytest.fixture
def schema(repo_root):
    return json.loads((repo_root / "config" / "call-event-schema.json").read_text(encoding="utf-8"))


@pytest.fixture
def example(repo_root):
    return json.loads((repo_root / "config" / "call-event.example.json").read_text(encoding="utf-8"))


def errors_of(schema, document):
    return [e.message for e in Draft7Validator(schema).iter_errors(document)]


def one_call(example):
    doc = copy.deepcopy(example)
    return doc, doc["calls"][0]


@pytest.mark.unit
def test_schema_is_valid_draft7_and_example_passes(schema, example):
    Draft7Validator.check_schema(schema)
    assert schema["title"] == "Perpl_onprem call event"
    assert errors_of(schema, example) == []


@pytest.mark.unit
def test_registry_carries_version_and_at_least_one_call(schema, example):
    assert schema["properties"]["version"]["const"] == 1
    doc = copy.deepcopy(example)
    doc["calls"] = []
    assert errors_of(schema, doc) != []


@pytest.mark.unit
def test_call_carries_exactly_the_twelve_fields(schema, example):
    doc, call = one_call(example)
    assert set(call) == CALL_FIELDS
    for field in sorted(CALL_FIELDS):
        broken = copy.deepcopy(doc)
        del broken["calls"][0][field]
        assert errors_of(schema, broken) != [], field
    extra = copy.deepcopy(doc)
    extra["calls"][0]["path"] = "/tmp/x"
    assert errors_of(schema, extra) != []


@pytest.mark.unit
def test_decision_and_result_are_closed_sets(schema, example):
    doc, _ = one_call(example)
    for field, bad in (("decision", "maybe"), ("result", "unknown")):
        broken = copy.deepcopy(doc)
        broken["calls"][0][field] = bad
        assert errors_of(schema, broken) != [], field


@pytest.mark.unit
def test_a_refused_call_is_never_executed(schema, example):
    doc, _ = one_call(example)
    doc["calls"][1]["decision"] = "refused"
    doc["calls"][1]["result"] = "ok"
    messages = errors_of(schema, doc)
    assert any("not_executed" in m for m in messages)


@pytest.mark.unit
def test_only_a_refused_call_is_not_executed(schema, example):
    doc, _ = one_call(example)
    doc["calls"][0]["result"] = "not_executed"
    messages = errors_of(schema, doc)
    assert any("refused" in m for m in messages)


@pytest.mark.unit
def test_an_allowed_call_may_finish_ok_or_failed(schema, example):
    doc, _ = one_call(example)
    doc["calls"][0]["decision"] = "allowed"
    doc["calls"][0]["result"] = "failed"
    assert errors_of(schema, doc) == []


@pytest.mark.unit
def test_arguments_are_an_object_of_nested_values(schema, example):
    doc, _ = one_call(example)
    doc["calls"][0]["arguments"] = {"a": {"b": [{"c": "text"}, 12, True, None]}}
    assert errors_of(schema, doc) == []
    broken = copy.deepcopy(doc)
    broken["calls"][0]["arguments"] = ["not", "an", "object"]
    assert errors_of(schema, broken) != []


@pytest.mark.unit
def test_nested_argument_strings_are_limited_at_any_level(schema, example):
    doc, _ = one_call(example)
    doc["calls"][0]["arguments"] = {"a": {"b": ["x" * 501]}}
    assert errors_of(schema, doc) != []
    doc["calls"][0]["arguments"] = {"a": {"b": ["x" * 500]}}
    assert errors_of(schema, doc) == []


@pytest.mark.unit
def test_masked_values_are_labels_not_parts_of_the_secret(schema, example):
    doc, _ = one_call(example)
    doc["calls"][0]["arguments"] = {"token": "<masked>", "deep": {"password": "<masked>"}}
    assert errors_of(schema, doc) == []


@pytest.mark.unit
def test_time_is_utc_with_seconds_and_no_clock_inside(schema, example):
    doc, _ = one_call(example)
    doc["calls"][0]["ts"] = "2026-12-29 00:00:00"
    assert errors_of(schema, doc) != []
    doc["calls"][0]["ts"] = "2026-12-29T00:00:00Z"
    assert errors_of(schema, doc) == []


@pytest.mark.unit
def test_identifiers_have_their_forms(schema, example):
    doc, _ = one_call(example)
    for field, bad in (
        ("call_id", "short"),
        ("run_id", "short"),
        ("session", "short"),
        ("identity", "Bad Identity"),
        ("role", "Bad Role"),
        ("tool", "Bad Tool"),
    ):
        broken = copy.deepcopy(doc)
        broken["calls"][0][field] = bad
        assert errors_of(schema, broken) != [], field


@pytest.mark.unit
def test_code_is_empty_or_lowercase_and_object_may_be_empty(schema, example):
    doc, _ = one_call(example)
    doc["calls"][0]["code"] = ""
    doc["calls"][0]["object"] = ""
    assert errors_of(schema, doc) == []
    broken = copy.deepcopy(doc)
    broken["calls"][0]["code"] = "NO_RULE"
    assert errors_of(schema, broken) != []
