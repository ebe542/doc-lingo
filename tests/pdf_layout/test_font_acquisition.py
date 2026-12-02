"""Synthetic procurement tests: no network, installed fonts or native installers."""

import json
import sys
from contextlib import nullcontext
from io import BytesIO
from types import SimpleNamespace

import pymupdf
import pytest

from doc_lingo.pdf_layout import font_acquisition as acquisition
from doc_lingo.pdf_layout import font_install as installation
from doc_lingo.pdf_layout.font_sources import font_source
from scripts import prepare_pdf_fonts
from scripts.import_scribus_layout import _resolve_fonts
from tests.pdf_layout.test_fonts import make_font


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "input.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((20, 30), "Text")
        pdf.save(path)
    return path


@pytest.fixture
def session(tmp_path, monkeypatch, source):
    monkeypatch.setattr(
        acquisition,
        "pdf_requirements",
        lambda *args: [
            {"name": "LibreFranklin-Regular", "pages": [1], "observed": True},
            {"name": "UnknownFont", "pages": [1], "observed": False},
        ],
    )
    font = make_font(tmp_path / "font.ttf", "LibreFranklin-Regular").read_bytes()
    calls = []

    def fetch(url):
        calls.append(url)
        return b"SIL OPEN FONT LICENSE 1.1" if url.endswith("OFL.txt") else font

    monkeypatch.setattr(acquisition, "fetch", fetch)
    root = tmp_path / "session"
    return source, root, calls


def test_pdf_analysis_has_page_evidence_without_assets(source, tmp_path):
    progress = []
    rows = acquisition.pdf_requirements(source, lambda *args: progress.append(args))
    assert len(rows) == 1
    assert rows[0]["name"] == "Helvetica"
    assert rows[0]["pages"] == [1]
    assert rows[0]["observed"] is True
    assert rows[0]["resource_evidence"][0]["name"] == "Helvetica"
    assert progress == [(1, 1)]
    assert list(tmp_path.iterdir()) == [source]


def test_download_resume_and_manual_supply(session, monkeypatch):
    source, root, calls = session
    state = acquisition.prepare_fonts(source, root, directories=[])
    assert [row["status"] for row in state["fonts"]] == ["Ready to install", "Missing"]
    assert len(calls) == 2
    assert len(state["fonts"][0]["install_files"]) == 1
    assert not list(root.rglob(".font-*"))
    assert b"\r\n" not in (root / "Fonts.md").read_bytes()
    assert "No verified acquisition source" in (root / "Fonts.md").read_text(encoding="utf-8")
    monkeypatch.setattr(acquisition, "pdf_requirements", lambda *args: pytest.fail("reanalysis"))
    make_font(root / "fonts/manual.ttf", "UnknownFont")
    state = acquisition.prepare_fonts(source, root, directories=[])
    assert state["fonts"][1]["status"] == "Ready to install"
    assert len(calls) == 2


