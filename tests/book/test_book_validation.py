"""Tests for cross-document book consistency."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from doc_lingo.book.validation import BookValidationError, validate_book

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixtures/book/minimal"


@pytest.fixture
def book():
    filenames = {
        "manifest": "book.json",
        "content": "content.json",
        "fonts": "fonts.json",
        "layout": "layout.json",
    }
    return {
        name: json.loads((FIXTURE_DIR / filename).read_text(encoding="utf-8"))
        for name, filename in filenames.items()
    }


def test_accepts_book_without_modifying_data(book):
    original = deepcopy(book)

    assert validate_book(**book) is None
    assert book == original


@pytest.mark.parametrize("part", ["manifest", "content", "fonts", "layout"])
def test_validates_each_document_before_cross_references(book, part):
    book[part] = None

    with pytest.raises(BookValidationError):
        validate_book(**book)


@pytest.mark.parametrize("part", ["manifest", "content", "fonts", "layout"])
def test_rejects_unsupported_version_in_each_document(book, part):
    book[part]["schema_version"] = "2.0"

    with pytest.raises(BookValidationError):
        validate_book(**book)


@pytest.mark.parametrize("page_count", [1, 3])
def test_rejects_page_count_mismatch(book, page_count):
    book["manifest"]["source"]["page_count"] = page_count

    with pytest.raises(BookValidationError) as caught:
        validate_book(**book)

    message = str(caught.value)
    assert "$.pages" in message
    assert f"expected {page_count} pages from manifest, found 2" in message


def test_rejects_missing_page_despite_matching_count(book):
    book["layout"]["pages"][1]["number"] = 3

    with pytest.raises(BookValidationError) as caught:
        validate_book(**book)

    message = str(caught.value)
    assert "$.pages[1].number" in message
    assert "between 1 and 2, found 3" in message


def test_accepts_pages_in_different_storage_order(book):
    book["layout"]["pages"].reverse()
    original = deepcopy(book)

    validate_book(**book)

    assert book == original


def test_rejects_unknown_layout_reference(book):
    book["content"]["blocks"][1]["layout_refs"] = ["missing-region"]

    with pytest.raises(BookValidationError) as caught:
        validate_book(**book)

    message = str(caught.value)
    assert "$.blocks[1].layout_refs[0]" in message
    assert "unknown layout region 'missing-region'" in message


def test_checks_every_layout_reference(book):
    book["content"]["blocks"][0]["layout_refs"].append("missing-region")

    with pytest.raises(BookValidationError) as caught:
        validate_book(**book)

    assert "$.blocks[0].layout_refs[1]" in str(caught.value)


def test_accepts_shared_layout_reference(book):
    book["content"]["blocks"][1]["layout_refs"] = ["layout-000001"]

    validate_book(**book)


def test_accepts_unused_layout_region(book):
    book["content"]["blocks"][1]["layout_refs"] = []

    validate_book(**book)


def test_accepts_multiple_regions_for_one_block(book):
    book["content"]["blocks"][1]["layout_refs"] = [
        "layout-000001",
        "layout-000002",
    ]

    validate_book(**book)


def test_rejects_unknown_font_reference(book):
    book["layout"]["regions"][1]["text_runs"][1]["font_id"] = "missing-font"

    with pytest.raises(BookValidationError) as caught:
        validate_book(**book)

    message = str(caught.value)
    assert "$.regions[1].text_runs[1].font_id" in message
    assert "unknown font ID 'missing-font'" in message


def test_accepts_unknown_fonts_when_explicitly_null(book):
    book["fonts"]["fonts"] = []
    for region in book["layout"]["regions"]:
        for run in region["text_runs"]:
            run["font_id"] = None

    validate_book(**book)


def test_rejects_empty_inventory_when_font_is_referenced(book):
    book["fonts"]["fonts"] = []

    with pytest.raises(BookValidationError, match="unknown font ID"):
        validate_book(**book)


def test_accepts_unused_font_entries(book):
    unused = deepcopy(book["fonts"]["fonts"][0])
    unused["id"] = "unused-font"
    book["fonts"]["fonts"].append(unused)

    validate_book(**book)


def test_does_not_require_referenced_files_to_exist(book, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    validate_book(**book)

    assert list(tmp_path.iterdir()) == []


def test_does_not_claim_source_reference_resolution(book):
    book["content"]["blocks"][2]["source_refs"] = ["unresolved-source-object"]

    validate_book(**book)


def test_accepts_explicit_page_selection(book):
    book["manifest"]["selected_pages"] = [1]
    book["layout"]["pages"] = book["layout"]["pages"][:1]

    validate_book(**book)


@pytest.mark.parametrize("selection", [[], [0], [3], [1, 1], [True]])
def test_rejects_invalid_page_selection(book, selection):
    book["manifest"]["selected_pages"] = selection

    with pytest.raises(BookValidationError):
        validate_book(**book)


def test_rejects_layout_with_wrong_selected_page(book):
    book["manifest"]["selected_pages"] = [2]
    book["layout"]["pages"] = book["layout"]["pages"][:1]

    with pytest.raises(BookValidationError, match="do not match selected_pages"):
        validate_book(**book)
