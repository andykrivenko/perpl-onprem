"""config/docs-registry-schema.json: схема реестра документов стека и образец.

Схема этапа 7.7 держит то, что план требует от метаданных документа:
идентификатор, версию, владельца, источник, дату, срок хранения, доступ и
ссылки. Реестр уже разъехался на три разных состава полей, поэтому лишнее
поле обязано ломать проверку, а не игнорироваться.
"""
import copy
import json

import pytest
from jsonschema import Draft7Validator

DOC_FIELDS = {
    "id",
    "file",
    "title",
    "version",
    "registered",
    "revised",
    "size",
    "sha256",
    "owner",
    "access",
    "retention",
    "links",
    "acceptance",
}


@pytest.fixture
def schema(repo_root):
    return json.loads((repo_root / "config" / "docs-registry-schema.json").read_text(encoding="utf-8"))


@pytest.fixture
def example(repo_root):
    return json.loads((repo_root / "config" / "docs-registry.example.json").read_text(encoding="utf-8"))


def errors_of(schema, document):
    return [e.message for e in Draft7Validator(schema).iter_errors(document)]


def plain_doc(example):
    doc = copy.deepcopy(example)
    return doc, doc["documents"][2]


@pytest.mark.unit
def test_schema_is_valid_draft7(schema):
    Draft7Validator.check_schema(schema)


@pytest.mark.unit
def test_example_passes(schema, example):
    assert errors_of(schema, example) == []


@pytest.mark.unit
def test_every_document_has_the_thirteen_fields(schema, example):
    for record in example["documents"]:
        assert DOC_FIELDS <= set(record)


@pytest.mark.unit
def test_undeclared_document_field_is_refused(schema, example):
    doc, record = plain_doc(example)
    record["comment"] = "лишнее поле"
    assert errors_of(schema, doc)


@pytest.mark.unit
def test_owner_is_required(schema, example):
    doc, record = plain_doc(example)
    del record["owner"]
    assert errors_of(schema, doc)


@pytest.mark.unit
def test_owner_must_be_a_lowercase_login(schema, example):
    doc, record = plain_doc(example)
    record["owner"] = "Andrey"
    assert errors_of(schema, doc)


@pytest.mark.unit
def test_access_allows_a_single_login_or_all(schema, example):
    doc, record = plain_doc(example)
    record["access"] = "All"
    assert errors_of(schema, doc)
    record["access"] = "andykrivenko"
    assert errors_of(schema, doc) == []


@pytest.mark.unit
def test_source_is_optional_but_strict_when_present(schema, example):
    doc, record = plain_doc(example)
    del record["source"]
    assert errors_of(schema, doc) == []
    record["source"] = {"kind": "chat", "ref": "переписка"}
    assert errors_of(schema, doc)


@pytest.mark.unit
def test_source_document_kind_points_at_a_registered_identifier(schema, example):
    doc, record = plain_doc(example)
    record["source"] = {"kind": "document", "ref": "perpl-docs-index"}
    assert errors_of(schema, doc) == []
    record["source"] = {"kind": "document", "ref": "Not An Id"}
    assert errors_of(schema, doc)


@pytest.mark.unit
def test_retention_is_null_or_positive_days(schema, example):
    doc, record = plain_doc(example)
    assert record["retention"] is None
    record["retention"] = 365
    assert errors_of(schema, doc) == []
    record["retention"] = 0
    assert errors_of(schema, doc)
    record["retention"] = "365"
    assert errors_of(schema, doc)


@pytest.mark.unit
def test_version_needs_three_parts(schema, example):
    doc, record = plain_doc(example)
    record["version"] = "1.0"
    assert errors_of(schema, doc)


@pytest.mark.unit
def test_sha256_is_uppercase_hex_of_64(schema, example):
    doc, record = plain_doc(example)
    record["sha256"] = "a" * 64
    assert errors_of(schema, doc)
    record["sha256"] = "ABC"
    assert errors_of(schema, doc)


@pytest.mark.unit
def test_registered_is_a_date_and_revised_may_carry_the_moment(schema, example):
    doc, record = plain_doc(example)
    record["registered"] = "2026-12-22T10:00:00Z"
    assert errors_of(schema, doc)
    record["registered"] = "2026-12-22"
    record["revised"] = "2026-12-29T01:14:10Z"
    assert errors_of(schema, doc) == []
    record["revised"] = None
    assert errors_of(schema, doc) == []


@pytest.mark.unit
def test_snapshot_fields_come_only_as_a_pair(schema, example):
    doc = copy.deepcopy(example)
    snapshot = [r for r in doc["documents"] if "snapshot_at" in r][0]
    snapshot["snapshot_at"] = "2026-12-23T01:14:10Z"
    assert errors_of(schema, doc) == []
    del snapshot["snapshot_source"]
    assert errors_of(schema, doc)
    snapshot["snapshot_source"] = "state\\params\\baseline.json"
    del snapshot["snapshot_at"]
    assert errors_of(schema, doc)


@pytest.mark.unit
def test_acceptance_is_null_or_a_complete_record(schema, example):
    doc, record = plain_doc(example)
    assert record["acceptance"] is None
    record["acceptance"] = {"version": "1.2.0", "date": "2026-12-29", "accepted_by": "andykrivenko"}
    assert errors_of(schema, doc)
    record["acceptance"]["evidence"] = "живая сверка"
    assert errors_of(schema, doc) == []
    record["acceptance"]["comment"] = "лишнее"
    assert errors_of(schema, doc)


@pytest.mark.unit
def test_links_are_identifiers_and_must_be_unique(schema, example):
    doc, record = plain_doc(example)
    record["links"] = ["perpl-plan-index", "perpl-plan-index"]
    assert errors_of(schema, doc)
    record["links"] = ["perpl-plan-index", "perpl-plan-prefect-artifacts"]
    assert errors_of(schema, doc) == []


@pytest.mark.unit
def test_top_level_needs_the_seven_keys_and_no_more(schema, example):
    doc = copy.deepcopy(example)
    del doc["rule"]
    assert errors_of(schema, doc)
    doc = copy.deepcopy(example)
    doc["owner_note"] = "лишнее"
    assert errors_of(schema, doc)
    doc = copy.deepcopy(example)
    doc["documents"] = []
    assert errors_of(schema, doc)
