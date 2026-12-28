"""config/document-schema.json: схема записи документа и образец без настоящих путей и личностей."""
import json

import pytest
from jsonschema import Draft7Validator

METADATA_FIELDS = {
    "id",
    "scope",
    "owner",
    "session",
    "source",
    "version",
    "retention_days",
    "access",
}


@pytest.fixture
def schema(repo_root):
    return json.loads((repo_root / "config" / "document-schema.json").read_text(encoding="utf-8"))


@pytest.fixture
def example(repo_root):
    return json.loads((repo_root / "config" / "document.example.json").read_text(encoding="utf-8"))


def errors_of(schema, document):
    return [e.message for e in Draft7Validator(schema).iter_errors(document)]


@pytest.mark.unit
def test_schema_is_valid_draft7(schema):
    Draft7Validator.check_schema(schema)
    assert schema["title"] == "Perpl_onprem document registry"


@pytest.mark.unit
def test_example_matches_schema(schema, example):
    errors = sorted(Draft7Validator(schema).iter_errors(example), key=lambda e: list(e.path))
    assert errors == [], [e.message for e in errors]


@pytest.mark.unit
def test_record_requires_exactly_the_eight_metadata_fields(schema):
    document = schema["definitions"]["document"]
    assert set(document["required"]) == METADATA_FIELDS
    assert set(document["properties"]) == METADATA_FIELDS
    assert document["additionalProperties"] is False


@pytest.mark.unit
def test_record_rejects_extra_field_and_missing_field(schema, example):
    for extra_name, extra_value in (("path", "C:/elsewhere/document.txt"), ("enabled", True)):
        extra = json.loads(json.dumps(example))
        extra["documents"][0][extra_name] = extra_value
        assert errors_of(schema, extra), extra_name

    missing = json.loads(json.dumps(example))
    del missing["documents"][0]["access"]
    assert errors_of(schema, missing)


@pytest.mark.unit
def test_session_scope_requires_session_and_library_scope_forbids_it(schema, example):
    no_session = json.loads(json.dumps(example))
    no_session["documents"][0]["session"] = None
    assert errors_of(schema, no_session)

    library_with_session = json.loads(json.dumps(example))
    library_with_session["documents"][1]["session"] = "SESSION_ID_PLACEHOLDER"
    assert errors_of(schema, library_with_session)

    session_without_scope = json.loads(json.dumps(example))
    del session_without_scope["documents"][0]["scope"]
    assert errors_of(schema, session_without_scope)


@pytest.mark.unit
def test_access_all_is_library_only(schema, example):
    session_all = json.loads(json.dumps(example))
    session_all["documents"][0]["access"] = ["all"]
    assert errors_of(schema, session_all)

    library_named = json.loads(json.dumps(example))
    library_named["documents"][1]["access"] = ["owner_placeholder"]
    assert errors_of(schema, library_named) == []


@pytest.mark.unit
def test_access_is_named_and_not_empty(schema, example):
    empty = json.loads(json.dumps(example))
    empty["documents"][1]["access"] = []
    assert errors_of(schema, empty)

    duplicate = json.loads(json.dumps(example))
    duplicate["documents"][1]["access"] = ["all", "all"]
    assert errors_of(schema, duplicate)

    shouted = json.loads(json.dumps(example))
    shouted["documents"][1]["access"] = ["Owner"]
    assert errors_of(schema, shouted)

    anonymous = json.loads(json.dumps(example))
    anonymous["documents"][1]["access"] = [""]
    assert errors_of(schema, anonymous)


@pytest.mark.unit
def test_retention_bounds(schema, example):
    for good in (0, 3650):
        accepted = json.loads(json.dumps(example))
        accepted["documents"][0]["retention_days"] = good
        assert errors_of(schema, accepted) == [], good

    for bad in (-1, 3651, "7", 7.5):
        rejected = json.loads(json.dumps(example))
        rejected["documents"][0]["retention_days"] = bad
        assert errors_of(schema, rejected), bad


@pytest.mark.unit
def test_version_is_numeric_and_dotted(schema, example):
    for bad in ("v1", "latest", "1.", "1.0.0.0", ""):
        rejected = json.loads(json.dumps(example))
        rejected["documents"][0]["version"] = bad
        assert errors_of(schema, rejected), bad

    for good in ("1", "1.2", "1.2.3"):
        accepted = json.loads(json.dumps(example))
        accepted["documents"][0]["version"] = good
        assert errors_of(schema, accepted) == [], good


@pytest.mark.unit
def test_id_and_source_are_named_identifiers(schema, example):
    for bad in ("Example-Document", "ab", "-example", "example document"):
        rejected = json.loads(json.dumps(example))
        rejected["documents"][0]["id"] = bad
        assert errors_of(schema, rejected), bad

    for bad in ("Upload", "", "up load"):
        rejected = json.loads(json.dumps(example))
        rejected["documents"][0]["source"] = bad
        assert errors_of(schema, rejected), bad


@pytest.mark.unit
def test_example_carries_no_path_and_no_real_values(example):
    text = json.dumps(example)
    assert "path" not in example["documents"][0]
    assert "C:" not in text and "C:\\\\" not in text
    for document in example["documents"]:
        assert document["session"] is None or document["session"].endswith("PLACEHOLDER")
