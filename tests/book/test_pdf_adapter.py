"""Synthetic end-to-end tests for provisional PDF book reconstruction."""

import json
from copy import deepcopy

import pymupdf
import pytest

import doc_lingo.book.pdf_adapter as adapter
from doc_lingo.book import BookValidationError, load_book
from doc_lingo.book.validation import validate_fonts


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "source.pdf"

    with pymupdf.open() as document:
        page = document.new_page(width=300, height=400)
        page.insert_text((30, 50), "Introduction", fontsize=18)
        page.insert_text((30, 90), "First example paragraph.", fontsize=11)
        page.draw_rect((20, 120, 100, 160), color=(1, 0, 0))

        pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 2, 2), False)
        pixmap.clear_with(128)
        page.insert_image((30, 180, 60, 210), stream=pixmap.tobytes("png"))

        page = document.new_page(width=300, height=400)
        page.insert_text((30, 50), "Rotated page text.", fontsize=12)
        page.set_rotation(90)

        document.new_page(width=300, height=400)
        document.save(path)

    return path


def test_reconstructs_loadable_package_with_text_and_provenance(source, tmp_path):
    destination = tmp_path / "book"
    manifest_path = adapter.reconstruct_pdf(source, destination, language="en")

    assert manifest_path == destination / "book.json"
    load_book(destination)

    content = read_json(destination / "content.json")
    text = "\n".join(block.get("text", "") for block in content["blocks"])
    assert "Introduction" in text
    assert "First example paragraph." in text
    assert "Rotated page text." in text
    assert all(block["type"] == "unknown" for block in content["blocks"])

    extraction_root = destination / "evidence/extraction"
    extraction = read_json(extraction_root / "manifest.json")
    grouping_root = destination / "evidence/grouping"
    grouping = read_json(grouping_root / "manifest.json")

    source_objects = {}
    for reference in extraction["pages"]:
        page = read_json(extraction_root / reference["file"])
        source_objects.update({item["id"]: item for item in page["objects"]})

    for block in content["blocks"]:
        assert all(identifier in source_objects for identifier in block["source_refs"])

    blocks_by_id = {block["id"]: block for block in content["blocks"]}
    for reference in grouping["pages"]:
        page = read_json(grouping_root / reference["file"])
        for group in page["blocks"]:
            block = blocks_by_id[f"block-{group['id']}"]
            if group["text"].strip():
                assert block["text"] == group["text"]
            assert block["source_refs"] == group["fragment_ids"]

    assert not list(tmp_path.glob(".book-reconstruction-*"))


def test_preserves_images_and_vector_evidence(source, tmp_path):
    destination = tmp_path / "book"
    adapter.reconstruct_pdf(source, destination, language="en")
    evidence = destination / "evidence/extraction"
    page = read_json(evidence / "pages/page-0001.json")

    images = [item for item in page["objects"] if item["kind"] == "image"]
    assert images
    for image in images:
        assert (evidence / image["file"]).is_file()

    graphics = read_json(evidence / page["graphics_file"])
    assert graphics["paths"]

    content = read_json(destination / "content.json")
    source_refs = {identifier for block in content["blocks"] for identifier in block["source_refs"]}
    assert all(image["id"] in source_refs for image in images)


def test_uses_unrotated_dimensions_and_keeps_blank_pages(source, tmp_path):
    destination = tmp_path / "book"
    adapter.reconstruct_pdf(source, destination, language="en")
    layout = read_json(destination / "layout.json")

    assert layout["pages"] == [
        {"number": 1, "width": 300.0, "height": 400.0},
        {"number": 2, "width": 300.0, "height": 400.0},
        {"number": 3, "width": 300.0, "height": 400.0},
    ]


def test_reports_fonts_without_exporting_font_files(source, tmp_path):
    destination = tmp_path / "book"
    adapter.reconstruct_pdf(source, destination, language="en")
    inventory = read_json(destination / "fonts.json")

    assert inventory["fonts"]
    assert all(font["family"] is None for font in inventory["fonts"])
    assert all(font["style"] is None for font in inventory["fonts"])
    assert not list((destination / "evidence/extraction/fonts").iterdir())

    report = (destination / "Fonts.md").read_text(encoding="utf-8")
    for font in inventory["fonts"]:
        assert font["source_name"] in report


def test_accepts_pdf_without_text_or_fonts(tmp_path):
    source = tmp_path / "blank.pdf"
    with pymupdf.open() as document:
        document.new_page()
        document.save(source)

    destination = tmp_path / "book"
    adapter.reconstruct_pdf(source, destination, language="en")

    assert read_json(destination / "content.json")["blocks"] == []
    assert read_json(destination / "fonts.json")["fonts"] == []
    assert "No font resources" in (destination / "Fonts.md").read_text(encoding="utf-8")


def test_does_not_replace_existing_destination(source, tmp_path):
    destination = tmp_path / "book"
    destination.mkdir()
    marker = destination / "keep.txt"
    marker.write_text("unchanged", encoding="utf-8")

    with pytest.raises(FileExistsError):
        adapter.reconstruct_pdf(source, destination, language="en")

    assert marker.read_text(encoding="utf-8") == "unchanged"


def test_rejects_missing_language_before_extraction(source, tmp_path):
    destination = tmp_path / "book"

    with pytest.raises(ValueError, match="source language"):
        adapter.reconstruct_pdf(source, destination, language=" ")

    assert not destination.exists()


