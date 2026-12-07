"""Conservative semantic hints derived from existing text groups."""

import re
from statistics import median
from typing import Any

_LIST_START = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
_NON_HEADING_MARKER = re.compile(r"^\s*(?:[-*•]|\d+\))\s+")
_HEADING_NUMBER = re.compile(r"^\s*(?P<number>[1-9]\d*(?:\.\d+)*)\.?\s+\S")


def _paragraph(group: dict[str, Any], members: list[dict[str, Any]]) -> bool:
    return (
        group["kind"] == "paragraph_candidate"
        and len(members) >= 2
        and bool(group["text"].strip())
        and group["layout"]["alignment"] == "left"
        and not group["marker_ids"]
        and all(
            line["horizontal"]
            and not line.get("isolated", False)
            and line["role"] == "text"
            and not line["marker_ids"]
            and not _LIST_START.match(line["text"])
            for line in members
        )
    )


def _heading(
    group: dict[str, Any],
    members: list[dict[str, Any]],
    lines: dict[str, dict[str, Any]],
    following: dict[str, Any] | None,
) -> bool:
    if (
        following is None
        or group["kind"] not in {"single_line", "paragraph_candidate"}
        or not 1 <= len(members) <= 2
        or not group["text"].strip()
        or group["marker_ids"]
    ):
        return False

    if any(
        not line["horizontal"]
        or line.get("isolated", False)
        or line["role"] != "text"
        or line["marker_ids"]
        or _NON_HEADING_MARKER.match(line["text"])
        for line in members
    ):
        return False

    body_lines = [lines[identifier] for identifier in following["line_ids"]]
    if not _paragraph(following, body_lines):
        return False

    body_size = median(line["size"] for line in body_lines)
    if body_size <= 0 or min(line["size"] for line in members) < 1.2 * body_size:
        return False

    heading_box = group["bbox"]
    body_box = following["bbox"]
    gap = body_box[1] - heading_box[3]
    overlap = min(heading_box[2], body_box[2]) - max(heading_box[0], body_box[0])

    return 0 <= gap <= 3 * body_size and overlap > 0


def classify_group(
    group: dict[str, Any],
    lines: dict[str, dict[str, Any]],
    *,
    following: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assign a provisional role without changing source text or geometry."""
    members = [lines[identifier] for identifier in group["line_ids"]]

    if _heading(group, members, lines, following):
        match = _HEADING_NUMBER.match(group["text"])
        level = len(match.group("number").split(".")) if match else None
        return {"type": "heading", "level": level}

    if _paragraph(group, members):
        return {"type": "paragraph"}

    return {
        "type": "unknown",
        "reason": (
            f"Unclassified text group ({group['kind']}); "
            "semantic role and reading order require review."
        ),
    }
