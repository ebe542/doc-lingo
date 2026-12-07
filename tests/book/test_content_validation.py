"""Tests for semantic content structure and block identities."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from doc_lingo.book.validation import BookValidationError, validate_content

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/book/minimal/content.json"


@pytest.fixture
def content():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_accepts_content_without_changing_text_or_order(content):
    original = deepcopy(content)

    assert validate_content(content) is None
    assert content == original


def test_accepts_empty_block_list():
    validate_content({"schema_version": "1.0", "blocks": []})


def test_accepts_unknown_block_with_extracted_text(content):
    content["blocks"][2]["text"] = "Unclassified source text."

    validate_content(content)


def test_accepts_multiple_layout_references(content):
    content["blocks"][1]["layout_refs"] = ["page-1-layout", "page-2-layout"]

    validate_content(content)


def test_accepts_shared_source_reference_between_blocks(content):
    content["blocks"][1]["source_refs"] = content["blocks"][0]["source_refs"].copy()

    validate_content(content)


def test_validation_is_independent_of_working_directory(content, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    validate_content(content)


@pytest.mark.parametrize("value", [None, [], "content", 42])
def test_rejects_non_object_root(value):
    with pytest.raises(BookValidationError, match="Invalid book content"):
        validate_content(value)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema_version", "2.0"),
        ("blocks", {}),
        ("unexpected", True),
    ],
)
def test_rejects_invalid_root_fields(content, field, value):
    content[field] = value

    with pytest.raises(BookValidationError):
        validate_content(content)


@pytest.mark.parametrize("field", ["schema_version", "blocks"])
def test_rejects_missing_root_fields(content, field):
    del content[field]

    with pytest.raises(BookValidationError):
        validate_content(content)


@pytest.mark.parametrize(
    ("index", "field"),
    [
        (0, "id"),
        (0, "type"),
        (0, "source_refs"),
        (0, "layout_refs"),
        (0, "text"),
        (0, "level"),
        (1, "text"),
        (2, "reason"),
    ],
)
def test_rejects_missing_block_fields(content, index, field):
    del content["blocks"][index][field]

    with pytest.raises(BookValidationError):
        validate_content(content)


@pytest.mark.parametrize(
    ("index", "field", "value"),
    [
        (0, "id", ""),
        (0, "id", "   "),
        (0, "type", "table"),
        (0, "text", ""),
        (0, "level", 0),
        (0, "level", 1.5),
        (0, "level", True),
        (0, "reason", "Not allowed on headings."),
        (1, "text", " \n\t"),
        (1, "level", 1),
        (1, "reason", "Not allowed on paragraphs."),
        (2, "reason", ""),
        (2, "level", 1),
        (2, "text", 42),
        (0, "source_refs", []),
        (0, "source_refs", [""]),
        (0, "source_refs", ["source-1", "source-1"]),
        (0, "layout_refs", ["layout-1", "layout-1"]),
        (0, "layout_refs", [" "]),
        (0, "layout_refs", "layout-1"),
        (0, "unexpected", True),
    ],
)
def test_rejects_invalid_block_fields(content, index, field, value):
    content["blocks"][index][field] = value

    with pytest.raises(BookValidationError):
        validate_content(content)


def test_rejects_duplicate_ids_even_when_block_contents_differ(content):
    content["blocks"][1]["id"] = content["blocks"][0]["id"]

    with pytest.raises(BookValidationError) as caught:
        validate_content(content)

    message = str(caught.value)
    assert "duplicate block ID 'block-000001'" in message
    assert "$.blocks[1].id" in message
    assert "$.blocks[0].id" in message


def test_accepts_identical_text_with_different_ids(content):
    second = deepcopy(content["blocks"][1])
    second["id"] = "block-000004"
    content["blocks"].append(second)

    validate_content(content)


def test_accepts_heading_with_unknown_level(content):
    content["blocks"][0]["level"] = None

    validate_content(content)


@pytest.mark.parametrize("index", [1, 2])
def test_unknown_level_is_not_allowed_on_other_block_types(content, index):
    content["blocks"][index]["level"] = None

    with pytest.raises(BookValidationError):
        validate_content(content)
