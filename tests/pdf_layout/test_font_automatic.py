"""Automatic provisional choices without interactive selection or real fonts."""

import hashlib
import json
from types import SimpleNamespace

import pymupdf
import pytest

from doc_lingo.pdf_layout.font_automatic import automatic_fonts
from scripts.import_scribus_layout import _resolve_fonts


def candidate(name, style, reason="Related family; style differs", digest="hash"):
    return {
        "face": {
            "postscript_name": name,
            "family": "Example",
            "style": style,
            "sha256": digest,
            "face_index": 0,
            "variable": False,
            "missing_probe_characters": "",
        },
        "reasons": [reason],
    }


def test_prefers_same_style_and_keeps_different_styles_as_provisional():
    row = {
        "name": "Example-Italic",
        "identity_candidates": [
            candidate("ExampleRegular", "Regular"),
            candidate("ExampleItalic", "Italic", "Family and style names correspond"),
        ],
    }
    options = automatic_fonts({"fonts": [row]})[row["name"]]
    assert [c["postscript_name"] for c in options] == ["ExampleItalic", "ExampleRegular"]
    assert not options[0]["tied"]
    row["identity_candidates"] = [
        candidate("Regular", "Regular"),
        candidate("BoldIt", "Bold Italic"),
    ]
    assert automatic_fonts({"fonts": [row]})[row["name"]][0]["postscript_name"] == "BoldIt"


def test_ties_are_deterministic_and_reported_without_collapsing_different_files():
    row = {
        "name": "Example",
        "identity_candidates": [
            candidate("B", "Regular", digest="b"),
            candidate("A", "Regular", digest="a"),
            candidate("A", "Regular", digest="a"),
        ],
    }
    first = automatic_fonts({"fonts": [row]})
    row["identity_candidates"].reverse()
    assert automatic_fonts({"fonts": [row]}) == first
    assert len(first["Example"]) == 2
    assert all(c["tied"] for c in first["Example"])


def test_resource_evidence_precedes_catalog_and_catalog_precedes_wrong_style():
    row = {
        "name": "Example-Italic",
        "source": {"kind": "replacement"},
        "files": [candidate("Catalog", "Italic")["face"]],
        "identity_candidates": [
            candidate("LocalRegular", "Regular"),
            candidate("Resource", "Italic", "PDF resource Example-Italic on page 1"),
        ],
    }
    assert [c["postscript_name"] for c in automatic_fonts({"fonts": [row]})[row["name"]]] == [
        "Resource",
        "Catalog",
        "LocalRegular",
    ]
    row["status"] = "Found locally"
    assert automatic_fonts({"fonts": [row]}) == {}


def test_unusable_candidates_are_omitted():
    unnamed = candidate(None, "Regular")
    variable = candidate("Variable", "Regular")
    variable["face"]["variable"] = True
    assert (
        automatic_fonts(
            {"fonts": [{"name": "Example", "identity_candidates": [unnamed, variable]}]}
        )
        == {}
    )


def test_declared_family_conflict_is_penalized_before_deterministic_tie_break():
    correct = candidate("Example-Regular", "Regular", "Family and style names correspond", "z")
    conflict = candidate("Example-Regular", "Regular", "Family and style names correspond", "a")
    conflict["face"]["family"] = "Different Family"
    options = automatic_fonts(
        {"fonts": [{"name": "Example-Roman", "identity_candidates": [conflict, correct]}]}
    )
    assert [c["sha256"] for c in options["Example-Roman"]] == ["z", "a"]
    assert not options["Example-Roman"][0]["tied"]
    assert "declared family differs" in options["Example-Roman"][1]["reason"]


