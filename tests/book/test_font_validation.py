"""Tests for required font information and resource identities."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from doc_lingo.book.validation import BookValidationError, validate_fonts

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/book/minimal/fonts.json"


@pytest.fixture
def inventory():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_accepts_inventory_without_changing_original_names(inventory):
    original = deepcopy(inventory)

    assert validate_fonts(inventory) is None
    assert inventory == original


def test_accepts_empty_inventory():
    validate_fonts({"schema_version": "1.0", "fonts": []})


def test_validation_is_independent_of_working_directory(inventory, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    validate_fonts(inventory)


@pytest.mark.parametrize("value", [None, [], "fonts", 42])
def test_rejects_non_object_root(value):
    with pytest.raises(BookValidationError, match="Invalid book fonts"):
        validate_fonts(value)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema_version", "2.0"),
        ("fonts", {}),
        ("unexpected", True),
    ],
)
def test_rejects_invalid_root_fields(inventory, field, value):
    inventory[field] = value

    with pytest.raises(BookValidationError):
        validate_fonts(inventory)


@pytest.mark.parametrize("field", ["schema_version", "fonts"])
def test_rejects_missing_root_fields(inventory, field):
    del inventory[field]

    with pytest.raises(BookValidationError):
        validate_fonts(inventory)


@pytest.mark.parametrize(
    "field",
    [
        "id",
        "source_name",
        "family",
        "style",
        "embedded",
        "subset",
        "identification",
    ],
)
def test_rejects_missing_font_fields(inventory, field):
    del inventory["fonts"][0][field]

    with pytest.raises(BookValidationError):
        validate_fonts(inventory)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("id", ""),
        ("id", "   "),
        ("source_name", ""),
        ("source_name", 42),
        ("family", ""),
        ("family", "   "),
        ("family", 42),
        ("style", ""),
        ("style", "   "),
        ("style", False),
        ("embedded", "true"),
        ("embedded", 1),
        ("subset", "false"),
        ("subset", 0),
        ("identification", "verified"),
        ("identification", None),
        ("unexpected", True),
    ],
)
def test_rejects_invalid_font_fields_with_location(inventory, field, value):
    inventory["fonts"][0][field] = value

    with pytest.raises(BookValidationError) as caught:
        validate_fonts(inventory)

    assert "$.fonts[0]" in str(caught.value)


@pytest.mark.parametrize(
    "field",
    ["source_name", "family", "style", "embedded", "subset"],
)
def test_accepts_explicitly_unknown_values(inventory, field):
    inventory["fonts"][0][field] = None

    validate_fonts(inventory)


@pytest.mark.parametrize("field", ["embedded", "subset"])
@pytest.mark.parametrize("value", [True, False, None])
def test_preserves_font_status_without_coercion(inventory, field, value):
    inventory["fonts"][0][field] = value

    validate_fonts(inventory)

    assert inventory["fonts"][0][field] is value


@pytest.mark.parametrize("identification", ["metadata", "inferred", "unknown"])
def test_accepts_identification_categories(inventory, identification):
    inventory["fonts"][0]["identification"] = identification

    validate_fonts(inventory)


def test_rejects_duplicate_ids_even_when_font_names_differ(inventory):
    inventory["fonts"][1]["id"] = inventory["fonts"][0]["id"]

    with pytest.raises(BookValidationError) as caught:
        validate_fonts(inventory)

    message = str(caught.value)
    assert "duplicate font ID 'font-000001'" in message
    assert "$.fonts[1].id" in message
    assert "$.fonts[0].id" in message


def test_accepts_same_font_name_for_distinct_resources(inventory):
    second = deepcopy(inventory["fonts"][0])
    second["id"] = "font-000003"
    inventory["fonts"].append(second)

    validate_fonts(inventory)
