"""Tests for readable block inspection without changing book data."""

from copy import deepcopy
from pathlib import Path
from typing import Any, cast

import pytest

from doc_lingo.book import load_book
from doc_lingo.book.reports import render_text_blocks

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixtures/book/minimal"


@pytest.fixture
def book():
    return load_book(FIXTURE_DIR)


def test_reports_ids_pages_types_and_original_text(book):
    report = render_text_blocks(book)

    assert "# Text blocks" in report
    assert "Total blocks: 3" in report
    assert "- ID: block-000001" in report
    assert "- PDF pages: 1" in report
    assert "- Type: heading" in report
    assert "Introduction" in report
    assert "Machine learning identifies patterns in examples." in report
    assert "- PDF pages: not assigned" in report
    assert "- Reason:" in report
    assert "No extracted text is available" in report
    assert report.index("block-000001") < report.index("block-000002")
    assert report.index("block-000002") < report.index("block-000003")


def test_does_not_change_book_data(book):
    original = deepcopy(book)

    render_text_blocks(book)

    assert book == original


@pytest.mark.parametrize(
    "text",
    [
        "First line.\nSecond line.",
        "First line.\nSecond line.\n",
        "# Heading\n**literal emphasis**\n<div>literal HTML</div>",
        "```python\nprint('example')\n```\n````",
        "Änderungen und größere Textblöcke.",
    ],
)
def test_preserves_text_with_safe_markdown_fences(book, text):
    content = cast(dict[str, Any], book.content)
    content["blocks"][0]["text"] = text

    report = render_text_blocks(book)

    fence = "```"
    while fence in text:
        fence += "`"
    ending = "" if text.endswith("\n") else "\n"
    assert f"{fence}text\n{text}{ending}{fence}" in report


def test_reports_distinct_pages_in_numeric_order(book):
    content = cast(dict[str, Any], book.content)
    layout = cast(dict[str, Any], book.layout)
    layout["regions"].append(
        {
            "id": "layout-page-2",
            "page": 2,
        }
    )
    content["blocks"][0]["layout_refs"] = [
        "layout-page-2",
        "layout-000001",
        "layout-000002",
    ]

    report = render_text_blocks(book)

    assert "- PDF pages: 1, 2" in report


def test_escapes_reason_metadata(book):
    content = cast(dict[str, Any], book.content)
    content["blocks"][2]["reason"] = "Unknown <tag>\nwith *markup*"

    report = render_text_blocks(book)

    assert r"- Reason: Unknown \<tag\> with \*markup\*" in report


def test_reports_empty_content(book):
    content = cast(dict[str, Any], book.content)
    content["blocks"] = []

    report = render_text_blocks(book)

    assert "Total blocks: 0" in report
    assert "## Block" not in report


@pytest.mark.parametrize(
    "character",
    ["\x00", "\x01", "\x08", "\x0b", "\x1b", "\x1d", "\x1f", "\x7f", "\x85"],
)
def test_displays_control_characters_without_changing_source(book, character):
    content = cast(dict[str, Any], book.content)
    original_text = f"Before{character}after"
    content["blocks"][0]["text"] = original_text

    report = render_text_blocks(book)

    assert character not in report
    assert f"Before[U+{ord(character):04X}]after" in report
    assert content["blocks"][0]["text"] == original_text


@pytest.mark.parametrize(
    ("level", "expected"),
    [(2, "2"), (None, "unknown")],
)
def test_reports_heading_level(book, level, expected):
    content = cast(dict[str, Any], book.content)
    content["blocks"][0]["level"] = level

    report = render_text_blocks(book)

    assert f"- Heading level: {expected}" in report
