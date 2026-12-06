"""Tests for source evidence integrity and cross-document consistency."""

import hashlib
import json
from pathlib import Path
from shutil import copytree

import pytest

from doc_lingo.book import BookLoadError, BookValidationError, load_book

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixtures/book/minimal"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def attach_manifest(root, name, document):
    relative = f"evidence/{name}/manifest.json"
    path = root / relative
    write_json(path, document)
    refresh_manifest_hash(root, name)
    return path


def refresh_manifest_hash(root, name):
    relative = f"evidence/{name}/manifest.json"
    manifest = read_json(root / "book.json")
    manifest.setdefault("evidence", {})[name] = {
        "file": relative,
        "sha256": digest(root / relative),
    }
    write_json(root / "book.json", manifest)


def add_evidence(root, *, grouping=True, numbers=(1, 2)):
    source = read_json(root / "book.json")["source"]
    extraction_refs = []
    grouping_refs = []

    for number in numbers:
        identifier = f"page-{number:04d}"
        extraction_file = f"pages/{identifier}.json"
        page_path = root / "evidence/extraction" / extraction_file
        write_json(
            page_path,
            {
                "schema_version": 1,
                "id": identifier,
                "pdf_page": number,
                "objects": [],
            },
        )
        extraction_refs.append({"pdf_page": number, "file": extraction_file})

        if grouping:
            grouping_file = f"{identifier}.json"
            write_json(
                root / "evidence/grouping" / grouping_file,
                {
                    "schema_version": 1,
                    "id": identifier,
                    "pdf_page": number,
                    "page_sha256": digest(page_path),
                    "blocks": [],
                },
            )
            grouping_refs.append({"pdf_page": number, "file": grouping_file})

    extraction_path = attach_manifest(
        root,
        "extraction",
        {
            "schema_version": 1,
            "source": {
                "name": source["filename"],
                "sha256": source["sha256"],
                "page_count": source["page_count"],
            },
            "pages": extraction_refs,
        },
    )

    if grouping:
        attach_manifest(
            root,
            "grouping",
            {
                "schema_version": 1,
                "algorithm": "synthetic-test",
                "extraction_sha256": digest(extraction_path),
                "pages": grouping_refs,
            },
        )


@pytest.fixture
def package(tmp_path):
    root = tmp_path / "book"
    copytree(FIXTURE_DIR, root)
    return root


def test_accepts_book_without_evidence(package):
    load_book(package)


@pytest.mark.parametrize("grouping", [False, True])
def test_accepts_consistent_evidence_without_modifying_files(package, grouping):
    add_evidence(package, grouping=grouping)
    before = {
        str(path.relative_to(package)): path.read_bytes()
        for path in package.rglob("*")
        if path.is_file()
    }

    load_book(package)

    after = {
        str(path.relative_to(package)): path.read_bytes()
        for path in package.rglob("*")
        if path.is_file()
    }
    assert after == before


def test_accepts_explicit_page_subset(package):
    add_evidence(package, numbers=(2,))

    load_book(package)


@pytest.mark.parametrize(
    "evidence",
    [
        {},
        {"grouping": {"file": "groups.json", "sha256": "0" * 64}},
        {"extraction": {}},
        {"extraction": {"file": "manifest.json"}},
        {"extraction": {"sha256": "0" * 64}},
        {"extraction": {"file": "", "sha256": "0" * 64}},
        {"extraction": {"file": "manifest.json", "sha256": "invalid"}},
        {
            "extraction": {
                "file": "manifest.json",
                "sha256": "0" * 64,
                "unexpected": True,
            }
        },
        {
            "extraction": {"file": "manifest.json", "sha256": "0" * 64},
            "unexpected": {},
        },
    ],
)
def test_rejects_invalid_book_evidence_contract(package, evidence):
    manifest = read_json(package / "book.json")
    manifest["evidence"] = evidence
    write_json(package / "book.json", manifest)

    with pytest.raises(BookValidationError):
        load_book(package)


@pytest.mark.parametrize(
    "relative",
    [
        "extraction/manifest.json",
        "grouping/manifest.json",
        "extraction/pages/page-0001.json",
        "grouping/page-0001.json",
    ],
)
def test_reports_missing_evidence_file(package, relative):
    add_evidence(package)
    path = package / "evidence" / relative
    path.unlink()

    with pytest.raises(BookLoadError) as caught:
        load_book(package)

    assert str(path) in str(caught.value)


@pytest.mark.parametrize("name", ["extraction", "grouping"])
def test_rejects_changed_manifest_bytes(package, name):
    add_evidence(package)
    path = package / "evidence" / name / "manifest.json"
    path.write_bytes(path.read_bytes() + b" ")

    with pytest.raises(BookLoadError, match="Checksum mismatch"):
        load_book(package)


def test_checks_original_page_bytes_including_line_endings(package):
    add_evidence(package)
    path = package / "evidence/extraction/pages/page-0001.json"
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))

    with pytest.raises(BookLoadError, match="page checksum mismatch"):
        load_book(package)


