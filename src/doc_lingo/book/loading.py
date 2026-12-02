"""Load and validate a reconstructed book without modifying its files."""

import json
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import TypedDict, cast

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


class _ManifestFiles(TypedDict):
    files: dict[str, str]


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}

    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value

    return result


def _reject_constant(value: str) -> object:
    raise ValueError(f"non-standard JSON constant {value!r}")


def _read_json(path: Path) -> object:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeError as error:
        raise BookLoadError(f"Cannot read {path}: invalid UTF-8") from error
    except OSError as error:
        raise BookLoadError(f"Cannot read {path}: {error.strerror}") from error

    try:
        return json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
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


def load_book(directory: Path) -> BookData:
    """Load book.json and its three referenced documents.

    Does not open the original PDF, verify its digest, or resolve extraction
    references. No files are created or changed.
    """
    root = _resolve(directory)

    manifest = _read_json(_book_path(root, "book.json"))
    validate_manifest(manifest)
    references = cast(_ManifestFiles, manifest)["files"]

    paths = {name: _book_path(root, references[name]) for name in ("content", "fonts", "layout")}

    content = _read_json(paths["content"])
    fonts = _read_json(paths["fonts"])
    layout = _read_json(paths["layout"])

    validate_book(manifest, content, fonts, layout)

    return BookData(
        manifest=cast(dict[str, object], manifest),
        content=cast(dict[str, object], content),
        fonts=cast(dict[str, object], fonts),
        layout=cast(dict[str, object], layout),
    )