def test_failed_validation_does_not_publish_or_leave_temporary_files(source, tmp_path, monkeypatch):
    destination = tmp_path / "book"

    def reject(_root):
        raise BookValidationError("Synthetic validation failure")

    monkeypatch.setattr(adapter, "load_book", reject)

    with pytest.raises(BookValidationError, match="Synthetic"):
        adapter.reconstruct_pdf(source, destination, language="en")

    assert not destination.exists()
    assert not list(tmp_path.glob(".book-reconstruction-*"))


def test_rejects_missing_text_fragment_in_grouping(source, tmp_path):
    extraction_root = tmp_path / "extraction"
    grouping_root = tmp_path / "grouping"
    adapter.extract_layout(source, extraction_root)
    adapter.group_layout(extraction_root, grouping_root)
    page = read_json(extraction_root / "pages/page-0001.json")
    grouped = read_json(grouping_root / "page-0001.json")
    grouped["blocks"] = []

    with pytest.raises(ValueError, match="every text fragment exactly once"):
        adapter._convert_page(page, grouped)


def test_keeps_unknown_object_without_geometry():
    page = {
        "pdf_page": 1,
        "crop_box": [0, 0, 300, 400],
        "objects": [{"id": "object-1", "kind": "unhandled", "source": {}}],
    }

    _, blocks, regions = adapter._convert_page(page, {"blocks": [], "lines": []})

    assert blocks[0]["source_refs"] == ["object-1"]
    assert blocks[0]["layout_refs"] == []
    assert regions == []


def test_unknown_text_appearance_stays_unknown():
    fragment = {
        "id": "fragment-1",
        "font_id": None,
        "source": {
            "bbox": [1, 2, 3, 4],
            "size": 0,
            "color": None,
        },
    }
    original = deepcopy(fragment)

    run = adapter._text_run(fragment)

    assert run["font_id"] is None
    assert run["font_size"] is None
    assert run["color"] is None
    assert fragment == original


def test_rejects_non_object_mapping(tmp_path):
    path = tmp_path / "data.json"
    path.write_text("[]", encoding="utf-8")

    with pytest.raises(ValueError, match="Expected a JSON object"):
        adapter._read_mapping(path)


@pytest.mark.parametrize("source_name", ["", " \t", "Example-Regular"])
def test_font_names_preserve_identity_and_allow_unknown_names(tmp_path, source_name):
    extraction = {
        "fonts": [
            {
                "id": "font-17",
                "pdf_name": source_name,
                "embedded": True,
                "subset_prefix": None,
            }
        ]
    }
    original = deepcopy(extraction)

    inventory = adapter._font_inventory(extraction)
    validate_fonts(inventory)
    adapter._write_font_report(tmp_path, inventory)

    font = inventory["fonts"][0]
    assert font["id"] == "font-17"
    assert font["source_name"] == (source_name if source_name.strip() else None)
    assert extraction == original

    report = (tmp_path / "Fonts.md").read_text(encoding="utf-8")
    expected_name = source_name if source_name.strip() else "Unknown font name"
    assert expected_name in report
    assert "font-17" in report


def test_reconstructs_multiline_text_as_provisional_paragraph(tmp_path):
    source = tmp_path / "paragraph.pdf"
    with pymupdf.open() as document:
        page = document.new_page(width=400, height=400)
        remaining = page.insert_textbox(
            pymupdf.Rect(30, 40, 350, 180),
            "This is the first line of the paragraph.\nThis is the next line of the paragraph.",
            fontsize=11,
        )
        assert remaining >= 0
        document.save(source)

    destination = tmp_path / "book"
    adapter.reconstruct_pdf(source, destination, language="en")

    load_book(destination)
    content = read_json(destination / "content.json")
    paragraphs = [block for block in content["blocks"] if block["type"] == "paragraph"]

    assert len(paragraphs) == 1
    assert "first line" in paragraphs[0]["text"]
    assert "next line" in paragraphs[0]["text"]
    assert "reason" not in paragraphs[0]
    assert paragraphs[0]["source_refs"]
    assert paragraphs[0]["layout_refs"]


@pytest.mark.parametrize(
    ("title", "expected_level"),
    [("2.3 Background", 2), ("Background", None)],
)
def test_reconstructs_heading_followed_by_body(tmp_path, title, expected_level):
    source = tmp_path / "heading.pdf"
    with pymupdf.open() as document:
        page = document.new_page(width=400, height=400)
        page.insert_text((30, 50), title, fontsize=18)
        remaining = page.insert_textbox(
            pymupdf.Rect(30, 80, 350, 180),
            "This is the first line of the paragraph.\nThis is the next line of the paragraph.",
            fontsize=11,
        )
        assert remaining >= 0
        document.save(source)

    destination = tmp_path / "book"
    adapter.reconstruct_pdf(source, destination, language="en")
    load_book(destination)

    content = read_json(destination / "content.json")
    headings = [block for block in content["blocks"] if block["type"] == "heading"]

    assert len(headings) == 1
    assert headings[0]["text"] == title
    assert headings[0]["level"] == expected_level
    assert "reason" not in headings[0]
    assert any(block["type"] == "paragraph" for block in content["blocks"])