@pytest.mark.parametrize(
    ("document", "message"),
    [
        ([], "expected an object"),
        ({"schema_version": True}, "schema_version 1"),
        ({"schema_version": 2}, "schema_version 1"),
        ({"schema_version": 1}, "source information"),
    ],
)
def test_rejects_invalid_extraction_document(package, document, message):
    attach_manifest(package, "extraction", document)

    with pytest.raises(BookLoadError, match=message):
        load_book(package)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("sha256", "f" * 64, "Source PDF hash mismatch"),
        ("page_count", 3, "Source page count mismatch"),
        ("page_count", True, "Source page count mismatch"),
    ],
)
def test_rejects_different_source_identity(package, field, value, message):
    add_evidence(package, grouping=False)
    path = package / "evidence/extraction/manifest.json"
    document = read_json(path)
    document["source"][field] = value
    attach_manifest(package, "extraction", document)

    with pytest.raises(BookLoadError, match=message):
        load_book(package)


@pytest.mark.parametrize(
    ("entries", "message"),
    [
        (None, "pages array"),
        ([], "pages array"),
        ([None], "expected an object"),
        ([{"pdf_page": True, "file": "page.json"}], "pdf_page must"),
        ([{"pdf_page": 3, "file": "page.json"}], "pdf_page must"),
        ([{"pdf_page": 1, "file": ""}], "page file reference"),
        (
            [
                {"pdf_page": 1, "file": "one.json"},
                {"pdf_page": 1, "file": "two.json"},
            ],
            "duplicate PDF page",
        ),
    ],
)
def test_rejects_invalid_page_references(package, entries, message):
    add_evidence(package, grouping=False)
    path = package / "evidence/extraction/manifest.json"
    document = read_json(path)
    document["pages"] = entries
    attach_manifest(package, "extraction", document)

    with pytest.raises(BookLoadError, match=message):
        load_book(package)


@pytest.mark.parametrize("name", ["extraction", "grouping"])
def test_rejects_page_number_mismatch(package, name):
    add_evidence(package)
    relative = (
        "extraction/pages/page-0001.json" if name == "extraction" else "grouping/page-0001.json"
    )
    path = package / "evidence" / relative
    page = read_json(path)
    page["pdf_page"] = 2
    write_json(path, page)

    with pytest.raises(BookLoadError, match="expected PDF page 1"):
        load_book(package)


def test_rejects_missing_page_id(package):
    add_evidence(package, grouping=False)
    path = package / "evidence/extraction/pages/page-0001.json"
    page = read_json(path)
    del page["id"]
    write_json(path, page)

    with pytest.raises(BookLoadError, match="expected a page ID"):
        load_book(package)


def test_rejects_duplicate_extraction_page_ids(package):
    add_evidence(package, grouping=False)
    path = package / "evidence/extraction/pages/page-0002.json"
    page = read_json(path)
    page["id"] = "page-0001"
    write_json(path, page)

    with pytest.raises(BookLoadError, match="duplicate page ID"):
        load_book(package)


def test_rejects_grouping_bound_to_another_extraction(package):
    add_evidence(package)
    path = package / "evidence/grouping/manifest.json"
    document = read_json(path)
    document["extraction_sha256"] = "f" * 64
    attach_manifest(package, "grouping", document)

    with pytest.raises(BookLoadError, match="Extraction manifest hash mismatch"):
        load_book(package)


def test_rejects_grouping_with_different_page_set(package):
    add_evidence(package)
    path = package / "evidence/grouping/manifest.json"
    document = read_json(path)
    document["pages"] = document["pages"][:1]
    attach_manifest(package, "grouping", document)

    with pytest.raises(BookLoadError, match="Page set mismatch"):
        load_book(package)


def test_rejects_grouping_with_different_page_id(package):
    add_evidence(package)
    path = package / "evidence/grouping/page-0001.json"
    page = read_json(path)
    page["id"] = "different-page"
    write_json(path, page)

    with pytest.raises(BookLoadError, match="Extraction page ID mismatch"):
        load_book(package)


@pytest.mark.parametrize(
    "reference",
    ["../outside.json", "/outside.json", "C:/outside.json", r"pages\page.json"],
)
@pytest.mark.parametrize("level", ["manifest", "page"])
def test_rejects_unsupported_evidence_paths(package, reference, level):
    add_evidence(package, grouping=False)

    if level == "manifest":
        manifest = read_json(package / "book.json")
        manifest["evidence"]["extraction"]["file"] = reference
        write_json(package / "book.json", manifest)
    else:
        path = package / "evidence/extraction/manifest.json"
        document = read_json(path)
        document["pages"][0]["file"] = reference
        attach_manifest(package, "extraction", document)

    with pytest.raises(BookLoadError, match="Invalid book file reference"):
        load_book(package)


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"\xff", "invalid UTF-8"),
        (b'{"broken": ]}', "Invalid JSON"),
        (b'{"id": 1, "id": 2}', "duplicate JSON key"),
    ],
)
def test_matching_manifest_hash_does_not_bypass_decoding(package, data, message):
    add_evidence(package, grouping=False)
    path = package / "evidence/extraction/manifest.json"
    path.write_bytes(data)
    refresh_manifest_hash(package, "extraction")

    with pytest.raises(BookLoadError, match=message):
        load_book(package)


def test_rejects_evidence_outside_explicit_selection(package):
    add_evidence(package, grouping=False)

    manifest = read_json(package / "book.json")
    manifest["selected_pages"] = [1]
    write_json(package / "book.json", manifest)

    layout = read_json(package / "layout.json")
    layout["pages"] = layout["pages"][:1]
    write_json(package / "layout.json", layout)

    with pytest.raises(BookLoadError, match="Selected page set mismatch"):
        load_book(package)
