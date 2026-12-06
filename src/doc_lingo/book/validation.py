"""Validate semantic book data against the versioned contracts."""

import json
from importlib.resources import files
from math import isfinite
from typing import NotRequired, TypedDict, cast

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError


class BookValidationError(ValueError):
    """Book data does not satisfy its data contract."""


class _BlockIdentity(TypedDict):
    id: str
    layout_refs: list[str]


class _ContentIdentities(TypedDict):
    blocks: list[_BlockIdentity]


class _FontIdentity(TypedDict):
    id: str


class _FontIdentities(TypedDict):
    fonts: list[_FontIdentity]


class _LayoutPage(TypedDict):
    number: int
    width: float
    height: float


class _LayoutTextRun(TypedDict):
    source_ref: str
    bbox: list[float]
    font_size: float | None
    font_id: str | None


class _LayoutRegion(TypedDict):
    id: str
    page: int
    bbox: list[float]
    source_refs: list[str]
    text_runs: list[_LayoutTextRun]


class _LayoutData(TypedDict):
    pages: list[_LayoutPage]
    regions: list[_LayoutRegion]


class _BookSource(TypedDict):
    page_count: int


class _BookManifest(TypedDict):
    source: _BookSource
    selected_pages: NotRequired[list[int]]


def _validate_schema(data: object, schema_name: str, label: str) -> None:
    resource = files("doc_lingo.book").joinpath("schemas", schema_name)
    schema = json.loads(resource.read_text(encoding="utf-8"))

    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)

    try:
        validator.validate(data)
    except ValidationError as error:
        raise BookValidationError(
            f"Invalid {label} at {error.json_path}: {error.message}"
        ) from error


def validate_manifest(manifest: object) -> None:
    """Validate manifest structure and optional physical page selection."""
    _validate_schema(manifest, "book.schema.json", "book manifest")
    checked = cast(_BookManifest, manifest)
    page_count = checked["source"]["page_count"]

    for index, number in enumerate(checked.get("selected_pages", [])):
        if number > page_count:
            raise BookValidationError(
                f"Invalid book manifest at $.selected_pages[{index}]: "
                f"page {number} exceeds source page count {page_count}"
            )


def validate_content(content: object) -> None:
    """Validate block structure and unique IDs without resolving references."""
    _validate_schema(content, "content.schema.json", "book content")

    validated = cast(_ContentIdentities, content)
    first_positions: dict[str, int] = {}

    for index, block in enumerate(validated["blocks"]):
        block_id = block["id"]

        if block_id in first_positions:
            first_index = first_positions[block_id]
            raise BookValidationError(
                f"Invalid book content at $.blocks[{index}].id: "
                f"duplicate block ID {block_id!r}; "
                f"first used at $.blocks[{first_index}].id"
            )

        first_positions[block_id] = index


def validate_fonts(fonts: object) -> None:
    """Validate the font inventory without acquiring or resolving fonts."""
    _validate_schema(fonts, "fonts.schema.json", "book fonts")

    validated = cast(_FontIdentities, fonts)
    first_positions: dict[str, int] = {}

    for index, font in enumerate(validated["fonts"]):
        font_id = font["id"]

        if font_id in first_positions:
            first_index = first_positions[font_id]
            raise BookValidationError(
                f"Invalid book fonts at $.fonts[{index}].id: "
                f"duplicate font ID {font_id!r}; "
                f"first used at $.fonts[{first_index}].id"
            )

        first_positions[font_id] = index


def _validate_finite(value: float, path: str) -> None:
    if isinstance(value, float) and not isfinite(value):
        raise BookValidationError(f"Invalid book layout at {path}: expected a finite number")


def _validate_bbox(bbox: list[float], path: str) -> None:
    for index, value in enumerate(bbox):
        _validate_finite(value, f"{path}[{index}]")

    x0, y0, x1, y1 = bbox
    if x0 > x1 or y0 > y1:
        raise BookValidationError(f"Invalid book layout at {path}: expected x0 <= x1 and y0 <= y1")


