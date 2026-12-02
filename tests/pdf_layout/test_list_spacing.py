"""List-prefix cleanup requires source geometry and painted-character evidence."""

from copy import deepcopy

import pytest

from doc_lingo.pdf_layout.grouping import group_page
from doc_lingo.pdf_layout.list_spacing import normalize_list_spacing
from tests.pdf_layout.test_grouping import fragment


def example():
    marker = fragment("marker", "•", 96, 420, 103.7)
    space = fragment("gap", " ", 103.7, 420, 108)
    control = fragment("control", "\x07", 108, 420, 109.9)
    text = fragment("text", "First line", 108, 420, 400)
    continuation = fragment("next", "continued item", 108, 434, 300, line=1)
    for obj in (space, control):
        obj["source"]["font"] = "Example"
        obj["source"]["chars"] = [
            {
                "c": obj["text"],
                "origin": obj["source"]["origin"],
                "synthetic": obj is space,
                "bbox": obj["source"]["bbox"],
            }
        ]
    page = {
        "id": "page-0001",
        "pdf_page": 1,
        "objects": [marker, space, control, text, continuation],
    }
    traces = [{"font": "Example", "chars": [(32, 3, (108, 420), (108, 410, 109.9, 420))]}]
    return page, traces


def test_cleanup_preserves_raw_evidence_and_joins_list_continuation():
    page, traces = example()
    before = deepcopy(page)
    derived, removed = normalize_list_spacing(page, traces)
    assert page == before
    assert removed == ["control", "gap"]
    grouped = group_page(derived)
    blocks = [b for b in grouped["blocks"] if b["kind"] != "list_marker"]
    assert len(blocks) == 1
    assert blocks[0]["fragment_ids"] == ["text", "next"]
    assert blocks[0]["bbox"][0] == 108
    assert "\x07" not in blocks[0]["text"]


@pytest.mark.parametrize(
    "case",
    [
        "no_trace",
        "visible_glyph",
        "wrong_font",
        "no_overlap",
        "not_list",
        "no_text",
        "ordinary_space",
        "no_chars",
    ],
)
def test_controls_are_not_blindly_discarded(case):
    page, traces = example()
    control = page["objects"][2]
    if case == "no_trace":
        traces = []
    elif case == "visible_glyph":
        traces[0]["chars"] = [(42, 3, (108, 420), (108, 410, 109.9, 420))]
    elif case == "wrong_font":
        traces[0]["font"] = "Other"
    elif case == "no_overlap":
        control["source"]["chars"][0]["origin"] = [104, 420]
    elif case == "not_list":
        page["objects"][0]["text"] = "Title"
    elif case == "no_text":
        page["objects"] = page["objects"][:3]
    elif case == "ordinary_space":
        control["text"] = " "
        control["source"]["chars"][0]["c"] = " "
    elif case == "no_chars":
        control["source"]["chars"] = []
    _, removed = normalize_list_spacing(page, traces)
    assert "control" not in removed


def mixed_example():
    page, traces = example()
    control, text = page["objects"][2:4]
    original = text["text"]
    width = (400 - 108) / len(original)
    text["source"]["font"] = "Example"
    text["source"]["chars"] = control["source"]["chars"] + [
        {
            "c": c,
            "origin": [108 + i * width, 420],
            "bbox": [108 + i * width, 410, 108 + (i + 1) * width, 420],
            "synthetic": False,
        }
        for i, c in enumerate(original)
    ]
    text["text"] = "\x07" + original
    page["objects"].remove(control)
    traces.append(
        {
            "font": "Example",
            "chars": [
                (ord(original[0]), 54, (108, 420), (108, 410, 108 + width, 420)),
            ],
        }
    )
    return page, traces


def test_control_prefix_in_visible_span_is_removed_without_losing_text_or_styles():
    from doc_lingo.pdf_layout.scribus_plan import _text_frame

    page, traces = mixed_example()
    before = deepcopy(page)
    derived, removed = normalize_list_spacing(page, traces)
    assert page == before
    assert removed == ["gap"]
    assert derived["list_spacing_repairs"][0]["fragment_id"] == "text"
    grouped = group_page(derived)
    block = next(b for b in grouped["blocks"] if b["kind"] != "list_marker")
    assert block["fragment_ids"] == ["text", "next"]
    objects = {o["id"]: {**o, "font_id": "font"} for o in derived["objects"]}
    frame = _text_frame(
        block,
        {line["id"]: line for line in grouped["lines"]},
        objects,
        {"font": {"pdf_name": "Example"}},
        {},
    )
    assert frame["text"] == "First line\u2028continued item"
    assert [r["start"] for r in frame["runs"]] == [0, 11]
    assert frame["runs"][0]["length"] == 10
    assert frame["bbox"][0] == 108


@pytest.mark.parametrize("case", ["no_trace", "ambiguous_width", "shifted", "inconsistent_text"])
def test_mixed_prefix_requires_unambiguous_whitespace_evidence(case):
    page, traces = mixed_example()
    if case == "no_trace":
        traces = []
    elif case == "ambiguous_width":
        traces[-1]["chars"] = [(70, 54, (108, 420), (108, 410, 109.9, 420))]
    elif case == "shifted":
        page["objects"][2]["source"]["chars"][0]["origin"] = [107, 420]
    else:
        page["objects"][2]["text"] += "additional text"
    derived, _ = normalize_list_spacing(page, traces)
    assert derived["list_spacing_repairs"] == []
    assert next(o for o in derived["objects"] if o["id"] == "text")["text"].startswith("\x07")
