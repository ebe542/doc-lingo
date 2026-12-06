"""Load and validate a reconstructed book without modifying its files."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Any, NotRequired, TypedDict, cast

from doc_lingo.book.validation import validate_book, validate_manifest


class BookLoadError(ValueError):
    """A book file cannot be located, read, or decoded."""


@dataclass
class BookData:
    """Validated JSON documents; subsequent edits require revalidation."""

    manifest: dict[str, object]
    content: dict[str, object]
    fonts: dict[str, object]
    layout: dict[str, object]


class _EvidenceReference(TypedDict):
    file: str
    sha256: str


class _ManifestFiles(TypedDict):
    files: dict[str, str]
    evidence: NotRequired[dict[str, _EvidenceReference]]


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}

    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value

    return result


def _reject_constant(value: str) -> object:
    raise ValueError(f"non-standard JSON constant {value!r}")


def _read_json(path: Path, *, expected_sha256: str | None = None) -> object:
    document, _ = _read_json_document(path, expected_sha256=expected_sha256)
    return document


def _read_json_document(path: Path, *, expected_sha256: str | None = None) -> tuple[object, str]:
    try:
        data = path.read_bytes()
    except OSError as error:
        raise BookLoadError(f"Cannot read {path}: {error.strerror}") from error

    actual_sha256 = hashlib.sha256(data).hexdigest()

    if expected_sha256 is not None and actual_sha256 != expected_sha256:
        raise BookLoadError(
            f"Checksum mismatch for {path}: expected {expected_sha256}, found {actual_sha256}"
        )

    try:
        text = data.decode("utf-8")
    except UnicodeError as error:
        raise BookLoadError(f"Cannot read {path}: invalid UTF-8") from error

    try:
        document = json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
        return document, actual_sha256
    except json.JSONDecodeError as error:
        raise BookLoadError(
            f"Invalid JSON in {path} at line {error.lineno}, column {error.colno}: {error.msg}"
        ) from error
    except ValueError as error:
        raise BookLoadError(f"Invalid JSON in {path}: {error}") from error


def _resolve(path: Path) -> Path:
    try:
        return path.resolve()
    except (OSError, RuntimeError) as error:
        raise BookLoadError(f"Cannot resolve {path}: {error}") from error


def _book_path(root: Path, reference: str) -> Path:
    windows_path = PureWindowsPath(reference)

    if (
        not reference
        or "\\" in reference
        or ":" in reference
        or "\x00" in reference
        or windows_path.drive
        or windows_path.root
        or Path(reference).is_absolute()
        or ".." in reference.split("/")
    ):
        raise BookLoadError(
            f"Invalid book file reference {reference!r}: "
            "expected a relative path using '/' without '..'"
        )

    path = _resolve(root / reference)
    if not path.is_relative_to(root):
        raise BookLoadError(
            f"Invalid book file reference {reference!r}: resolved path leaves the book directory"
        )

    return path


def _evidence_document(value: object, path: Path) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise BookLoadError(f"Invalid evidence in {path}: expected an object")

    version = value.get("schema_version")
    if type(version) is not int or version != 1:
        raise BookLoadError(f"Invalid evidence in {path}: expected schema_version 1")

    return value


def _evidence_pages(document: dict[str, Any], path: Path, page_count: int) -> dict[int, str]:
    entries = document.get("pages")
    if not isinstance(entries, list) or not entries:
        raise BookLoadError(f"Invalid evidence in {path}: expected a non-empty pages array")

    references: dict[int, str] = {}

    for index, entry in enumerate(entries):
        location = f"{path}, pages[{index}]"
        if not isinstance(entry, dict):
            raise BookLoadError(f"Invalid evidence at {location}: expected an object")

        number = entry.get("pdf_page")
        if type(number) is not int or not 1 <= number <= page_count:
            raise BookLoadError(
                f"Invalid evidence at {location}: pdf_page must be between 1 and {page_count}"
            )

        if number in references:
            raise BookLoadError(f"Invalid evidence at {location}: duplicate PDF page {number}")

        filename = entry.get("file")
        if not isinstance(filename, str) or not filename.strip():
            raise BookLoadError(f"Invalid evidence at {location}: expected a page file reference")

        references[number] = filename

    return references


def _evidence_page(value: object, path: Path, number: int) -> dict[str, Any]:
    page = _evidence_document(value, path)

    actual_number = page.get("pdf_page")
    if type(actual_number) is not int or actual_number != number:
        raise BookLoadError(
            f"Invalid evidence in {path}: expected PDF page {number}, found {actual_number!r}"
        )

    identifier = page.get("id")
    if not isinstance(identifier, str) or not identifier.strip():
        raise BookLoadError(f"Invalid evidence in {path}: expected a page ID")

    return page


def _check_evidence(root: Path, manifest: dict[str, Any]) -> None:
    references = manifest.get("evidence")
    if references is None:
        return

    # Check every declared manifest's bytes before interpreting its contents.
    documents: dict[str, dict[str, Any]] = {}
    paths: dict[str, Path] = {}
    hashes: dict[str, str] = {}

    for name, reference in references.items():
        path = _book_path(root, reference["file"])
        value, digest = _read_json_document(path, expected_sha256=reference["sha256"])
        documents[name] = _evidence_document(value, path)
        paths[name] = path
        hashes[name] = digest

    extraction = documents["extraction"]
    extraction_path = paths["extraction"]
    source = extraction.get("source")

    if not isinstance(source, dict):
        raise BookLoadError(f"Invalid evidence in {extraction_path}: expected source information")

    expected_source = manifest["source"]
    if source.get("sha256") != expected_source["sha256"]:
        raise BookLoadError(f"Source PDF hash mismatch in {extraction_path}")

    page_count = source.get("page_count")
    if type(page_count) is not int or page_count != expected_source["page_count"]:
        raise BookLoadError(f"Source page count mismatch in {extraction_path}")

    extraction_refs = _evidence_pages(extraction, extraction_path, page_count)
    selected = manifest.get("selected_pages")
    if selected is not None and set(extraction_refs) != set(selected):
        raise BookLoadError(f"Selected page set mismatch in {extraction_path}")
    extracted_pages: dict[int, tuple[str, str]] = {}
    page_ids: set[str] = set()

    for number, filename in extraction_refs.items():
        path = _book_path(extraction_path.parent, filename)
        value, digest = _read_json_document(path)
        page = _evidence_page(value, path, number)

        if page["id"] in page_ids:
            raise BookLoadError(f"Invalid evidence in {path}: duplicate page ID {page['id']!r}")

        page_ids.add(page["id"])
        extracted_pages[number] = (page["id"], digest)

    grouping = documents.get("grouping")
    if grouping is None:
        return

    grouping_path = paths["grouping"]
    if grouping.get("extraction_sha256") != hashes["extraction"]:
        raise BookLoadError(f"Extraction manifest hash mismatch in {grouping_path}")

    grouping_refs = _evidence_pages(grouping, grouping_path, page_count)
    if set(grouping_refs) != set(extraction_refs):
        raise BookLoadError(
            f"Page set mismatch in {grouping_path}: grouping must cover exactly the extracted pages"
        )

    for number, filename in grouping_refs.items():
        path = _book_path(grouping_path.parent, filename)
        value = _read_json(path)
        page = _evidence_page(value, path, number)
        expected_id, expected_hash = extracted_pages[number]

        if page["id"] != expected_id:
            raise BookLoadError(f"Extraction page ID mismatch in {path}")

        if page.get("page_sha256") != expected_hash:
            raise BookLoadError(f"Extraction page checksum mismatch in {path}")


def load_book(directory: Path) -> BookData:
    """Load book documents and check their declared extraction evidence.

    Checks manifest hashes, source identity claims, page references and
    grouping links to the extracted page bytes. Does not verify the original
    PDF, image assets, or the semantic correctness of reconstructed content.
    No files are created or changed.
    """
    root = _resolve(directory)

    manifest = _read_json(_book_path(root, "book.json"))
    validate_manifest(manifest)
    checked_manifest = cast(_ManifestFiles, manifest)
    references = checked_manifest["files"]

    paths = {name: _book_path(root, references[name]) for name in ("content", "fonts", "layout")}

    content = _read_json(paths["content"])
    fonts = _read_json(paths["fonts"])
    layout = _read_json(paths["layout"])

    validate_book(manifest, content, fonts, layout)

    _check_evidence(root, cast(dict[str, Any], manifest))

    return BookData(
        manifest=cast(dict[str, object], manifest),
        content=cast(dict[str, object], content),
        fonts=cast(dict[str, object], fonts),
        layout=cast(dict[str, object], layout),
    )