def validate_layout(layout: object) -> None:
    """Validate source geometry and local references without changing data."""
    _validate_schema(layout, "layout.schema.json", "book layout")
    validated = cast(_LayoutData, layout)

    page_positions: dict[int, int] = {}
    for index, page in enumerate(validated["pages"]):
        path = f"$.pages[{index}]"
        number = page["number"]

        if number in page_positions:
            first_index = page_positions[number]
            raise BookValidationError(
                f"Invalid book layout at {path}.number: "
                f"duplicate page number {number}; "
                f"first used at $.pages[{first_index}].number"
            )

        page_positions[number] = index
        _validate_finite(page["width"], f"{path}.width")
        _validate_finite(page["height"], f"{path}.height")

    region_positions: dict[str, int] = {}
    for index, region in enumerate(validated["regions"]):
        path = f"$.regions[{index}]"
        region_id = region["id"]

        if region_id in region_positions:
            first_index = region_positions[region_id]
            raise BookValidationError(
                f"Invalid book layout at {path}.id: "
                f"duplicate region ID {region_id!r}; "
                f"first used at $.regions[{first_index}].id"
            )

        region_positions[region_id] = index

        if region["page"] not in page_positions:
            raise BookValidationError(
                f"Invalid book layout at {path}.page: unknown page number {region['page']}"
            )

        _validate_bbox(region["bbox"], f"{path}.bbox")
        source_refs = set(region["source_refs"])

        for run_index, run in enumerate(region["text_runs"]):
            run_path = f"{path}.text_runs[{run_index}]"
            _validate_bbox(run["bbox"], f"{run_path}.bbox")

            if run["font_size"] is not None:
                _validate_finite(run["font_size"], f"{run_path}.font_size")

            if run["source_ref"] not in source_refs:
                raise BookValidationError(
                    f"Invalid book layout at {run_path}.source_ref: "
                    "reference is not listed in the region's source_refs"
                )


def validate_book(
    manifest: object,
    content: object,
    fonts: object,
    layout: object,
) -> None:
    """Validate all book contracts and their cross-document references.

    Does not read files, verify the source digest, or resolve extraction
    references. Successful validation does not imply complete reconstruction.
    """
    validate_manifest(manifest)
    validate_content(content)
    validate_fonts(fonts)
    validate_layout(layout)

    checked_manifest = cast(_BookManifest, manifest)
    checked_content = cast(_ContentIdentities, content)
    checked_fonts = cast(_FontIdentities, fonts)
    checked_layout = cast(_LayoutData, layout)

    page_count = checked_manifest["source"]["page_count"]
    pages = checked_layout["pages"]
    selected = checked_manifest.get("selected_pages")
    expected_count = page_count if selected is None else len(selected)

    if len(pages) != expected_count:
        raise BookValidationError(
            "Invalid book layout at $.pages: "
            f"expected {expected_count} pages from manifest, found {len(pages)}"
        )

    for index, page in enumerate(pages):
        if page["number"] > page_count:
            raise BookValidationError(
                f"Invalid book layout at $.pages[{index}].number: "
                f"expected a page number between 1 and {page_count}, "
                f"found {page['number']}"
            )

    if selected is not None:
        actual = {page["number"] for page in pages}
        if actual != set(selected):
            raise BookValidationError(
                "Invalid book layout at $.pages: page numbers do not match selected_pages"
            )

    region_ids = {region["id"] for region in checked_layout["regions"]}
    for block_index, block in enumerate(checked_content["blocks"]):
        for ref_index, region_id in enumerate(block["layout_refs"]):
            if region_id not in region_ids:
                raise BookValidationError(
                    "Invalid book content at "
                    f"$.blocks[{block_index}].layout_refs[{ref_index}]: "
                    f"unknown layout region {region_id!r}"
                )

    font_ids = {font["id"] for font in checked_fonts["fonts"]}
    for region_index, region in enumerate(checked_layout["regions"]):
        for run_index, run in enumerate(region["text_runs"]):
            font_id = run["font_id"]
            if font_id is not None and font_id not in font_ids:
                raise BookValidationError(
                    "Invalid book layout at "
                    f"$.regions[{region_index}].text_runs[{run_index}].font_id: "
                    f"unknown font ID {font_id!r}"
                )
