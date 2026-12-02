"""Tests for source layout geometry and local references."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from doc_lingo.book.validation import BookValidationError, validate_layout

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/book/minimal/layout.json"


@pytest.fixture
def layout():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_accepts_layout_without_changing_it(layout):
    original = deepcopy(layout)

    assert validate_layout(layout) is None
    assert layout == original


def test_validation_is_independent_of_working_directory(layout, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    validate_layout(layout)


def test_accepts_empty_layout(layout):
    layout["pages"] = []
    layout["regions"] = []

    validate_layout(layout)


def test_accepts_page_without_regions(layout):
    layout["regions"] = []

    validate_layout(layout)


def test_accepts_region_without_text(layout):
    layout["regions"][0]["text_runs"] = []

    validate_layout(layout)


def test_accepts_overlapping_regions(layout):
    layout["regions"][1]["bbox"] = layout["regions"][0]["bbox"].copy()

    validate_layout(layout)


def test_accepts_geometry_outside_page(layout):
    region = layout["regions"][0]
    region["bbox"] = [-10, -20, 900, 1000]
    region["text_runs"][0]["bbox"] = [-10, -20, 900, 1000]

    validate_layout(layout)


def test_accepts_zero_area_rectangle(layout):
    layout["regions"][0]["bbox"] = [10, 20, 10, 20]

    validate_layout(layout)


@pytest.mark.parametrize("value", [None, [], "layout", 42])
def test_rejects_non_object_root(value):
    with pytest.raises(BookValidationError):
        validate_layout(value)


@pytest.mark.parametrize(
    "field",
    ["schema_version", "coordinate_system", "pages", "regions"],
)
def test_rejects_missing_root_fields(layout, field):
    del layout[field]

    with pytest.raises(BookValidationError):
        validate_layout(layout)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("schema_version",), "2.0"),
        (("coordinate_system", "unit"), "px"),
        (("coordinate_system", "origin"), "bottom-left"),
        (("pages",), {}),
        (("regions",), {}),
        (("pages", 0, "number"), 0),
        (("pages", 0, "number"), True),
        (("pages", 0, "width"), 0),
        (("pages", 0, "height"), -1),
        (("regions", 0, "id"), " "),
        (("regions", 0, "page"), 1.5),
        (("regions", 0, "bbox"), [0, 0, 1]),
        (("regions", 0, "bbox"), [0, 0, 1, 1, 2]),
        (("regions", 0, "bbox"), [0, 0, "1", 1]),
        (("regions", 0, "source_refs"), []),
        (("regions", 0, "source_refs"), ["same", "same"]),
        (("regions", 0, "text_runs", 0, "font_id"), ""),
        (("regions", 0, "text_runs", 0, "font_size"), 0),
        (("regions", 0, "text_runs", 0, "font_size"), True),
        (("regions", 0, "text_runs", 0, "color"), "black"),
        (("regions", 0, "text_runs", 0, "color"), "#GG0000"),
        (("unexpected",), True),
        (("pages", 0, "unexpected"), True),
        (("regions", 0, "unexpected"), True),
        (("regions", 0, "text_runs", 0, "unexpected"), True),
    ],
)
def test_rejects_invalid_fields(layout, path, value):
    container = layout
    for key in path[:-1]:
        container = container[key]
    container[path[-1]] = value

    with pytest.raises(BookValidationError):
        validate_layout(layout)


@pytest.mark.parametrize(
    ("path", "field"),
    [
        (("pages", 0), "number"),
        (("pages", 0), "width"),
        (("pages", 0), "height"),
        (("regions", 0), "id"),
        (("regions", 0), "page"),
        (("regions", 0), "bbox"),
        (("regions", 0), "source_refs"),
        (("regions", 0), "text_runs"),
        (("regions", 0, "text_runs", 0), "source_ref"),
        (("regions", 0, "text_runs", 0), "bbox"),
        (("regions", 0, "text_runs", 0), "font_id"),
        (("regions", 0, "text_runs", 0), "font_size"),
        (("regions", 0, "text_runs", 0), "color"),
    ],
)
def test_rejects_missing_nested_fields(layout, path, field):
    container = layout
    for key in path:
        container = container[key]
    del container[field]

    with pytest.raises(BookValidationError):
        validate_layout(layout)


@pytest.mark.parametrize("field", ["font_id", "font_size", "color"])
def test_accepts_unknown_text_appearance(layout, field):
    layout["regions"][0]["text_runs"][0][field] = None

    validate_layout(layout)


@pytest.mark.parametrize("target", ["region", "run"])
@pytest.mark.parametrize("bbox", [[20, 0, 10, 10], [0, 20, 10, 10]])
def test_rejects_reversed_rectangles(layout, target, bbox):
    region = layout["regions"][0]
    container = region if target == "region" else region["text_runs"][0]
    container["bbox"] = bbox

    with pytest.raises(BookValidationError, match="expected x0"):
        validate_layout(layout)


@pytest.mark.parametrize(
    "path",
    [
        ("pages", 0, "width"),
        ("pages", 0, "height"),
        ("regions", 0, "bbox", 0),
        ("regions", 0, "text_runs", 0, "bbox", 0),
        ("regions", 0, "text_runs", 0, "font_size"),
    ],
)
@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_rejects_non_finite_geometry(layout, path, value):
    container = layout
    for key in path[:-1]:
        container = container[key]
    container[path[-1]] = value

    with pytest.raises(BookValidationError):
        validate_layout(layout)


def test_rejects_duplicate_page_numbers(layout):
    layout["pages"][1]["number"] = layout["pages"][0]["number"]

    with pytest.raises(BookValidationError) as caught:
        validate_layout(layout)

    message = str(caught.value)
    assert "duplicate page number 1" in message
    assert "$.pages[1].number" in message
    assert "$.pages[0].number" in message


def test_rejects_duplicate_region_ids(layout):
    layout["regions"][1]["id"] = layout["regions"][0]["id"]

    with pytest.raises(BookValidationError) as caught:
        validate_layout(layout)

    message = str(caught.value)
    assert "duplicate region ID" in message
    assert "$.regions[1].id" in message
    assert "$.regions[0].id" in message


def test_rejects_unknown_page_reference(layout):
    layout["regions"][0]["page"] = 99

    with pytest.raises(BookValidationError, match="unknown page number 99"):
        validate_layout(layout)


def test_rejects_run_source_missing_from_region(layout):
    layout["regions"][0]["text_runs"][0]["source_ref"] = "unlisted-source"

    with pytest.raises(BookValidationError) as caught:
        validate_layout(layout)

    assert "$.regions[0].text_runs[0].source_ref" in str(caught.value)
