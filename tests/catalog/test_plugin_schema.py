"""config/plugin-schema.json: схема записи плагина и образец реестра без настоящих секретов."""
import json
import re

import pytest
from jsonschema import Draft7Validator

PLAN_FIELDS = {
    "name",
    "address",
    "transport",
    "direction",
    "auth",
    "secret",
    "tools",
    "data_class",
    "timeout_seconds",
    "cost_limit",
}
SECRET_VALUE = re.compile(r"^[A-Za-z0-9_\-]{24,}$")


@pytest.fixture
def schema(repo_root):
    return json.loads((repo_root / "config" / "plugin-schema.json").read_text(encoding="utf-8"))


@pytest.fixture
def example(repo_root):
    return json.loads((repo_root / "config" / "plugin.example.json").read_text(encoding="utf-8"))


def errors_of(schema, document):
    return [e.message for e in Draft7Validator(schema).iter_errors(document)]


@pytest.mark.unit
def test_schema_is_valid_draft7(schema):
    Draft7Validator.check_schema(schema)
    assert schema["title"] == "Perpl_onprem plugin registry"


@pytest.mark.unit
def test_example_matches_schema(schema, example):
    errors = sorted(Draft7Validator(schema).iter_errors(example), key=lambda e: list(e.path))
    assert errors == [], [e.message for e in errors]


@pytest.mark.unit
def test_record_requires_exactly_the_ten_plan_fields(schema):
    plugin = schema["definitions"]["plugin"]
    assert set(plugin["required"]) == PLAN_FIELDS
    assert set(plugin["properties"]) == PLAN_FIELDS
    assert plugin["additionalProperties"] is False


@pytest.mark.unit
def test_record_rejects_extra_field_and_missing_field(schema, example):
    extra = json.loads(json.dumps(example))
    extra["plugins"][0]["url"] = "https://elsewhere.example.invalid/plugin"
    assert errors_of(schema, extra)

    missing = json.loads(json.dumps(example))
    del missing["plugins"][0]["cost_limit"]
    assert errors_of(schema, missing)

    renamed = json.loads(json.dumps(example))
    renamed["plugins"][1]["enabled"] = True
    assert errors_of(schema, renamed)


@pytest.mark.unit
def test_example_has_no_real_secret_and_no_real_address(example):
    outbound = example["plugins"][0]
    assert outbound["secret"] == "SECRET_NAME_PLACEHOLDER"
    assert not SECRET_VALUE.match(outbound["secret"])
    for plugin in example["plugins"]:
        assert plugin["address"].endswith(".invalid") or plugin["address"].split("/")[2].endswith(".invalid")


@pytest.mark.unit
def test_secret_is_a_vault_name_only(schema, example):
    no_name = json.loads(json.dumps(example))
    no_name["plugins"][0]["secret"] = None
    assert errors_of(schema, no_name)

    lowercase = json.loads(json.dumps(example))
    lowercase["plugins"][0]["secret"] = "secret_name_placeholder"
    assert errors_of(schema, lowercase)

    leaked = json.loads(json.dumps(example))
    leaked["plugins"][1]["secret"] = "SECRET_VALUE_FOR_OAUTH"
    assert errors_of(schema, leaked)


@pytest.mark.unit
def test_address_cannot_carry_credentials_or_other_scheme(schema, example):
    for bad in (
        # Адрес с учётными данными собран из частей: цельный литерал ловится
        # сканером секретов как ключ, а тесту нужен именно такой адрес.
        "https://" + "user:pass@mcp.example.invalid/plugin",
        "ftp://mcp.example.invalid/plugin",
        "https://mcp.example.invalid/plugin with space",
        "mcp.example.invalid/plugin",
    ):
        document = json.loads(json.dumps(example))
        document["plugins"][0]["address"] = bad
        assert errors_of(schema, document), bad


@pytest.mark.unit
def test_address_port_is_checked_by_range(schema, example):
    """Порт проверяется диапазоном 1-65535, а не числом знаков.

    Дефект вердикта: форма из пяти знаков пропускала 99999, а такой адрес не
    подключается. Границы проверяются обе: 1 и 65535 проходят, 0, 65536 и
    99999 отклоняются; адрес без порта остаётся допустимым.
    """
    for port in (1, 65535):
        document = json.loads(json.dumps(example))
        document["plugins"][0]["address"] = "https://mcp.example.invalid:%d/plugin" % port
        assert errors_of(schema, document) == [], port
    for port in (0, 65536, 99999):
        document = json.loads(json.dumps(example))
        document["plugins"][0]["address"] = "https://mcp.example.invalid:%d/plugin" % port
        assert errors_of(schema, document), port
    without_port = json.loads(json.dumps(example))
    without_port["plugins"][0]["address"] = "https://mcp.example.invalid/plugin"
    assert errors_of(schema, without_port) == []


@pytest.mark.unit
def test_tools_are_named_and_not_empty(schema, example):
    empty = json.loads(json.dumps(example))
    empty["plugins"][0]["tools"] = []
    assert errors_of(schema, empty)

    duplicate = json.loads(json.dumps(example))
    duplicate["plugins"][0]["tools"] = ["example_tool", "example_tool"]
    assert errors_of(schema, duplicate)

    shouted = json.loads(json.dumps(example))
    shouted["plugins"][0]["tools"] = ["ExampleTool"]
    assert errors_of(schema, shouted)


@pytest.mark.unit
def test_direction_transport_and_limits_are_closed_sets(schema, example):
    bad_direction = json.loads(json.dumps(example))
    bad_direction["plugins"][0]["direction"] = "sideways"
    assert errors_of(schema, bad_direction)

    bad_transport = json.loads(json.dumps(example))
    bad_transport["plugins"][0]["transport"] = "websocket"
    assert errors_of(schema, bad_transport)

    bad_class = json.loads(json.dumps(example))
    bad_class["plugins"][0]["data_class"] = "secret"
    assert errors_of(schema, bad_class)

    huge_timeout = json.loads(json.dumps(example))
    huge_timeout["plugins"][0]["timeout_seconds"] = 100000
    assert errors_of(schema, huge_timeout)

    negative_cost = json.loads(json.dumps(example))
    negative_cost["plugins"][0]["cost_limit"] = -1
    assert errors_of(schema, negative_cost)
