"""Font-name evidence is explanatory, never an implicit replacement mapping."""

import json
from types import SimpleNamespace

import pytest

from doc_lingo.pdf_layout import font_acquisition as acquisition
from doc_lingo.pdf_layout.font_identity import (
    embedded_names,
    local_candidates,
    next_action,
    page_ranges,
    resource_candidates,
)
from doc_lingo.pdf_layout.fonts import read_faces
from tests.pdf_layout.test_fonts import make_font


@pytest.mark.parametrize(
    ("pages", "expected"),
    [
        ([], ""),
        ([4], "4"),
        ([4, 2, 3, 3, 8, 10, 11], "2–4, 8, 10–11"),
    ],
)
def test_page_ranges(pages, expected):
    assert page_ranges(pages) == expected


def test_prefix_candidates_remain_distinct_and_short_prefixes_are_rejected():
    resources = ["ExampleFamily-BoldItalic", "ExampleFamily-BoldItalicDisplay", "Example"]
    assert resource_candidates("ABCDEF+ExampleFamily-BoldItali", resources) == resources[:2]
    assert resource_candidates("Exam", resources) == []
    assert resource_candidates("Example", resources) == ["Example"]


def test_embedded_metadata_and_unreadable_fonts(tmp_path):
    data = make_font(tmp_path / "font.ttf", "ExampleFamily-BoldItalic", "Bold Italic").read_bytes()
    document = SimpleNamespace(extract_font=lambda _: ("name", "ttf", "Type0", data))
    result = embedded_names(document, 1)
    assert "ExampleFamily-BoldItalic" in result["names"]
    assert "Bold Italic" not in result["names"]
    assert result["style"] == "Bold Italic"
    assert embedded_names(document, 0)["status"] == "Not embedded"
    document.extract_font = lambda _: ("name", "n/a", "Type1", b"")
    assert embedded_names(document, 1)["status"] == "Not embedded"
    document.extract_font = lambda _: ("name", "cff", "Type1", b"not an opentype font")
    assert embedded_names(document, 1)["status"] == "Metadata unavailable"


def test_resource_candidate_has_provenance_without_selecting_font(tmp_path):
    faces = read_faces(make_font(tmp_path / "font.ttf", "ExampleFamily-BoldItalic"))
    row = {
        "name": "ExampleFamily-BoldItali",
        "resource_evidence": [
            {"name": "ExampleFamily-BoldItalic", "page": 2, "metadata": {}},
            {"name": "ExampleFamily-BoldItalic", "page": 3, "metadata": {}},
        ],
    }
    candidates = local_candidates(row, faces)
    assert len(candidates) == 1
    assert candidates[0]["face"] == faces[0]
    assert "PDF resource ExampleFamily-BoldItalic on page 2" in candidates[0]["reasons"]
    assert "files" not in row


def test_related_family_style_difference_is_explicit(tmp_path):
    faces = read_faces(make_font(tmp_path / "font.ttf", "Example-Regular"))
    candidates = local_candidates({"name": "Example-Bold"}, faces)
    assert candidates[0]["reasons"] == ["Related family; style differs"]


@pytest.mark.parametrize("other", ["Courier New", "Courier", "Courier Standard Pro"])
def test_courier_standard_alias_does_not_merge_other_families(other):
    face = {
        "family": other,
        "style": "Regular",
        "postscript_name": None,
        "full_name": None,
        "file": "font.ttf",
        "face_index": 0,
    }
    assert local_candidates({"name": "CourierStd"}, [face]) == []


def test_family_alias_does_not_change_exact_identity():
    from doc_lingo.pdf_layout.fonts import _same_name

    face = {
        "family": "Courier Standard",
        "style": "Bold",
        "postscript_name": "CourierStandard-Bold",
        "full_name": "Courier Standard Bold",
        "file": "font.ttf",
        "face_index": 0,
    }
    assert not _same_name("CourierStd-Bold", face)
    candidates = local_candidates({"name": "CourierStd-Bold"}, [face])
    assert len(candidates) == 1
    assert candidates[0]["reasons"] == ["Family and style names correspond"]


def test_report_separates_found_candidates_and_missing(tmp_path):
    face = read_faces(make_font(tmp_path / "font.ttf", "ExampleFamily-BoldItalic"))[0]
    rows = [
        {
            "name": "Found",
            "pages": [1, 2, 3],
            "observed": True,
            "status": "Found locally",
            "files": [face],
        },
        {
            "name": "Shortened",
            "pages": [2, 3],
            "observed": True,
            "status": "Possible local match",
            "identity_candidates": [
                {
                    "face": face,
                    "reasons": [
                        "PDF resource ExampleFamily-BoldItalic on page 2",
                        "PDF resource ExampleFamily-BoldItalic on page 3",
                    ],
                }
            ],
        },
        {"name": "Unknown", "pages": [8], "observed": False, "status": "Missing"},
    ]
    acquisition.write_report(tmp_path, {"source_name": "example.pdf", "fonts": rows})
    text = (tmp_path / "Fonts.md").read_text(encoding="utf-8")
    found_section = text.split("## Found\n", 1)[1].split("## Shortened", 1)[0]
    assert "obtain manually" not in found_section
    assert "No acquisition needed" in found_section
    assert "PDF pages 2–3" in text
    assert "Candidate only; not automatically selected" in text
    assert "Check whether this resource is used" in text
    assert "Found locally: 1" in text
    assert b"\r\n" not in (tmp_path / "Fonts.md").read_bytes()


def test_legacy_session_reanalysis_reuses_downloads_and_requires_matching_pdf(
    tmp_path, monkeypatch
):
    source = tmp_path / "source.pdf"
    source.write_bytes(b"source fingerprint")
    root = tmp_path / "session"
    (root / ".internal").mkdir(parents=True)
    (root / "fonts").mkdir()
    font = make_font(root / "fonts/local.ttf", "ExampleFamily-BoldItalic")
    checkpoint = root / ".internal/font-session.json"
    checkpoint.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "kind": "pdf_font_session",
                "source_name": source.name,
                "source_sha256": acquisition._sha256_file(source),
                "fonts": [],
            }
        ),
        encoding="utf-8",
    )
    calls = []

    def analyze(*args):
        calls.append("analyzed")
        return [
            {
                "name": "ExampleFamily-BoldItali",
                "pages": [1],
                "observed": True,
                "resource_evidence": [{"name": "ExampleFamily-BoldItalic", "page": 1}],
            }
        ]

    monkeypatch.setattr(acquisition, "pdf_requirements", analyze)
    monkeypatch.setattr(acquisition, "fetch", lambda _: pytest.fail("download"))
    state = acquisition.prepare_fonts(source, root, directories=[])
    assert state["fonts"][0]["status"] == "Possible local match"
    assert state["fonts"][0]["files"] == []
    assert state["fonts"][0]["install_files"] == []
    assert font.exists()
    acquisition.prepare_fonts(source, root, directories=[])
    assert calls == ["analyzed"]


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        ({"error": "offline"}, "Inspect download failure"),
        ({"status": "Ready to install"}, "Confirm installation"),
        ({"status": "Alternative available"}, "Review replacement"),
        (
            {"observed": True, "source": {"acquisition_url": "https://example.com"}},
            "Decide whether",
        ),
        ({"observed": True}, "Acquisition source still unknown"),
    ],
)
def test_actions(row, expected):
    assert next_action(row).startswith(expected)
