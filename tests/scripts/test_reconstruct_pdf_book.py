"""Tests for the reconstruction command and its generated reports."""

import json

import pymupdf
import pytest

from doc_lingo.book import load_book
from scripts.reconstruct_pdf_book import main


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "example.pdf"
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((50, 70), "Example book text.")
        document.save(path)
    return path


def test_command_creates_valid_package_and_reports(source, tmp_path, capsys):
    destination = tmp_path / "book"

    result = main(
        [
            str(source),
            "--output",
            str(destination),
            "--language",
            "en",
        ]
    )

    assert result == 0
    load_book(destination)

    report = (destination / "Text-blocks.md").read_text(encoding="utf-8")
    assert "Example book text." in report
    assert "- PDF pages: 1" in report
    assert "- Type: unknown" in report

    for filename in ["Text-blocks.md", "Fonts.md", "Notes.md"]:
        assert (destination / filename).is_file()
        assert b"\r\n" not in (destination / filename).read_bytes()

    captured = capsys.readouterr()
    assert "Book reconstruction complete:" in captured.out
    assert str(destination / "Text-blocks.md") in captured.out
    assert "review remain pending" in captured.out
    assert captured.err == ""


def test_missing_source_reports_failure_without_success_message(tmp_path, capsys):
    destination = tmp_path / "book"

    result = main(
        [
            str(tmp_path / "missing.pdf"),
            "--output",
            str(destination),
            "--language",
            "en",
        ]
    )

    assert result == 1
    assert not destination.exists()
    captured = capsys.readouterr()
    assert "Book reconstruction failed:" in captured.err
    assert "Book reconstruction complete:" not in captured.out


def test_existing_destination_is_preserved(source, tmp_path, capsys):
    destination = tmp_path / "book"
    destination.mkdir()
    marker = destination / "keep.txt"
    marker.write_text("unchanged", encoding="utf-8")

    result = main(
        [
            str(source),
            "--output",
            str(destination),
            "--language",
            "en",
        ]
    )

    assert result == 1
    assert marker.read_text(encoding="utf-8") == "unchanged"
    assert "Book reconstruction failed:" in capsys.readouterr().err


def test_language_argument_is_required(source, tmp_path):
    with pytest.raises(SystemExit) as caught:
        main([str(source), "--output", str(tmp_path / "book")])

    assert caught.value.code == 2


@pytest.mark.parametrize(
    ("arguments", "expected_pages"),
    [
        ([], [1, 2, 3, 4]),
        (["--page-from", "2", "--page-to", "3"], [2, 3]),
        (["--page-from", "4", "--page-to", "4"], [4]),
    ],
)
def test_complete_book_or_inclusive_range(tmp_path, arguments, expected_pages):
    source = tmp_path / "four-pages.pdf"
    with pymupdf.open() as document:
        for number in range(1, 5):
            page = document.new_page()
            page.insert_text((50, 70), f"Unique content on page {number}.")
        document.save(source)

    destination = tmp_path / "book"
    result = main(
        [
            str(source),
            "--output",
            str(destination),
            "--language",
            "en",
            *arguments,
        ]
    )

    assert result == 0
    book = load_book(destination)
    manifest = json.loads((destination / "book.json").read_text(encoding="utf-8"))
    layout = json.loads((destination / "layout.json").read_text(encoding="utf-8"))
    extraction = json.loads(
        (destination / "evidence/extraction/manifest.json").read_text(encoding="utf-8")
    )

    assert manifest["source"]["page_count"] == 4
    assert [page["number"] for page in layout["pages"]] == expected_pages
    assert [page["pdf_page"] for page in extraction["pages"]] == expected_pages

    if arguments:
        assert book.manifest["selected_pages"] == expected_pages
    else:
        assert "selected_pages" not in book.manifest

    report = (destination / "Text-blocks.md").read_text(encoding="utf-8")
    for number in range(1, 5):
        text = f"Unique content on page {number}."
        assert (text in report) == (number in expected_pages)


@pytest.mark.parametrize(
    "arguments",
    [
        ["--page-from", "1"],
        ["--page-to", "2"],
        ["--page-from", "0", "--page-to", "2"],
        ["--page-from", "3", "--page-to", "2"],
    ],
)
def test_rejects_invalid_range_arguments(source, tmp_path, arguments):
    destination = tmp_path / "book"

    with pytest.raises(SystemExit) as caught:
        main(
            [
                str(source),
                "--output",
                str(destination),
                "--language",
                "en",
                *arguments,
            ]
        )

    assert caught.value.code == 2
    assert not destination.exists()


def test_rejects_range_beyond_pdf_without_publishing(source, tmp_path, capsys):
    destination = tmp_path / "book"

    result = main(
        [
            str(source),
            "--output",
            str(destination),
            "--language",
            "en",
            "--page-from",
            "1",
            "--page-to",
            "2",
        ]
    )

    assert result == 1
    assert not destination.exists()
    assert not list(tmp_path.glob(".book-reconstruction-*"))
    assert "Book reconstruction failed:" in capsys.readouterr().err
