"""Tests for loading book packages without modifying source files."""

import json
from pathlib import Path
from shutil import copytree

import pytest

from doc_lingo.book import BookLoadError, BookValidationError, load_book

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixtures/book/minimal"


@pytest.fixture
def package(tmp_path):
    destination = tmp_path / "book"
    copytree(FIXTURE_DIR, destination)
    return destination


def write_json(path, value):
    path.write_text(
        json.dumps(value, ensure_ascii=False),
        encoding="utf-8",
        newline="\n",
    )


def change_reference(package, name, reference):
    path = package / "book.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["files"][name] = reference
    write_json(path, manifest)


def snapshot(directory):
    return {
        str(path.relative_to(directory)): path.read_bytes()
        for path in directory.rglob("*")
        if path.is_file()
    }


def test_loads_all_documents_without_writing(package):
    original = snapshot(package)

    book = load_book(package)

    for attribute, filename in [
        ("manifest", "book.json"),
        ("content", "content.json"),
        ("fonts", "fonts.json"),
        ("layout", "layout.json"),
    ]:
        expected = json.loads((package / filename).read_text(encoding="utf-8"))
        assert getattr(book, attribute) == expected

    assert snapshot(package) == original


def test_accepts_relative_book_directory(package, monkeypatch):
    monkeypatch.chdir(package.parent)

    book = load_book(Path(package.name))

    assert book.manifest["book_id"] == "book-example"


def test_accepts_nested_document_path(package):
    nested = package / "data"
    nested.mkdir()
    (package / "content.json").rename(nested / "content.json")
    change_reference(package, "content", "data/content.json")

    load_book(package)


def test_does_not_require_original_pdf(package):
    assert not (package / "example.pdf").exists()

    load_book(package)


@pytest.mark.parametrize(
    "filename",
    ["book.json", "content.json", "fonts.json", "layout.json"],
)
def test_reports_missing_file(package, filename):
    (package / filename).unlink()

    with pytest.raises(BookLoadError) as caught:
        load_book(package)

    assert filename in str(caught.value)


def test_reports_missing_book_directory(tmp_path):
    with pytest.raises(BookLoadError, match="book.json"):
        load_book(tmp_path / "missing")


def test_reports_directory_instead_of_document(package):
    (package / "content.json").unlink()
    (package / "content.json").mkdir()

    with pytest.raises(BookLoadError, match="content.json"):
        load_book(package)


def test_reports_invalid_utf8(package):
    (package / "fonts.json").write_bytes(b"\xff")

    with pytest.raises(BookLoadError) as caught:
        load_book(package)

    message = str(caught.value)
    assert "fonts.json" in message
    assert "invalid UTF-8" in message


def test_reports_json_syntax_location(package):
    (package / "content.json").write_text(
        '{\n  "blocks": ]\n}',
        encoding="utf-8",
        newline="\n",
    )

    with pytest.raises(BookLoadError) as caught:
        load_book(package)

    message = str(caught.value)
    assert "content.json" in message
    assert "line 2" in message
    assert "column" in message


@pytest.mark.parametrize(
    "text",
    [
        '{"blocks": [], "blocks": []}',
        '{"nested": {"id": "first", "id": "second"}}',
    ],
)
def test_rejects_duplicate_keys_at_any_depth(package, text):
    (package / "content.json").write_text(text, encoding="utf-8")

    with pytest.raises(BookLoadError) as caught:
        load_book(package)

    assert "content.json" in str(caught.value)
    assert "duplicate JSON key" in str(caught.value)


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_rejects_non_standard_json_constants(package, constant):
    (package / "content.json").write_text(
        f'{{"value": {constant}}}',
        encoding="utf-8",
    )

    with pytest.raises(BookLoadError, match="non-standard JSON constant"):
        load_book(package)


@pytest.mark.parametrize(
    "reference",
    [
        "../outside.json",
        "data/../../outside.json",
        "/outside.json",
        "C:/outside.json",
        "C:outside.json",
        "//server/share/outside.json",
        r"data\content.json",
        "content.json:stream",
        "bad\x00name.json",
    ],
)
def test_rejects_unsupported_document_paths(package, reference):
    change_reference(package, "content", reference)

    with pytest.raises(BookLoadError, match="Invalid book file reference"):
        load_book(package)


@pytest.mark.parametrize("filename", ["book.json", "content.json"])
def test_rejects_symlink_outside_book(package, tmp_path, filename):
    target = tmp_path / filename
    (package / filename).rename(target)

    try:
        (package / filename).symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("Creating symbolic links is unavailable in this environment")

    with pytest.raises(BookLoadError, match="leaves the book directory"):
        load_book(package)


def test_preserves_manifest_validation_errors(package):
    path = package / "book.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["schema_version"] = "2.0"
    write_json(path, manifest)

    with pytest.raises(BookValidationError, match="book manifest"):
        load_book(package)


def test_validates_cross_document_references(package):
    path = package / "content.json"
    content = json.loads(path.read_text(encoding="utf-8"))
    content["blocks"][0]["layout_refs"] = ["missing-region"]
    write_json(path, content)

    with pytest.raises(BookValidationError, match="missing-region"):
        load_book(package)


def test_reports_resolution_failure(package, monkeypatch):
    def fail_resolution(self, *args, **kwargs):
        raise OSError("Resolution unavailable")

    monkeypatch.setattr(Path, "resolve", fail_resolution)

    with pytest.raises(BookLoadError, match="Cannot resolve"):
        load_book(package)
