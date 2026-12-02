"""Tests for the book manifest contract."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from doc_lingo.book.validation import BookValidationError, validate_manifest

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/book/minimal/book.json"


@pytest.fixture
def manifest():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_accepts_manifest_without_changing_it(manifest):
    original = deepcopy(manifest)

    assert validate_manifest(manifest) is None
    assert manifest == original


def test_validation_is_independent_of_working_directory(manifest, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    validate_manifest(manifest)


@pytest.mark.parametrize("value", [None, [], "book", 42])
def test_rejects_non_object_root(value):
    with pytest.raises(BookValidationError, match="Invalid book manifest"):
        validate_manifest(value)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("schema_version",), "2.0"),
        (("book_id",), ""),
        (("language",), ""),
        (("source", "filename"), ""),
        (("source", "sha256"), "not-a-digest"),
        (("source", "page_count"), 0),
        (("source", "page_count"), 1.5),
        (("source", "page_count"), True),
        (("files", "content"), ""),
        (("files", "fonts"), None),
    ],
)
def test_rejects_invalid_values_with_location(manifest, path, value):
    container = manifest
    for key in path[:-1]:
        container = container[key]
    container[path[-1]] = value

    with pytest.raises(BookValidationError) as caught:
        validate_manifest(manifest)

    expected_location = "$." + ".".join(path)
    assert f"at {expected_location}:" in str(caught.value)


@pytest.mark.parametrize(
    "field",
    ["schema_version", "book_id", "language", "source", "files"],
)
def test_rejects_missing_manifest_fields(manifest, field):
    del manifest[field]

    with pytest.raises(BookValidationError) as caught:
        validate_manifest(manifest)

    assert field in str(caught.value)


@pytest.mark.parametrize(
    ("section", "field"),
    [
        ("source", "filename"),
        ("source", "sha256"),
        ("source", "page_count"),
        ("files", "content"),
        ("files", "fonts"),
        ("files", "layout"),
    ],
)
def test_rejects_missing_nested_fields(manifest, section, field):
    del manifest[section][field]

    with pytest.raises(BookValidationError) as caught:
        validate_manifest(manifest)

    assert f"at $.{section}:" in str(caught.value)
    assert field in str(caught.value)


@pytest.mark.parametrize("section", [None, "source", "files"])
def test_rejects_unknown_fields(manifest, section):
    container = manifest if section is None else manifest[section]
    container["unexpected"] = "value"

    with pytest.raises(BookValidationError, match="unexpected"):
        validate_manifest(manifest)
