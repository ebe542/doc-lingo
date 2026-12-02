"""Full-book preparation and page-level fallback without installed Scribus/fonts."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pymupdf
import pytest

from doc_lingo.pdf_layout.book import _fenced, _raw_blocks, _reason, _sha256_file, prepare_book
from scripts.import_pdf_book import import_book
from scripts.prepare_pdf_book import main


@pytest.fixture
def book(tmp_path):
    source = tmp_path / "source.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=180, height=200)
        page.insert_text((20, 30), "Original text", fontsize=10)
        page = pdf.new_page(width=180, height=200)
        page.insert_text((20, 30), "Diagram caption", fontsize=10)
        page.draw_rect((20, 50, 60, 80), color=(1, 0, 0))
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 4, 2), False)
        pix.clear_with(100)
        page.insert_image((70, 50, 110, 70), stream=pix.tobytes("png"))
        page = pdf.new_page(width=220, height=180)
        page.insert_text((20, 30), "Rotated text", fontsize=10)
        page.set_rotation(90)
        pdf.save(source)
    return source


class Scribus:
    PORTRAIT, LANDSCAPE, UNIT_POINTS, PAGE_1, FLOP_REALGLYPHHEIGHT = 0, 1, 0, 0, 0

    def __init__(self, *, fonts=True, overflow=False, text_failure=False):
        self.fonts, self.overflow, self.text_failure = fonts, overflow, text_failure
        self.page = 0
        self.items = {}
        self.calls = []
        self.paragraph_styles = []

    def createParagraphStyle(self, **kwargs):
        self.paragraph_styles.append(kwargs)

    def getFontNames(self):
        return ["Helvetica Regular"] if self.fonts else ["Noto Sans Regular"]

    def getXFontNames(self):
        return [("Helvetica Regular", "Helvetica", "Helvetica", 0, 0, "unused.ttf")]

    def newDocument(self, *args):
        self.calls.append(("newDocument", args))
        return True

    def gotoPage(self, page):
        self.page = page
        self.items[page] = {}

    def getPageItems(self):
        return [(name, kind, 0) for name, kind in self.items[self.page].items()]

    def createText(self, x, y, w, h, name):
        self.items[self.page][name] = "text"
        return name

    def setText(self, text, name):
        if self.text_failure:
            raise RuntimeError("Simulated Scribus text failure after creation")

    def createImage(self, x, y, w, h, name):
        self.items[self.page][name] = "image"
        self.calls.append(("image", (self.page, x, y, w, h)))
        return name

    def deleteObject(self, name):
        del self.items[self.page][name]

    def placeSVG(self, path, x, y):
        self.items[self.page][Path(path).name] = "vector"

    def textOverflows(self, name):
        return self.overflow

    def saveDocAs(self, path):
        Path(path).write_text("Fake SLA; real rendering requires manual review", encoding="utf-8")

    def __getattr__(self, name):
        return lambda *args, **kwargs: self.calls.append((name, args))


def test_preparation_can_reextract_selected_physical_pages(book, tmp_path):
    root = prepare_book(book, tmp_path / "out", page_numbers=[2])
    plan = json.loads((root / ".internal/book-plan.json").read_text(encoding="utf-8"))
    assert [p["pdf_page"] for p in plan["pages"]] == [2]
    evidence = root / ".internal/extraction/pages"
    assert [p.name for p in evidence.iterdir()] == ["page-0002.json"]
    assert (root / "assets/source.pdf").read_bytes() == book.read_bytes()
    for invalid in ([], [0], [4]):
        with pytest.raises(ValueError, match="physical PDF pages"):
            prepare_book(book, tmp_path / "invalid", page_numbers=invalid)
    assert not (tmp_path / "invalid").exists()


def test_complete_book_has_reports_and_internal_evidence(book, tmp_path):
    progress = []
    statuses = []
    result = prepare_book(
        book,
        tmp_path / "out",
        on_progress=lambda n, total: progress.append(n),
        on_status=statuses.append,
    )
    plan = json.loads((result / ".internal/book-plan.json").read_text(encoding="utf-8"))
    assert progress == [1, 2, 3]
    assert statuses[0].startswith("Checksumming asset 1/")
    assert statuses[-2:] == [
        "Writing book plan and reports...",
        "Publishing completed book package...",
    ]
    assert len(plan["pages"]) == 3
    assert plan["pages"][0]["reason"] is None
    assert plan["pages"][1]["reason"] is None
    assert {g["kind"] for g in plan["pages"][1]["graphics"]} == {"image", "vector"}
    assert plan["pages"][2]["reason"]
    assert [(result / page["fallback"]).is_file() for page in plan["pages"]] == [False, False, True]
    assert (result / "assets/source.pdf").read_bytes() == book.read_bytes()
    assert not list(result.glob("*.json"))
    report = (result / "Text-blocks.md").read_text(encoding="utf-8")
    assert "Original text" in report and "Diagram caption" in report and "Rotated text" in report
    assert (result / "Fonts.md").is_file() and (result / "Notes.md").is_file()
    assert not list(tmp_path.glob(".book-export-*"))
    with pytest.raises(FileExistsError):
        prepare_book(book, result)


@pytest.mark.parametrize("mode", ["normal", "missing_font", "overflow", "text_error"])
def test_import_fallback_is_exclusive_and_continues(book, tmp_path, mode, monkeypatch):
    from scripts.render_pdf_book_page import render

    def late(root, page):
        target = root / ".internal" / f"fallback-{page['pdf_page']}.png"
        render(root / "assets/source.pdf", page["pdf_page"], target)
        return target

    monkeypatch.setattr("scripts.import_pdf_book._late_fallback", late)
    root = prepare_book(book, tmp_path / "out")
    scribus = Scribus(
        fonts=mode != "missing_font", overflow=mode == "overflow", text_failure=mode == "text_error"
    )
    result = import_book(scribus, root)
    assert result.name == "Book.sla" and result.is_file()
    for layer in ("Original pages", "Images", "Vectors", "Editable text"):
        assert ("setLayerLocked", (layer, True)) in scribus.calls
    assert set(scribus.items) == {1, 2, 3}
    editable = mode in {"normal", "missing_font", "overflow"}
    assert set(scribus.items[1].values()) == ({"text"} if editable else {"image"})
    assert set(scribus.items[2].values()) == (
        {"image", "vector", "text"} if editable else {"image"}
    )
    if not editable:
        assert len(scribus.items[2]) == 1
    assert list(scribus.items[3].values()) == ["image"]
    assert not list(root.glob("*.json"))
    report = (root / "Notes.md").read_text(encoding="utf-8")
    assert "PDF page 3" in report and "Visual review pending" in report
    assert "additional blank margin" in report
    if mode == "missing_font":
        fonts = (root / "Fonts.md").read_text(encoding="utf-8")
        assert "Helvetica" in fonts and "Noto Sans Regular" in fonts
        assert "automatic_replacement" in fonts and "block" in fonts
        assert "Automatic font replacements: 2" in report
    if mode == "overflow":
        assert "text remains editable" in report
    assert (root / ".internal/book-import.json").is_file()
    with pytest.raises(FileExistsError):
        import_book(scribus, root)


def test_changed_asset_fails_before_document_creation(book, tmp_path):
    root = prepare_book(book, tmp_path / "out")
    (root / "assets/source.pdf").write_bytes(b"damaged")
    scribus = Scribus()
    with pytest.raises(ValueError, match="Changed asset"):
        import_book(scribus, root)
    assert not scribus.calls


def test_streaming_checksum_reads_bounded_chunks(tmp_path, monkeypatch):
    path = tmp_path / "large.bin"
    content = b"sample" * 400000
    path.write_bytes(content)
    original_open = Path.open
    reads = []

    class Reader:
        def __enter__(self):
            self.stream = original_open(path, "rb")
            return self

        def __exit__(self, *args):
            self.stream.close()

        def read(self, size=-1):
            assert 0 < size <= 1024 * 1024
            reads.append(size)
            return self.stream.read(size)

    monkeypatch.setattr(Path, "open", lambda *args, **kwargs: Reader())
    assert _sha256_file(path) == hashlib.sha256(content).hexdigest()
    assert len(reads) >= 3


def test_cancellation_during_checksums_cleans_staging(book, tmp_path):
    def cancel(message):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        prepare_book(book, tmp_path / "out", on_status=cancel)
    assert not (tmp_path / "out").exists()
    assert not list(tmp_path.glob(".book-export-*"))


def test_cli_cancellation_is_readable(book, tmp_path, monkeypatch, capsys):
    import scripts.prepare_pdf_book as cli

    def cancel(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "prepare_book", cancel)
    assert cli.main([str(book), "--output", str(tmp_path / "out")]) == 130
    assert "cancelled" in capsys.readouterr().err


def test_raw_report_does_not_repair_spacing_or_fences():
    page = {
        "objects": [
            {"kind": "text_fragment", "engine_block": 2, "engine_line": 0, "text": "a-"},
            {"kind": "text_fragment", "engine_block": 2, "engine_line": 1, "text": " b"},
            {"kind": "text_fragment", "engine_block": 2, "engine_line": 1, "text": "c"},
        ]
    }
    assert _raw_blocks(page) == [(2, "a-\n bc")]
    assert _fenced("```\ncode").startswith("````text\n```\ncode\n````")


def test_mixed_text_and_list_markers_are_not_blanket_fallbacks():
    pdf = SimpleNamespace(
        first_annot=None, first_widget=None, get_links=lambda: [], get_texttrace=lambda: []
    )
    page = {
        "rotation": 0,
        "paint_log": [{"kind": "fill-text"}],
        "objects": [
            {"id": "bullet", "kind": "text_fragment", "text": "\uf0a1", "source": {}},
            {"id": "text", "kind": "text_fragment", "text": "Mixed text", "source": {}},
        ],
    }
    groups = {
        "lines": [{"horizontal": True, "fragment_ids": ["text", "italic"]}],
        "blocks": [
            {"kind": "list_marker", "fragment_ids": ["bullet"], "bbox": [0, 0, 5, 5]},
            {"kind": "paragraph_candidate", "bbox": [10, 0, 100, 5]},
        ],
    }
    assert _reason(pdf, page, groups, []) is None


def test_unsupported_drawing_keeps_original_page(tmp_path):
    source = tmp_path / "dashed.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=100, height=100)
        page.insert_text((10, 20), "Caption", fontsize=8)
        page.draw_line((10, 40), (80, 40), dashes="[3 2] 0")
        pdf.save(source)
    root = prepare_book(source, tmp_path / "out")
    page = json.loads((root / ".internal/book-plan.json").read_text(encoding="utf-8"))["pages"][0]
    assert page["reason"] and page["texts"] == [] and page["graphics"] == []
    assert (root / page["fallback"]).is_file()


def test_cli_completion(book, tmp_path, capsys):
    args = [str(book), "--output", str(tmp_path / "out")]
    assert main(args) == 0
    assert "Book preparation complete" in capsys.readouterr().out
    assert main(args) == 1
    assert "failed" in capsys.readouterr().err


def test_extraction_failure_preserves_page_and_warns(book, tmp_path, monkeypatch):
    import doc_lingo.pdf_layout.book as module

    def fail(*args):
        raise RuntimeError("unsupported extraction")

    monkeypatch.setattr(module, "_page", fail)
    root = prepare_book(book, tmp_path / "out")
    plan = json.loads((root / ".internal/book-plan.json").read_text(encoding="utf-8"))
    assert len(plan["pages"]) == 3
    assert all(p["reason"] and not p["texts"] for p in plan["pages"])
    assert "No extractable text blocks" in (root / "Text-blocks.md").read_text(encoding="utf-8")


def test_failed_svg_stops_with_readable_diagnostic(book, tmp_path):
    class RejectSVG(Scribus):
        def placeSVG(self, path, x, y):
            pass

    root = prepare_book(book, tmp_path / "out")
    with pytest.raises(RuntimeError, match="SVG import created no objects"):
        import_book(RejectSVG(), root)
    assert not (root / "Book.sla").exists()
    report = (root / "Notes.md").read_text(encoding="utf-8")
    assert "PDF page 2" in report and "page-2-vectors.svg" in report


def test_vectors_are_bundled_in_source_order(tmp_path):
    import xml.etree.ElementTree as ET

    source = tmp_path / "vectors.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=100, height=100)
        page.draw_rect((10, 10, 40, 40), fill=(1, 0, 0))
        page.draw_rect((20, 20, 50, 50), fill=(0, 0, 1))
        pdf.save(source)
    root = prepare_book(source, tmp_path / "out")
    files = list((root / "assets").glob("*.svg"))
    assert len(files) == 1
    paths = ET.parse(files[0]).findall("{http://www.w3.org/2000/svg}path")
    assert [p.get("fill") for p in paths] == ["#ff0000", "#0000ff"]


def test_late_fallback_launches_project_renderer(tmp_path, monkeypatch):
    import scripts.import_pdf_book as module

    calls = []
    monkeypatch.setattr(Path, "is_file", lambda self: True)
    monkeypatch.setattr(module.subprocess, "run", lambda args, **kw: calls.append((args, kw)))
    target = module._late_fallback(tmp_path, {"pdf_page": 7})
    assert target == tmp_path / ".internal/fallback-0007.png"
    assert calls[0][0][-3:] == [str(tmp_path / "assets/source.pdf"), "7", str(target)]
    assert calls[0][1]["check"] is True
    monkeypatch.setattr(Path, "is_file", lambda self: False)
    with pytest.raises(RuntimeError, match=".venv"):
        module._late_fallback(tmp_path, {"pdf_page": 7})


def test_late_renderer_failure_exposes_stderr(tmp_path, monkeypatch):
    import scripts.import_pdf_book as module

    (tmp_path / ".internal").mkdir()
    monkeypatch.setattr(Path, "is_file", lambda self: True)

    def fail(args, **kwargs):
        assert args[1] == "-I"
        raise module.subprocess.CalledProcessError(
            1, args, stderr="Cannot import renderer dependency"
        )

    monkeypatch.setattr(module.subprocess, "run", fail)
    with pytest.raises(RuntimeError, match="Cannot import renderer dependency"):
        module._late_fallback(tmp_path, {"pdf_page": 5})
    assert "Cannot import renderer dependency" in (
        tmp_path / ".internal/render-error-0005.txt"
    ).read_text(encoding="utf-8")
    assert "PDF page 5" in (tmp_path / "Notes.md").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "choice,original,expected,kind",
    [
        (None, "ABCDEF+Helvetica", "Helvetica Regular", "original"),
        (
            {"scribus_name": "Noto Sans Regular", "kind": "replacement", "reason": "Selected"},
            "Helvetica",
            "Noto Sans Regular",
            "replacement",
        ),
        (None, "Missing", "Noto Sans Regular", "automatic_replacement"),
        (
            {"scribus_name": "Unavailable", "kind": "replacement", "reason": "Selected"},
            "Missing",
            "Noto Sans Regular",
            "automatic_replacement",
        ),
        (
            {"scribus_name": "Noto Sans Regular", "kind": "original", "reason": "Selected"},
            "Missing",
            "Noto Sans Regular",
            "automatic_replacement",
        ),
    ],
)
def test_book_font_resolution(choice, original, expected, kind):
    from scripts.import_scribus_layout import _resolve_fonts

    api = Scribus()
    api.getFontNames = lambda: ["Helvetica Regular", "Noto Sans Regular"]
    plan = {
        "pages": [
            {
                "pdf_page": 7,
                "texts": [
                    {
                        "id": "block-2",
                        "runs": [{"choice": choice, "pdf_font": original, "start": 0}],
                    }
                ],
            }
        ]
    }
    resolved, log = _resolve_fonts(api, plan, allow_fallback=True)
    assert resolved == {(7, "block-2", 0): expected}
    assert log[0]["kind"] == kind
    assert log[0]["original"] == original and log[0]["block"] == "block-2"


def test_book_without_any_fonts_stops_before_document_creation(book, tmp_path):
    root = prepare_book(book, tmp_path / "out")
    api = Scribus()
    api.getFontNames = lambda: []
    with pytest.raises(ValueError, match="No usable fonts"):
        import_book(api, root)
    assert not api.calls
    assert not (root / "Book.sla").exists()


@pytest.mark.parametrize("mode", ["automatic", "catalog", "manual"])
def test_full_book_import_preserves_font_decisions(book, tmp_path, mode):
    font_file = tmp_path / "candidate.ttf"
    font_file.write_bytes(b"synthetic font identity for Scribus API fake")
    identity = {
        "postscript_name": "Candidate-Regular",
        "sha256": _sha256_file(font_file),
        "file": str(font_file),
        "face_index": 0,
    }
    options = {}
    if mode == "automatic":
        options["automatic_fonts"] = {
            "Helvetica": [
                {
                    **identity,
                    "reason": "Matching family and style names",
                    "tied": False,
                }
            ]
        }
    elif mode == "catalog":
        options["font_preferences"] = {"Helvetica": "Candidate-Regular"}
    else:
        options["font_selections"] = {"Helvetica": identity}
    root = prepare_book(book, tmp_path / "out", **options)

    class FontAPI(Scribus):
        def getFontNames(self):
            return ["Candidate Regular", "Noto Sans Regular"]

        def getXFontNames(self):
            return [("Candidate Regular", "Candidate", "Candidate-Regular", 0, 0, str(font_file))]

    api = FontAPI()
    import_book(api, root)
    imported = json.loads((root / ".internal/book-import.json").read_text(encoding="utf-8"))
    assert imported["font_choices"]
    assert {row["scribus_name"] for row in imported["font_choices"]} == {"Candidate Regular"}
    assert any(call[0] == "setFont" and call[1][0] == "Candidate Regular" for call in api.calls)
    report = (root / "Fonts.md").read_text(encoding="utf-8")
    assert "Candidate Regular" in report
    assert "Noto Sans Regular" not in report


def test_fallback_font_selection_is_stable():
    from scripts.import_scribus_layout import _fallback_font

    assert _fallback_font({"Z Regular", "A Bold", "B Regular"}) == "B Regular"
    assert _fallback_font({"Z Bold", "A Bold"}) == "A Bold"


def test_trial_can_refresh_automatic_ranking_without_changing_source(book, tmp_path):
    from scripts.prepare_pdf_book_trial import prepare_trial

    root = prepare_book(book, tmp_path / "full")
    before = (root / ".internal/book-plan.json").read_bytes()
    session = tmp_path / "session"
    (session / ".internal").mkdir(parents=True)
    state = {
        "schema_version": 1,
        "kind": "pdf_font_session",
        "source_sha256": _sha256_file(book),
        "fonts": [
            {
                "name": "Example",
                "identity_candidates": [
                    {
                        "face": {
                            "postscript_name": "Example-Regular",
                            "family": "Example",
                            "style": "Regular",
                            "sha256": "font-hash",
                            "face_index": 0,
                        },
                        "reasons": ["Family and style names correspond"],
                    }
                ],
            }
        ],
    }
    path = session / ".internal/font-session.json"
    path.write_text(json.dumps(state), encoding="utf-8")
    trial = prepare_trial(root, tmp_path / "trial", [1], font_session=session)
    plan = json.loads((trial / ".internal/book-plan.json").read_text(encoding="utf-8"))
    assert plan["automatic_fonts"]["Example"][0]["postscript_name"] == "Example-Regular"
    assert (root / ".internal/book-plan.json").read_bytes() == before
    state["source_sha256"] = "wrong"
    path.write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(ValueError, match="different PDF"):
        prepare_trial(root, tmp_path / "rejected", [1], font_session=session)
    assert not (tmp_path / "rejected").exists()


def test_isolated_trial_keeps_physical_page_numbers(book, tmp_path):
    from scripts.prepare_pdf_book_trial import prepare_trial

    source = prepare_book(book, tmp_path / "full")
    before = (source / ".internal/book-plan.json").read_bytes()
    trial = prepare_trial(source, tmp_path / "trial", [2])
    plan = json.loads((trial / ".internal/book-plan.json").read_text(encoding="utf-8"))
    assert [p["pdf_page"] for p in plan["pages"]] == [2]
    assert not (trial / "assets/page-0003.png").exists()
    assert (source / ".internal/book-plan.json").read_bytes() == before
    import_book(Scribus(), trial)
    assert "PDF page 2" in (trial / "Notes.md").read_text(encoding="utf-8")
    timing = (trial / "Import-timings.md").read_text(encoding="utf-8")
    assert "Started: PDF page 2, graphic" in timing
    assert "Completed: PDF page 2, text block" in timing
    assert "Completed: Save SLA" in timing
    with pytest.raises(FileExistsError):
        prepare_trial(source, trial, [2])
    with pytest.raises(ValueError, match="physical PDF pages"):
        prepare_trial(source, tmp_path / "invalid", [99])
    assert not list(tmp_path.glob(".book-trial-*"))


def test_timing_records_failure(tmp_path):
    from scripts.import_pdf_book import _timed

    with pytest.raises(RuntimeError), _timed(tmp_path, "Example graphic"):
        assert "Started: Example graphic" in (tmp_path / "Import-timings.md").read_text()
        raise RuntimeError("failed")
    assert "Failed: Example graphic" in (tmp_path / "Import-timings.md").read_text()


def test_complex_vectors_become_transparent_image_without_text(book, tmp_path, monkeypatch):
    import doc_lingo.pdf_layout.book_graphics as graphics
    from scripts.prepare_pdf_book_trial import prepare_trial

    monkeypatch.setattr(graphics, "MAX_VECTOR_ELEMENTS", 1)
    root = prepare_book(book, tmp_path / "out")
    plan = json.loads((root / ".internal/book-plan.json").read_text(encoding="utf-8"))
    page = plan["pages"][1]
    assert page["reason"] is None and page["texts"]
    raster = next(g for g in page["graphics"] if "rasterization" in g)
    assert raster["kind"] == "image" and raster["rasterization"]["dpi"] == 288
    assert (root / raster["vector_source"]).is_file()
    # The fixture has an unfilled rectangle: its interior must remain transparent,
    # not include the page background, caption or separately extracted photograph.
    pix = pymupdf.Pixmap(str(root / raster["file"]))
    assert pix.alpha
    assert pix.pixel(pix.width // 2, pix.height // 2)[-1] == 0
    assert pix.width < 180 * 4 and pix.height < 200 * 4
    assert not (root / page["fallback"]).exists()
    assert "Complex vector layer rasterized" in (root / "Notes.md").read_text(encoding="utf-8")
    trial = prepare_trial(root, tmp_path / "trial", [2])
    assert (trial / raster["vector_source"]).is_file()
    api = Scribus()
    import_book(api, trial)
    assert "text" in api.items[1].values() and "vector" not in api.items[1].values()
    assert "Complex vector layer rasterized" in (trial / "Notes.md").read_text(encoding="utf-8")


def test_vector_raster_pixel_budget_is_reported(book, tmp_path, monkeypatch):
    import doc_lingo.pdf_layout.book_graphics as graphics

    monkeypatch.setattr(graphics, "MAX_VECTOR_COMMANDS", 0)
    monkeypatch.setattr(graphics, "MAX_RASTER_PIXELS", 1000)
    root = prepare_book(book, tmp_path / "out")
    plan = json.loads((root / ".internal/book-plan.json").read_text(encoding="utf-8"))
    raster = next(g for g in plan["pages"][1]["graphics"] if "rasterization" in g)
    assert 0 < raster["rasterization"]["dpi"] < 288


def test_text_resources_reuse_exact_styles_and_colors():
    from scripts.import_scribus_layout import _draw_frame

    api = Scribus()
    api.gotoPage(1)
    styles = api.paragraph_styles
    resources = {"styles": {}, "colors": set()}
    for index, spacing in enumerate([12.0, 12.0, 12.001]):
        frame = {
            "id": f"block-{index}",
            "bbox": [0, 0, 50, 20],
            "text": "Hello",
            "line_spacing": spacing,
            "first_indent": 0,
            "runs": [{"start": 0, "length": 5, "size": 10, "color": 0}],
        }
        _draw_frame(
            api, {"pdf_page": 1}, frame, {(1, frame["id"], 0): "Helvetica Regular"}, resources
        )
    assert [style["linespacing"] for style in styles] == [12.0, 12.001]
    applied = [args[0] for name, args in api.calls if name == "setParagraphStyle"]
    assert applied == ["dl-block-0", "dl-block-0", "dl-block-2"]
    assert len([name for name, args in api.calls if name == "defineColorRGB"]) == 1


def test_text_timing_preserves_results_and_records_failure(tmp_path):
    from scripts.import_pdf_book import _TextTiming

    def fail():
        raise ValueError("native failure")

    api = _TextTiming(SimpleNamespace(value=4, result=lambda: 9, fail=fail))
    assert api.value == 4 and api.result() == 9
    with pytest.raises(ValueError, match="native failure"):
        api.fail()
    api.record(tmp_path, 7, "block-1")
    report = (tmp_path / "Text-timings.md").read_text(encoding="utf-8")
    assert "PDF page 7, block block-1" in report
    assert "result:" in report and "fail:" in report
    assert not api.durations


def test_base_font_is_not_reapplied_and_mixed_runs_keep_overrides():
    from scripts.import_scribus_layout import _draw_frame

    class TextAPI(Scribus):
        def __init__(self):
            super().__init__()
            self.selection = None
            self.characters = [{"font": None, "size": None} for _ in range(5)]
            self.font_calls = []
            self.size_calls = []

        def selectText(self, start, length, name):
            self.selection = range(start, start + length) if length else None

        def apply(self, key, value):
            indices = self.selection if self.selection is not None else range(5)
            for index in indices:
                self.characters[index][key] = value

        def setFont(self, value, name):
            self.font_calls.append(value)
            self.apply("font", value)

        def setFontSize(self, value, name):
            self.size_calls.append(value)
            self.apply("size", value)

    api = TextAPI()
    api.gotoPage(1)
    frame = {
        "id": "mixed",
        "bbox": [0, 0, 100, 30],
        "text": "abcde",
        "line_spacing": 12,
        "first_indent": 0,
        "runs": [
            dict(start=i, length=1, size=size, color=0)
            for i, size in enumerate([10, 10, 12, 10, 10])
        ],
    }
    fonts = ["Regular", "Bold", "Regular", "Regular", "Regular"]
    resolved = {(1, "mixed", i): font for i, font in enumerate(fonts)}
    _draw_frame(api, {"pdf_page": 1}, frame, resolved)
    assert api.font_calls == ["Regular", "Bold"]
    assert api.size_calls == [10, 12]
    assert [c["font"] for c in api.characters] == fonts
    assert [c["size"] for c in api.characters] == [10, 10, 12, 10, 10]


@pytest.mark.parametrize("candidates", [[], ["candidate"], ["candidate", "other"]])
def test_uncertain_source_font_keeps_book_text(book, tmp_path, monkeypatch, candidates):
    import doc_lingo.pdf_layout.book as module

    original_page = module._page

    def uncertain(*args):
        page = original_page(*args)
        inventory = args[3]
        inventory["candidate"] = {
            "id": "candidate",
            "pdf_name": "ABCDEF+Candidate",
            "base_name": "Candidate",
        }
        inventory["other"] = {"id": "other", "pdf_name": "ABCDEF+Other", "base_name": "Other"}
        for obj in page["objects"]:
            if obj["kind"] == "text_fragment":
                obj["font_id"] = None
                obj["font_candidates"] = candidates
        return page

    monkeypatch.setattr(module, "_page", uncertain)
    root = prepare_book(book, tmp_path / "out")
    plan = json.loads((root / ".internal/book-plan.json").read_text(encoding="utf-8"))
    first = plan["pages"][0]
    assert first["reason"] is None and first["texts"][0]["text"] == "Original text"
    run = first["texts"][0]["runs"][0]
    assert run["font_id"] is None
    assert len(run["source_font_uncertainty"]["candidates"]) == len(candidates)
    assert not (root / first["fallback"]).exists()
    api = Scribus()
    import_book(api, root)
    assert set(api.items[1].values()) == {"text"}
    report = (root / "Fonts.md").read_text(encoding="utf-8")
    assert "PDF source font unresolved" in report and "automatic_replacement" in report


def test_explicit_replacement_for_uncertain_source_remains_reported():
    from scripts.import_scribus_layout import _resolve_fonts

    run = {
        "start": 0,
        "pdf_font": "Short",
        "source_font_uncertainty": {
            "fragment": "fragment-1",
            "source_name": "Short",
            "candidates": [],
        },
        "choice": {
            "kind": "replacement",
            "scribus_name": "Helvetica Regular",
            "reason": "Chosen by user",
        },
    }
    plan = {"pages": [{"pdf_page": 1, "texts": [{"id": "b", "runs": [run]}]}]}
    resolved, log = _resolve_fonts(Scribus(), plan, allow_fallback=True)
    assert resolved[(1, "b", 0)] == "Helvetica Regular"
    assert log[0]["kind"] == "replacement"
    assert "PDF source font unresolved" in log[0]["reason"]


def test_pdf_links_keep_text_and_report_lost_interactivity(tmp_path):
    source = tmp_path / "linked.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=200, height=150)
        page.insert_text((20, 30), "Read the guide")
        page.insert_link(
            {
                "kind": pymupdf.LINK_URI,
                "from": pymupdf.Rect(20, 18, 110, 34),
                "uri": "https://example.org/guide",
            }
        )
        pdf.save(source)
    root = prepare_book(source, tmp_path / "out")
    plan = json.loads((root / ".internal/book-plan.json").read_text(encoding="utf-8"))
    page = plan["pages"][0]
    assert page["reason"] is None and page["texts"][0]["text"] == "Read the guide"
    assert "clickable destinations" in page["warnings"][0]
    api = Scribus()
    import_book(api, root)
    assert set(api.items[1].values()) == {"text"}
    assert "1 PDF link(s)" in (root / "Notes.md").read_text(encoding="utf-8")


def test_overlapping_frames_warn_without_rejecting_or_moving():
    from copy import deepcopy

    from doc_lingo.pdf_layout.book import _layout_warnings

    pdf = SimpleNamespace(
        first_annot=None, first_widget=None, get_links=lambda: [], get_texttrace=lambda: []
    )
    page = {"rotation": 0, "objects": [], "paint_log": []}
    group = {
        "lines": [{"horizontal": True}],
        "blocks": [
            {"id": "a", "kind": "paragraph_candidate", "bbox": [0, 0, 30, 20]},
            {"id": "b", "kind": "paragraph_candidate", "bbox": [20, 10, 50, 30]},
            {"id": "c", "kind": "paragraph_candidate", "bbox": [50, 10, 70, 30]},
        ],
    }
    before = deepcopy(group)
    assert _reason(pdf, page, group, []) is None
    warnings = _layout_warnings(pdf, group)
    assert len(warnings) == 1 and "b overlaps a" in warnings[0]
    assert group == before


def test_visible_annotations_still_preserve_original_page(tmp_path):
    source = tmp_path / "annotation.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=200, height=150)
        page.insert_text((20, 30), "Annotated text")
        page.add_text_annot((100, 50), "Review note")
        pdf.save(source)
    root = prepare_book(source, tmp_path / "out")
    page = json.loads((root / ".internal/book-plan.json").read_text(encoding="utf-8"))["pages"][0]
    assert "Annotations or forms" in page["reason"]
    assert (root / page["fallback"]).exists()


def test_centered_and_left_frames_do_not_share_paragraph_style():
    from scripts.import_scribus_layout import _draw_frame

    api = Scribus()
    api.gotoPage(1)
    styles = api.paragraph_styles
    resources = {"styles": {}, "colors": set()}
    for index, alignment in enumerate(["left", "center", "center"]):
        frame = {
            "id": f"frame-{index}",
            "bbox": [0, 0, 100, 30],
            "text": "Label",
            "line_spacing": 12,
            "first_indent": 0,
            "alignment": alignment,
            "runs": [],
        }
        _draw_frame(api, {"pdf_page": 1}, frame, {}, resources)
    assert [style["alignment"] for style in styles] == [0, 1]


@pytest.mark.parametrize(
    "change", ["none", "front", "transparent", "stroke", "edge", "clipped", "no_trace"]
)
def test_marker_background_requires_opaque_enclosing_shape_behind_text(change):
    from doc_lingo.pdf_layout.book_graphics import _marker_background

    path = {
        "type": "f",
        "fill": [1, 1, 0],
        "fill_opacity": 1,
        "items": [("re", [0, 0, 100, 100], 1)],
        "level": 0,
        "seqno": 1,
    }
    traces = [{"bbox": [20, 20, 25, 30], "seqno": 2}]
    if change == "front":
        path["seqno"] = 3
    elif change == "transparent":
        path["fill_opacity"] = 0.5
    elif change == "stroke":
        path["type"] = "s"
    elif change == "edge":
        path["items"] = [("re", [22, 0, 100, 100], 1)]
    elif change == "clipped":
        path["level"] = 1
    elif change == "no_trace":
        traces = []
    assert _marker_background(path, pymupdf.Rect(20, 20, 25, 30), traces) is (change == "none")


def test_marker_on_background_keeps_separate_asset_and_upper_layer(tmp_path):
    from doc_lingo.pdf_layout.book_graphics import prepare_graphics
    from scripts.import_pdf_book import _import_graphic

    (tmp_path / "assets").mkdir()
    (tmp_path / ".internal").mkdir()
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=100, height=100)
        page.draw_rect((5, 5, 90, 90), color=None, fill=(1, 1, 0))
        page.insert_text((20, 30), "o", fontsize=10)
        text_data = page.get_text("dict")
        assert isinstance(text_data, dict)
        span = text_data["blocks"][0]["lines"][0]["spans"][0]
        box = list(span["bbox"])
        obj = {"id": "symbol", "kind": "text_fragment", "source": {"bbox": box}}
        group = {
            "blocks": [
                {"id": "marker", "kind": "list_marker", "bbox": box, "fragment_ids": ["symbol"]}
            ]
        }
        graphics = prepare_graphics(
            page,
            {"pdf_page": 1, "objects": [obj]},
            group,
            page.get_cdrawings(extended=True),
            tmp_path,
            tmp_path,
        )
    marker = next(g for g in graphics if g.get("role") == "list_marker")
    assert "opaque background" in marker["warning"]
    assert any(g["kind"] == "vector" for g in graphics)
    pixmap = pymupdf.Pixmap(str(tmp_path / marker["file"]))
    assert pixmap.pixel(0, 0)[:3] == (255, 255, 0)
    api = Scribus()
    api.gotoPage(1)
    _import_graphic(api, tmp_path, {"pdf_page": 1}, marker, str(tmp_path / marker["file"]))
    assert ("setActiveLayer", ("List symbols",)) in api.calls


@pytest.mark.parametrize(
    ("flags", "alpha", "expected"),
    [
        (0, 255, None),
        (1, 255, "Raised text requires original page preservation."),
        (0, 128, "Transparent text requires original page preservation."),
        (1, 128, "Raised text requires original page preservation."),
    ],
)
def test_raised_and_transparent_text_have_distinct_reasons(flags, alpha, expected):
    pdf = SimpleNamespace(
        first_annot=None,
        first_widget=None,
        get_links=lambda: [],
        get_texttrace=lambda: [],
    )
    page = {
        "rotation": 0,
        "paint_log": [{"kind": "fill-text"}],
        "objects": [
            {
                "id": "text",
                "kind": "text_fragment",
                "engine_block": 0,
                "text": "Example",
                "source": {
                    "flags": flags,
                    "alpha": alpha,
                    "size": 10.0,
                    "origin": [20.0, 30.0],
                },
            }
        ],
    }
    groups = {
        "lines": [{"horizontal": True}],
        "blocks": [],
    }

    assert _reason(pdf, page, groups, []) == expected


@pytest.mark.parametrize(
    ("peer_size", "peer_y", "peer_block", "peer_flags", "expected"),
    [
        (10.0, 30.0, 0, 0, True),  # gleiche Größe und Grundlinie
        (10.5, 31.0, 0, 0, True),  # innerhalb der Toleranzen
        (14.0, 30.0, 0, 0, False),  # andere Schriftgröße
        (10.0, 34.0, 0, 0, False),  # andere Grundlinie
        (10.0, 30.0, 1, 0, False),  # anderer Extraktionsblock
        (10.0, 30.0, 0, 1, False),  # ebenfalls als hochgestellt markiert
    ],
)
def test_regular_baseline_peer(peer_size, peer_y, peer_block, peer_flags, expected):
    from doc_lingo.pdf_layout.book import _has_regular_baseline_peer

    raised = {
        "id": "raised",
        "kind": "text_fragment",
        "engine_block": 0,
        "text": "Heading",
        "source": {
            "flags": 1,
            "size": 10.0,
            "origin": [20.0, 30.0],
        },
    }
    peer = {
        "id": "peer",
        "kind": "text_fragment",
        "engine_block": peer_block,
        "text": "42",
        "source": {
            "flags": peer_flags,
            "size": peer_size,
            "origin": [120.0, peer_y],
        },
    }

    assert _has_regular_baseline_peer(raised, [raised, peer]) is expected
    assert not _has_regular_baseline_peer(raised, [raised])


@pytest.mark.parametrize(
    ("alpha", "expected"),
    [
        (255, None),
        (128, "Transparent text requires original page preservation."),
    ],
)
def test_baseline_peer_does_not_bypass_transparency(alpha, expected):
    pdf = SimpleNamespace(
        first_annot=None,
        first_widget=None,
        get_links=lambda: [],
        get_texttrace=lambda: [],
    )
    objects = [
        {
            "id": "heading",
            "kind": "text_fragment",
            "engine_block": 0,
            "text": "Heading",
            "source": {
                "flags": 1,
                "alpha": alpha,
                "size": 10.0,
                "origin": [20.0, 30.0],
            },
        },
        {
            "id": "page-number",
            "kind": "text_fragment",
            "engine_block": 0,
            "text": "42",
            "source": {
                "flags": 0,
                "alpha": 255,
                "size": 10.0,
                "origin": [120.0, 30.0],
            },
        },
    ]
    page = {
        "rotation": 0,
        "paint_log": [{"kind": "fill-text"}],
        "objects": objects,
    }
    groups = {"lines": [{"horizontal": True}], "blocks": []}

    assert _reason(pdf, page, groups, []) == expected


@pytest.mark.parametrize("alpha", [255, 128])
def test_inline_raised_fragments_keep_source_geometry_and_transparency_check(alpha):
    from copy import deepcopy

    from doc_lingo.pdf_layout.book import _group_book_page, _layout_warnings
    from doc_lingo.pdf_layout.scribus_plan import _text_frame

    objects = []
    for identifier, text, box, size, baseline, flags in [
        ("left", "Text", [10, 20, 35, 30], 10, 28, 0),
        ("raised", "a", [35, 17, 39, 23], 6, 22, 1),
        ("right", " suffix", [39, 20, 70, 30], 10, 28, 0),
    ]:
        objects.append(
            {
                "id": identifier,
                "kind": "text_fragment",
                "text": text,
                "engine_block": 0,
                "engine_line": 0,
                "direction": [1, 0],
                "writing_mode": 0,
                "font_id": "font",
                "font_candidates": [],
                "source": {
                    "bbox": box,
                    "origin": [box[0], baseline],
                    "size": size,
                    "font": "Example",
                    "flags": flags,
                    "alpha": alpha if flags else 255,
                },
            }
        )
    page = {
        "id": "page-0001",
        "pdf_page": 1,
        "rotation": 0,
        "objects": objects,
        "paint_log": [{"kind": "fill-text"}],
    }
    original = deepcopy(page)
    grouped = _group_book_page(page)
    assert page == original
    assert set(grouped["isolated_fragment_ids"]) == {"left", "raised", "right"}
    assert len(grouped["blocks"]) == 3
    lines = {line["id"]: line for line in grouped["lines"]}
    by_id = {obj["id"]: obj for obj in objects}
    for block in grouped["blocks"]:
        (identifier,) = block["fragment_ids"]
        frame = _text_frame(block, lines, by_id, {"font": {"pdf_name": "Example"}}, {})
        assert frame["text"] == by_id[identifier]["text"]
        assert frame["bbox"] == by_id[identifier]["source"]["bbox"]
        assert frame["runs"][0]["size"] == by_id[identifier]["source"]["size"]
    pdf = SimpleNamespace(
        first_annot=None, first_widget=None, get_links=lambda: [], get_texttrace=lambda: []
    )
    assert _reason(pdf, page, grouped, []) == (
        None if alpha == 255 else "Transparent text requires original page preservation."
    )
    assert "separate editable frames" in _layout_warnings(pdf, grouped)[0]


def test_book_preparation_and_import_keep_inline_raised_text(tmp_path, monkeypatch):
    import doc_lingo.pdf_layout.book as module

    source = tmp_path / "raised.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=200, height=100)
        page.insert_text((20, 40), "Text", fontsize=10)
        page.insert_text((43, 36), "a", fontsize=6)
        page.insert_text((48, 40), "suffix", fontsize=10)
        pdf.save(source)
    original_page = module._page
    extracted_fragments = {}

    def extract(*args):
        page = original_page(*args)
        for obj in page["objects"]:
            if obj["kind"] == "text_fragment":
                obj["engine_block"] = 0
                obj["engine_line"] = 0
                obj["source"]["flags"] = 1 if obj["text"] == "a" else 0
                extracted_fragments[obj["id"]] = obj
        return page

    monkeypatch.setattr(module, "_page", extract)
    root = prepare_book(source, tmp_path / "out")
    plan = json.loads((root / ".internal/book-plan.json").read_text(encoding="utf-8"))
    page = plan["pages"][0]
    assert page["reason"] is None
    assert len(page["texts"]) == len(extracted_fragments)
    frame_ids = [frame["fragment_ids"][0] for frame in page["texts"]]
    assert len(set(frame_ids)) == len(frame_ids)
    assert set(frame_ids) == set(extracted_fragments)
    assert any(obj["text"] == "a" for obj in extracted_fragments.values())
    for frame in page["texts"]:
        assert len(frame["fragment_ids"]) == 1
        original = extracted_fragments[frame["fragment_ids"][0]]
        assert frame["text"] == original["text"]
        assert frame["bbox"] == list(original["source"]["bbox"])
        assert all(run["size"] == original["source"]["size"] for run in frame["runs"])
    assert not (root / page["fallback"]).exists()
    api = Scribus()
    import_book(api, root)
    assert list(api.items[1].values()) == ["text"] * len(extracted_fragments)
    assert "separate editable frames" in (root / "Notes.md").read_text(encoding="utf-8")