def test_resume_rejects_different_pdf_and_unsupported_state(session):
    source, root, _ = session
    acquisition.prepare_fonts(source, root, directories=[])
    source.write_bytes(b"different")
    with pytest.raises(ValueError, match="different PDF"):
        acquisition.prepare_fonts(source, root, directories=[])
    path = root / ".internal/font-session.json"
    path.write_text('{"schema_version": 999}', encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported"):
        acquisition.load_session(root)


def test_existing_font_avoids_download_and_installation(session, tmp_path):
    source, root, calls = session
    directory = tmp_path / "installed"
    directory.mkdir()
    make_font(directory / "font.ttf", "LibreFranklin-Regular")
    state = acquisition.prepare_fonts(source, root, directories=[directory])
    assert state["fonts"][0]["status"] == "Found locally"
    assert state["fonts"][0]["install_files"] == []
    assert calls == []


@pytest.mark.parametrize("failure", ["offline", "license", "font", "name"])
def test_download_failure_is_reported_without_partial_font(session, monkeypatch, failure, tmp_path):
    source, root, _ = session
    wrong = make_font(tmp_path / "wrong.ttf", "Wrong-Regular").read_bytes()

    def fetch(url):
        if failure == "offline":
            raise OSError("offline")
        if url.endswith("OFL.txt"):
            return b"html" if failure == "license" else b"SIL OPEN FONT LICENSE"
        return wrong if failure == "name" else b"broken-font"

    monkeypatch.setattr(acquisition, "fetch", fetch)
    state = acquisition.prepare_fonts(source, root, directories=[])
    assert state["fonts"][0]["status"] == "Missing"
    assert state["fonts"][0]["error"]
    assert list((root / "fonts").iterdir()) == []
    assert "Download incomplete" in (root / "Fonts.md").read_text(encoding="utf-8")


def test_changed_cached_download_is_not_installed(session):
    source, root, _ = session
    acquisition.prepare_fonts(source, root, directories=[])
    next((root / "fonts").rglob("font.ttf")).write_bytes(b"tampered")
    with pytest.raises(ValueError, match="changed"):
        acquisition.refresh_fonts(root, directories=[])


def test_alternatives_are_deferred_until_phase_two(session, monkeypatch, tmp_path):
    source, root, calls = session
    monkeypatch.setattr(
        acquisition,
        "pdf_requirements",
        lambda *args: [
            {"name": "FranklinGothic-Book", "pages": [1], "observed": True},
        ],
    )
    acquisition.prepare_fonts(source, root, directories=[])
    assert calls == []
    state = acquisition.refresh_fonts(root, directories=[], alternatives=True)
    assert state["fonts"][0]["status"] == "Alternative available"
    assert state["fonts"][0]["files"][0]["postscript_name"] == "LibreFranklin-Regular"
    installed = tmp_path / "installed"
    installed.mkdir()
    make_font(installed / "original.ttf", "FranklinGothic-Book")
    state = acquisition.refresh_fonts(root, directories=[installed], alternatives=True)
    assert state["fonts"][0]["files"][0]["postscript_name"] == "FranklinGothic-Book"
    assert state["fonts"][0]["install_files"] == []


@pytest.mark.parametrize(
    ("name", "alternative", "expected"),
    [
        ("ABCDEF+LibreFranklin-BoldItalic", False, "LibreFranklin-BoldItalic"),
        ("FranklinGothic-DemiItal", True, "LibreFranklin-SemiBoldItalic"),
        ("NewBaskerville-BoldItalic", True, "LibreBaskerville-BoldItalic"),
        ("NewBaskerville-Roman", False, None),
        ("Wingdings2", True, None),
        ("HumanistMann521-BoldCondensed-Bold", True, None),
        ("LibreFranklin-Condensed", True, None),
        ("UnknownFont", True, None),
    ],
)
def test_sources_do_not_invent_unknown_cuts(name, alternative, expected):
    assert font_source(name, alternative=alternative).get("postscript_name") == expected


def test_fetch_validates_url_redirect_and_size(monkeypatch):
    class Response(BytesIO):
        url: str

    with pytest.raises(ValueError, match="host"):
        acquisition.fetch("http://example.com/font.ttf")
    response = Response(b"font")
    response.url = "https://raw.githubusercontent.com/example/font.ttf"
    monkeypatch.setattr(acquisition, "urlopen", lambda *args, **kwargs: response)
    assert acquisition.fetch(response.url) == b"font"
    response = Response(b"font")
    response.url = "https://example.com/font.ttf"
    with pytest.raises(ValueError, match="redirect"):
        acquisition.fetch("https://raw.githubusercontent.com/example/font.ttf")
    response = Response(b"font")
    response.url = "https://raw.githubusercontent.com/example/font.ttf"
    monkeypatch.setattr(acquisition, "MAX_DOWNLOAD", 2)
    with pytest.raises(ValueError, match="size limit"):
        acquisition.fetch(response.url)


@pytest.mark.parametrize("answer", ["n", "", "yes", "ja", None])
def test_installation_requires_confirmation_and_deduplicates(monkeypatch, answer):
    calls = []
    monkeypatch.setattr(installation, "install_user_font", lambda f: calls.append(f) or f)
    state = {"fonts": [{"install_files": ["a.ttf", "a.ttf"]}]}

    def ask(_):
        if answer is None:
            raise EOFError
        return answer

    installation.offer_installation(state, ask=ask, notify=lambda _: None)
    assert calls == (["a.ttf"] if answer in {"yes", "ja"} else [])
    assert installation.offer_installation({"fonts": []}, ask=ask) == []


def test_installation_failure_keeps_remaining_files(monkeypatch):
    calls = []

    def install(file):
        calls.append(file)
        if file == "a.ttf":
            raise PermissionError("blocked")
        return file

    monkeypatch.setattr(installation, "install_user_font", install)
    results = installation.offer_installation(
        {"fonts": [{"install_files": ["a.ttf", "b.ttf"]}]},
        ask=lambda _: "y",
        notify=lambda _: None,
    )
    assert calls == ["a.ttf", "b.ttf"]
    assert "handled by Windows" in results[0]
    assert results[1] == "Installed: b.ttf"


def test_user_installation_keeps_file_and_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr(installation.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    calls = []
    monkeypatch.setattr(installation, "_register", lambda *args: calls.append(args))
    font = make_font(tmp_path / "font.ttf")
    target = installation.install_user_font(font)
    assert target.read_bytes() == font.read_bytes()
    assert installation.install_user_font(font) == target
    assert len(calls) == 2


def test_failed_registration_removes_only_new_file(tmp_path, monkeypatch):
    monkeypatch.setattr(installation.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))

    def fail(*args):
        raise PermissionError("blocked")

    monkeypatch.setattr(installation, "_register", fail)
    font = make_font(tmp_path / "font.ttf")
    with pytest.raises(PermissionError):
        installation.install_user_font(font)
    assert not list((tmp_path / "local").rglob("*.ttf"))
    monkeypatch.setattr(installation.sys, "platform", "linux")
    with pytest.raises(OSError, match="Windows only"):
        installation.install_user_font(font)


@pytest.mark.parametrize("mode", ["success", "conflict", "rejected", "registry_failure"])
def test_native_registration_records_only_accepted_fonts(tmp_path, monkeypatch, mode):
    calls = []

    def query(*args):
        if mode == "conflict":
            return "different.ttf", 1
        raise FileNotFoundError

    def store(*args):
        calls.append("store")
        if mode == "registry_failure":
            raise PermissionError("registry denied")

    registry = SimpleNamespace(
        HKEY_CURRENT_USER=1,
        REG_SZ=1,
        CreateKey=lambda *args: nullcontext("key"),
        QueryValueEx=query,
        SetValueEx=store,
    )
    native = SimpleNamespace(
        gdi32=SimpleNamespace(
            AddFontResourceExW=lambda *args: calls.append("add") or (mode != "rejected"),
            RemoveFontResourceExW=lambda *args: calls.append("remove"),
        ),
        user32=SimpleNamespace(SendMessageTimeoutW=lambda *args: calls.append("notify")),
    )
    monkeypatch.setitem(sys.modules, "winreg", registry)
    monkeypatch.setattr(installation.ctypes, "windll", native, raising=False)
    if mode == "success":
        installation._register(tmp_path / "font.ttf", "Example")
        assert calls == ["add", "store", "notify"]
    else:
        with pytest.raises(OSError):
            installation._register(tmp_path / "font.ttf", "Example")
        assert (
            calls
            == {
                "conflict": [],
                "rejected": ["add"],
                "registry_failure": ["add", "store", "remove"],
            }[mode]
        )


def test_phase_one_cli_skips_install_and_never_creates_layout(session, monkeypatch, capsys):
    source, root, _ = session
    monkeypatch.setattr("doc_lingo.pdf_layout.fonts.system_font_dirs", lambda: [])
    monkeypatch.setattr(prepare_pdf_fonts, "offer_installation", lambda _: pytest.fail("install"))
    assert prepare_pdf_fonts.main([str(source), "--output", str(root), "--no-install"]) == 0
    assert "Phase 1 finished" in capsys.readouterr().out
    assert not list(root.rglob("*.sla"))
    assert prepare_pdf_fonts.main([str(source), "--output", str(root / "Fonts.md")]) == 1


def test_scribus_checks_current_original_before_catalog_alternative():
    plan = {
        "font_preferences": {"Original": "Alternative"},
        "pages": [
            {
                "pdf_page": 1,
                "texts": [
                    {
                        "id": "block",
                        "runs": [
                            {"start": 0, "pdf_font": "Original", "choice": None},
                        ],
                    }
                ],
            },
        ],
    }
    available = [("New Original", "Family", "Original"), ("Fallback", "Family", "Alternative")]
    api = SimpleNamespace(
        getFontNames=lambda: [row[0] for row in available], getXFontNames=lambda: available
    )
    _, log = _resolve_fonts(api, plan, allow_fallback=True)
    assert log[0]["scribus_name"] == "New Original"
    available.pop(0)
    _, log = _resolve_fonts(api, plan, allow_fallback=True)
    assert log[0]["scribus_name"] == "Fallback"
    assert "procurement catalog" in log[0]["reason"]


def test_phase_two_passes_preferences_to_prepared_book(session, monkeypatch):
    from scripts.prepare_pdf_book import main

    source, root, _ = session
    monkeypatch.setattr(
        acquisition,
        "pdf_requirements",
        lambda *args: [
            {"name": "FranklinGothic-Book", "pages": [1], "observed": True},
        ],
    )
    acquisition.prepare_fonts(source, root, directories=[])
    monkeypatch.setattr(acquisition, "system_font_dirs", lambda: [])
    output = root.parent / "book"
    assert (
        main([str(source), "--output", str(output), "--font-session", str(root), "--no-install"])
        == 0
    )
    plan = json.loads((output / ".internal/book-plan.json").read_text(encoding="utf-8"))
    assert plan["font_preferences"] == {"FranklinGothic-Book": "LibreFranklin-Regular"}