@pytest.mark.parametrize(
    "names,expected",
    [
        (["ABCDEF+Example-Regular", "GHIJKL+Example-Regular"], "Example Regular"),
        (["Example-Regular", "Example-Bold"], "Noto Sans Regular"),
    ],
)
def test_duplicate_resource_names_use_available_font_without_claiming_resource_identity(
    names, expected
):
    api = SimpleNamespace(
        getFontNames=lambda: ["Example Regular", "Noto Sans Regular"],
        getXFontNames=lambda: [("Example Regular", "Example", "Example-Regular")],
    )
    plan = {
        "pages": [
            {
                "pdf_page": 1,
                "texts": [
                    {
                        "id": "block",
                        "runs": [
                            {
                                "start": 0,
                                "choice": None,
                                "pdf_font": "Example-Regular",
                                "source_font_uncertainty": {
                                    "fragment": "fragment-1",
                                    "candidates": names,
                                },
                            }
                        ],
                    }
                ],
            }
        ]
    }
    _, log = _resolve_fonts(api, plan, allow_fallback=True)
    assert log[0]["scribus_name"] == expected
    assert "source_font_uncertainty" in log[0]
    if expected == "Example Regular":
        assert "resource identity remains uncertain" in log[0]["reason"]


def test_import_uses_available_proposals_but_prefers_original(tmp_path):
    path = tmp_path / "font.ttf"
    path.write_bytes(b"font evidence")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    proposals = automatic_fonts(
        {
            "fonts": [
                {
                    "name": "Example",
                    "identity_candidates": [
                        candidate("A-Missing", "Regular", digest="missing"),
                        candidate("B-Available", "Regular", digest=digest),
                    ],
                }
            ]
        }
    )
    rows = [("Available", "Example", "B-Available", 0, 0, str(path))]
    api = SimpleNamespace(getFontNames=lambda: [r[0] for r in rows], getXFontNames=lambda: rows)
    plan = {
        "automatic_fonts": proposals,
        "pages": [
            {
                "pdf_page": 1,
                "texts": [
                    {"id": "block", "runs": [{"start": 0, "pdf_font": "Example", "choice": None}]}
                ],
            }
        ],
    }
    _, log = _resolve_fonts(api, plan, allow_fallback=True)
    assert log[0]["scribus_name"] == "Available"
    assert "equally ranked" in log[0]["reason"]
    assert "preferred candidates unavailable" in log[0]["reason"]
    assert "text widths not measured" in log[0]["reason"]
    rows.append(("Original", "Example", "Example", 0, 0, str(path)))
    _, log = _resolve_fonts(api, plan, allow_fallback=True)
    assert log[0]["kind"] == "original"
    rows.pop()
    path.write_bytes(b"changed")
    _, log = _resolve_fonts(api, plan, allow_fallback=True)
    assert "proposed candidates unavailable" in log[0]["reason"]
    path.unlink()
    _, log = _resolve_fonts(api, plan, allow_fallback=True)
    assert "general fallback" in log[0]["reason"]


def test_phase_two_needs_no_manual_choices(tmp_path, monkeypatch):
    from doc_lingo.pdf_layout import font_acquisition
    from doc_lingo.pdf_layout.book import _sha256_file
    from scripts.prepare_pdf_book import main

    source = tmp_path / "input.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((20, 30), "Text")
        pdf.save(source)
    session = tmp_path / "fonts"
    (session / ".internal").mkdir(parents=True)
    state = {
        "schema_version": 1,
        "kind": "pdf_font_session",
        "source_sha256": _sha256_file(source),
        "fonts": [
            {"name": "Example", "identity_candidates": [candidate("ExampleRegular", "Regular")]}
        ],
    }
    (session / ".internal/font-session.json").write_text(json.dumps(state), encoding="utf-8")
    monkeypatch.setattr(font_acquisition, "refresh_fonts", lambda *args, **kwargs: state)
    output = tmp_path / "book"
    assert (
        main([str(source), "--output", str(output), "--font-session", str(session), "--no-install"])
        == 0
    )
    plan = json.loads((output / ".internal/book-plan.json").read_text(encoding="utf-8"))
    assert plan["font_selections"] == {}
    assert plan["automatic_fonts"]["Example"][0]["postscript_name"] == "ExampleRegular"
