"""config/doc-links-schema.json: схема реестра ссылок стека и образец.

Ссылка этапа 7.7 указывает на конкретную версию, а не на «текущий документ»,
поэтому внутренняя ссылка без версии отклоняется, а внешняя с версией тоже:
у чужой страницы нет нашей версии, и выдуманная версия скрыла бы, что ссылка
внешняя.
"""
import copy
import json

import pytest
from jsonschema import Draft7Validator


@pytest.fixture
def schema(repo_root):
    return json.loads((repo_root / "config" / "doc-links-schema.json").read_text(encoding="utf-8"))


@pytest.fixture
def example(repo_root):
    return json.loads((repo_root / "config" / "doc-links.example.json").read_text(encoding="utf-8"))


def errors_of(schema, document):
    return [e.message for e in Draft7Validator(schema).iter_errors(document)]


def link_of(example, kind):
    doc = copy.deepcopy(example)
    link = [item for item in doc["links"] if item["kind"] == kind][0]
    return doc, link


@pytest.mark.unit
def test_schema_is_valid_draft7(schema):
    Draft7Validator.check_schema(schema)


@pytest.mark.unit
def test_example_passes(schema, example):
    assert errors_of(schema, example) == []


@pytest.mark.unit
def test_document_link_requires_a_version(schema, example):
    doc, link = link_of(example, "document")
    del link["version"]
    assert errors_of(schema, doc)


@pytest.mark.unit
def test_url_link_forbids_a_version(schema, example):
    doc, link = link_of(example, "url")
    link["version"] = "1.0.0"
    assert errors_of(schema, doc)


@pytest.mark.unit
def test_url_link_must_be_https(schema, example):
    doc, link = link_of(example, "url")
    link["target"] = "http://www.prefect.io/docs"
    assert errors_of(schema, doc)
    link["target"] = "https://www.prefect.io/docs/v3/concepts/artifacts"
    assert errors_of(schema, doc) == []


@pytest.mark.unit
def test_document_link_target_is_a_registered_identifier(schema, example):
    doc, link = link_of(example, "document")
    link["target"] = "perpl docs index"
    assert errors_of(schema, doc)
    link["target"] = "perpl-docs-index"
    assert errors_of(schema, doc) == []


@pytest.mark.unit
def test_unknown_kind_is_refused(schema, example):
    doc, link = link_of(example, "url")
    link["kind"] = "file"
    assert errors_of(schema, doc)


@pytest.mark.unit
def test_link_names_the_document_that_holds_it(schema, example):
    doc, link = link_of(example, "document")
    del link["document"]
    assert errors_of(schema, doc)


@pytest.mark.unit
def test_undeclared_link_field_is_refused(schema, example):
    doc, link = link_of(example, "document")
    link["comment"] = "лишнее"
    assert errors_of(schema, doc)


@pytest.mark.unit
def test_identifier_is_lowercase(schema, example):
    doc, link = link_of(example, "document")
    link["id"] = "Perpl-Plan-Index"
    assert errors_of(schema, doc)


@pytest.mark.unit
def test_empty_registry_is_allowed_and_top_level_is_strict(schema, example):
    doc = copy.deepcopy(example)
    doc["links"] = []
    assert errors_of(schema, doc) == []
    doc = copy.deepcopy(example)
    doc["version"] = 2
    assert errors_of(schema, doc)
    doc = copy.deepcopy(example)
    doc["note"] = "лишнее"
    assert errors_of(schema, doc)
