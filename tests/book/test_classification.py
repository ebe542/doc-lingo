"""Tests for provisional paragraph classification."""

from copy import deepcopy

import pytest

from doc_lingo.book.classification import classify_group


@pytest.fixture
def candidate():
    lines = {
        "line-1": {
            "id": "line-1",
            "text": "First line of text",
            "horizontal": True,
            "isolated": False,
            "role": "text",
            "marker_ids": [],
        },
        "line-2": {
            "id": "line-2",
            "text": "followed by another line.",
            "horizontal": True,
            "isolated": False,
            "role": "text",
            "marker_ids": [],
        },
    }
    group = {
        "kind": "paragraph_candidate",
        "text": "First line of text\nfollowed by another line.",
        "line_ids": ["line-1", "line-2"],
        "marker_ids": [],
        "layout": {"alignment": "left"},
    }
    return group, lines


def test_classifies_multiline_candidate_without_modification(candidate):
    original = deepcopy(candidate)
    group, lines = candidate

    assert classify_group(group, lines) == {"type": "paragraph"}
    assert candidate == original


@pytest.mark.parametrize(
    "kind",
    ["single_line", "list_item_candidate", "list_marker"],
)
def test_retains_other_group_kinds_as_unknown(candidate, kind):
    group, lines = candidate
    group["kind"] = kind

    result = classify_group(group, lines)

    assert result["type"] == "unknown"
    assert kind in result["reason"]


def test_retains_centered_candidate_as_unknown(candidate):
    group, lines = candidate
    group["layout"]["alignment"] = "center"

    assert classify_group(group, lines)["type"] == "unknown"


def test_retains_group_with_marker_as_unknown(candidate):
    group, lines = candidate
    group["marker_ids"] = ["bullet-1"]

    assert classify_group(group, lines)["type"] == "unknown"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("horizontal", False),
        ("isolated", True),
        ("role", "list_marker"),
        ("marker_ids", ["bullet-1"]),
        ("text", "- A list item"),
        ("text", "2. A numbered item"),
    ],
)
def test_retains_group_with_excluded_line_as_unknown(candidate, field, value):
    group, lines = candidate
    lines["line-2"][field] = value

    assert classify_group(group, lines)["type"] == "unknown"


def test_does_not_invent_heading_for_single_line(candidate):
    group, lines = candidate
    group["line_ids"] = ["line-1"]

    result = classify_group(group, lines)

    assert result["type"] == "unknown"
    assert "level" not in result


def test_retains_blank_group_as_unknown(candidate):
    group, lines = candidate
    group["text"] = " \n "

    assert classify_group(group, lines)["type"] == "unknown"


@pytest.fixture
def heading_context():
    lines = {
        "heading": {
            "id": "heading",
            "text": "Introduction",
            "horizontal": True,
            "isolated": False,
            "role": "text",
            "marker_ids": [],
            "size": 16,
        },
        "body-1": {
            "id": "body-1",
            "text": "First line of body text",
            "horizontal": True,
            "isolated": False,
            "role": "text",
            "marker_ids": [],
            "size": 10,
        },
        "body-2": {
            "id": "body-2",
            "text": "followed by another line.",
            "horizontal": True,
            "isolated": False,
            "role": "text",
            "marker_ids": [],
            "size": 10,
        },
    }
    heading = {
        "kind": "single_line",
        "text": "Introduction",
        "line_ids": ["heading"],
        "marker_ids": [],
        "layout": {"alignment": "left"},
        "bbox": [20, 20, 200, 40],
    }
    body = {
        "kind": "paragraph_candidate",
        "text": "First line of body text\nfollowed by another line.",
        "line_ids": ["body-1", "body-2"],
        "marker_ids": [],
        "layout": {"alignment": "left"},
        "bbox": [20, 50, 300, 80],
    }
    return heading, body, lines


@pytest.mark.parametrize(
    ("text", "level"),
    [
        ("Introduction", None),
        ("2 Introduction", 1),
        ("2. Introduction", 1),
        ("2.3 Background", 2),
        ("2.3.1 Details", 3),
        ("Appendix A", None),
    ],
)
def test_heading_role_and_numbering_are_separate(heading_context, text, level):
    heading, body, lines = heading_context
    heading["text"] = text
    lines["heading"]["text"] = text
    original = deepcopy(heading_context)

    result = classify_group(heading, lines, following=body)

    assert result == {"type": "heading", "level": level}
    assert heading_context == original


def test_numbering_without_typographic_support_is_not_heading(heading_context):
    heading, body, lines = heading_context
    heading["text"] = "2.3 Background"
    lines["heading"]["text"] = heading["text"]
    lines["heading"]["size"] = 10

    result = classify_group(heading, lines, following=body)

    assert result["type"] == "unknown"


@pytest.mark.parametrize(
    "change",
    [
        "missing_body",
        "distant_body",
        "different_column",
        "body_above",
        "list_body",
        "isolated",
        "rotated",
        "marker",
        "list_text",
    ],
)
def test_heading_guards_preserve_uncertain_cases(heading_context, change):
    heading, body, lines = heading_context
    following = body

    if change == "missing_body":
        following = None
    elif change == "distant_body":
        body["bbox"] = [20, 100, 300, 130]
    elif change == "different_column":
        body["bbox"] = [220, 50, 400, 80]
    elif change == "body_above":
        body["bbox"] = [20, 0, 300, 15]
    elif change == "list_body":
        body["kind"] = "list_item_candidate"
    elif change == "isolated":
        lines["heading"]["isolated"] = True
    elif change == "rotated":
        lines["heading"]["horizontal"] = False
    elif change == "marker":
        heading["marker_ids"] = ["bullet"]
    else:
        lines["heading"]["text"] = "- A list item"

    assert classify_group(heading, lines, following=following)["type"] == "unknown"


def test_multiline_heading_keeps_text_and_numbering(heading_context):
    heading, body, lines = heading_context
    lines["heading-2"] = {
        **lines["heading"],
        "id": "heading-2",
        "text": "continued title",
    }
    heading["kind"] = "paragraph_candidate"
    heading["line_ids"].append("heading-2")
    heading["text"] = "3.2 A longer\ncontinued title"
    lines["heading"]["text"] = "3.2 A longer"

    assert classify_group(heading, lines, following=body) == {
        "type": "heading",
        "level": 2,
    }
