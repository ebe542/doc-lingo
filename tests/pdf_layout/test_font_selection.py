"""Explicit choices survive resume and are checked against actual Scribus files."""

import json
from types import SimpleNamespace

import pytest

from doc_lingo.pdf_layout.font_selection import load_choices, select_fonts, validated_choices
from doc_lingo.pdf_layout.fonts import read_faces
from scripts.import_scribus_layout import _resolve_fonts
from tests.pdf_layout.test_fonts import make_font


@pytest.fixture
def session(tmp_path):
    root = tmp_path / "session"
    (root / ".internal").mkdir(parents=True)
    face = read_faces(make_font(tmp_path / "font.ttf"))[0]
    state = {
        "schema_version": 1,
        "kind": "pdf_font_session",
        "source_sha256": "source",
        "fonts": [
            {
                "name": "Example-Roman",
                "status": "Possible local match",
                "identity_candidates": [{"face": face, "reasons": ["Family matches"]}],
            }
        ],
    }
    (root / ".internal/font-session.json").write_text(json.dumps(state), encoding="utf-8")
    return root, face


def test_explicit_selection_resume_clear_and_validation(session):
    root, face = session
    assert load_choices(root) == {}
    answers = iter(["invalid", "2", "1"])
    choices = select_fonts(root, ask=lambda _: next(answers), notify=lambda _: None)
    assert choices["Example-Roman"]["sha256"] == face["sha256"]
    assert validated_choices(root) == choices
    assert select_fonts(root, ask=lambda _: "", notify=lambda _: None) == choices
    assert select_fonts(root, ask=lambda _: "0", notify=lambda _: None) == {}
    assert "Example-Roman" in (root / "Font-selections.md").read_text(encoding="utf-8")


def test_eof_never_selects(session):
    root, _ = session

    def eof(_):
        raise EOFError

    assert select_fonts(root, ask=eof, notify=lambda _: None) == {}


def test_selection_cli_reports_completion_and_errors(session, monkeypatch, capsys):
    from scripts import select_pdf_fonts

    root, _ = session
    monkeypatch.setattr(select_pdf_fonts, "select_fonts", lambda _: {})
    assert select_pdf_fonts.main([str(root)]) == 0
    assert "0 choices" in capsys.readouterr().out

    def fail(_):
        raise ValueError("changed font")

    monkeypatch.setattr(select_pdf_fonts, "select_fonts", fail)
    assert select_pdf_fonts.main([str(root)]) == 1
    assert "changed font" in capsys.readouterr().err


def test_changed_file_and_different_session_are_rejected(session):
    root, face = session
    select_fonts(root, ask=lambda _: "1", notify=lambda _: None)
    from pathlib import Path

    Path(face["file"]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        validated_choices(root)
    with pytest.raises(ValueError, match="changed"):
        select_fonts(root, ask=lambda _: "1", notify=lambda _: None)
    path = root / ".internal/font-selections.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["source_sha256"] = "other"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="match"):
        load_choices(root)


def test_scribus_requires_selected_file_not_just_name(session):
    root, face = session
    choices = select_fonts(root, ask=lambda _: "1", notify=lambda _: None)
    rows = [("Example Regular", "Example", face["postscript_name"], 0, 0, face["file"])]
    api = SimpleNamespace(getFontNames=lambda: [r[0] for r in rows], getXFontNames=lambda: rows)
    plan = {
        "font_selections": choices,
        "pages": [
            {
                "pdf_page": 1,
                "texts": [
                    {
                        "id": "text",
                        "runs": [{"start": 0, "pdf_font": "Example-Roman", "choice": None}],
                    }
                ],
            }
        ],
    }
    _, log = _resolve_fonts(api, plan, allow_fallback=True)
    assert log[0]["kind"] == "replacement"
    assert "checksum verified" in log[0]["reason"]
    choices["Example-Roman"]["sha256"] = "wrong"
    with pytest.raises(ValueError, match="Selected font"):
        _resolve_fonts(api, plan, allow_fallback=True)
    # Legacy explicit mappings retain precedence over session choices.
    plan["pages"][0]["texts"][0]["runs"][0]["choice"] = {
        "kind": "replacement",
        "scribus_name": "Example Regular",
        "reason": "Explicit map",
    }
    _, log = _resolve_fonts(api, plan, allow_fallback=True)
    assert log[0]["reason"] == "Explicit map"


def test_phase_two_persists_choices_in_plan(session, monkeypatch, tmp_path):
    import pymupdf

    from doc_lingo.pdf_layout import font_acquisition
    from doc_lingo.pdf_layout.book import _sha256_file
    from scripts.prepare_pdf_book import main

    root, _ = session
    source = tmp_path / "source.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((20, 30), "Text")
        pdf.save(source)
    state_path = root / ".internal/font-session.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["source_sha256"] = _sha256_file(source)
    state_path.write_text(json.dumps(state), encoding="utf-8")
    choices = select_fonts(root, ask=lambda _: "1", notify=lambda _: None)

    def refresh(*args, **kwargs):
        assert kwargs["selected_names"] == choices
        return {"fonts": []}

    monkeypatch.setattr(font_acquisition, "refresh_fonts", refresh)
    output = tmp_path / "book"
    assert (
        main([str(source), "--output", str(output), "--font-session", str(root), "--no-install"])
        == 0
    )
    plan = json.loads((output / ".internal/book-plan.json").read_text(encoding="utf-8"))
    assert plan["font_selections"] == choices
