"""config/process-schema.json: схема описания процесса и образец с шагами трёх видов."""
import json

import pytest
from jsonschema import Draft7Validator

PROCESS_FIELDS = {
    "id",
    "version",
    "owner",
    "steps",
    "result_criteria",
    "retries",
    "stop_and_rollback",
}
STEP_FIELDS = {"id", "role", "tool", "kind", "execution"}


@pytest.fixture
def schema(repo_root):
    return json.loads((repo_root / "config" / "process-schema.json").read_text(encoding="utf-8"))


@pytest.fixture
def example(repo_root):
    return json.loads((repo_root / "config" / "process.example.json").read_text(encoding="utf-8"))


def errors_of(schema, document):
    return [e.message for e in Draft7Validator(schema).iter_errors(document)]


def with_execution(example, index, execution):
    document = json.loads(json.dumps(example))
    document["processes"][0]["steps"][index]["execution"] = execution
    return document


@pytest.mark.unit
def test_schema_is_valid_draft7(schema):
    Draft7Validator.check_schema(schema)
    assert schema["title"] == "Perpl_onprem process description"


@pytest.mark.unit
def test_example_matches_schema(schema, example):
    errors = sorted(Draft7Validator(schema).iter_errors(example), key=lambda e: list(e.path))
    assert errors == [], [e.message for e in errors]


@pytest.mark.unit
def test_process_requires_exactly_the_seven_fields(schema):
    process = schema["definitions"]["process"]
    assert set(process["required"]) == PROCESS_FIELDS
    assert set(process["properties"]) == PROCESS_FIELDS
    assert process["additionalProperties"] is False


@pytest.mark.unit
def test_step_requires_exactly_the_five_fields(schema):
    step = schema["definitions"]["step"]
    assert set(step["required"]) == STEP_FIELDS
    assert set(step["properties"]) == STEP_FIELDS
    assert step["additionalProperties"] is False


@pytest.mark.unit
def test_process_rejects_extra_field_and_missing_field(schema, example):
    extra = json.loads(json.dumps(example))
    extra["processes"][0]["approval"] = "approved"
    assert errors_of(schema, extra)

    missing = json.loads(json.dumps(example))
    del missing["processes"][0]["stop_and_rollback"]
    assert errors_of(schema, missing)

    step_extra = json.loads(json.dumps(example))
    step_extra["processes"][0]["steps"][0]["timeout"] = 30
    assert errors_of(schema, step_extra)


@pytest.mark.unit
def test_calculation_and_formal_check_cannot_be_executed_by_a_model(schema, example):
    for index in (1, 2):
        for execution in ("code", "it_system"):
            accepted = with_execution(example, index, execution)
            assert errors_of(schema, accepted) == [], (index, execution)
        rejected = with_execution(example, index, "model")
        assert errors_of(schema, rejected), index


@pytest.mark.unit
def test_regular_step_may_be_executed_by_a_model(schema, example):
    assert errors_of(schema, with_execution(example, 0, "model")) == []
    assert errors_of(schema, with_execution(example, 0, "code")) == []


@pytest.mark.unit
def test_kind_and_execution_are_closed_sets(schema, example):
    bad_kind = json.loads(json.dumps(example))
    bad_kind["processes"][0]["steps"][0]["kind"] = "magic"
    assert errors_of(schema, bad_kind)

    bad_execution = json.loads(json.dumps(example))
    bad_execution["processes"][0]["steps"][0]["execution"] = "agent"
    assert errors_of(schema, bad_execution)


@pytest.mark.unit
def test_version_id_and_owner_are_named(schema, example):
    for bad in ("v1", "latest", "1.0.0.0"):
        rejected = json.loads(json.dumps(example))
        rejected["processes"][0]["version"] = bad
        assert errors_of(schema, rejected), bad

    for bad in ("Example-Process", "ab", "-example"):
        rejected = json.loads(json.dumps(example))
        rejected["processes"][0]["id"] = bad
        assert errors_of(schema, rejected), bad

    upper_owner = json.loads(json.dumps(example))
    upper_owner["processes"][0]["owner"] = "Owner"
    assert errors_of(schema, upper_owner)


@pytest.mark.unit
def test_steps_are_not_empty_and_need_a_role(schema, example):
    empty = json.loads(json.dumps(example))
    empty["processes"][0]["steps"] = []
    assert errors_of(schema, empty)

    no_role = json.loads(json.dumps(example))
    del no_role["processes"][0]["steps"][0]["role"]
    assert errors_of(schema, no_role)

    tool_null = json.loads(json.dumps(example))
    tool_null["processes"][0]["steps"][0]["tool"] = None
    assert errors_of(schema, tool_null) == []


@pytest.mark.unit
def test_retries_and_stop_order_are_bounded(schema, example):
    for bad in (-1, 11, "2", 2.5):
        rejected = json.loads(json.dumps(example))
        rejected["processes"][0]["retries"]["max"] = bad
        assert errors_of(schema, rejected), bad

    bad_exhausted = json.loads(json.dumps(example))
    bad_exhausted["processes"][0]["retries"]["on_exhausted"] = "ignore"
    assert errors_of(schema, bad_exhausted)

    empty_order = json.loads(json.dumps(example))
    empty_order["processes"][0]["stop_and_rollback"] = []
    assert errors_of(schema, empty_order)

    empty_criteria = json.loads(json.dumps(example))
    empty_criteria["processes"][0]["result_criteria"] = ""
    assert errors_of(schema, empty_criteria)


@pytest.mark.unit
def test_duplicate_step_ids_are_left_to_the_guard(schema, example):
    duplicate = json.loads(json.dumps(example))
    duplicate["processes"][0]["steps"][1]["id"] = duplicate["processes"][0]["steps"][0]["id"]
    assert errors_of(schema, duplicate) == []
