"""Readable inspection reports for reconstructed book packages."""

import re
from typing import Any, cast

from doc_lingo.book.loading import BookData


def _visible_controls(text: str) -> str:
    """Expose control characters in reports without changing source data."""
    return "".join(
        f"[U+{ord(character):04X}]"
        if (ord(character) < 32 and character not in "\n\r\t") or 127 <= ord(character) <= 159
        else character
        for character in text
    )


def _inline(value: str) -> str:
    """Keep metadata on one line and escape Markdown syntax."""
    text = " ".join(_visible_controls(value).splitlines())
    return re.sub(r"([\\`*_\[\]<>])", r"\\\1", text)


def render_text_blocks(book: BookData) -> str:
    """Render validated book content without changing text or block order."""
    content = cast(dict[str, Any], book.content)
    layout = cast(dict[str, Any], book.layout)
    region_pages = {region["id"]: region["page"] for region in layout["regions"]}

    sections = [
        "# Text blocks",
        "",
        "Inspection report only; edits are not imported.",
        "PDF page numbers are physical pages, starting at 1.",
        "Block order and semantic roles may still require review.",
        "Control characters are displayed as [U+XXXX]; source data is unchanged.",
        "",
        f"Total blocks: {len(content['blocks'])}",
    ]

    for index, block in enumerate(content["blocks"], start=1):
        pages = sorted({region_pages[reference] for reference in block["layout_refs"]})
        page_label = ", ".join(str(page) for page in pages) or "not assigned"

        sections.extend(
            [
                "",
                f"## Block {index}",
                "",
                f"- ID: {_inline(block['id'])}",
                f"- PDF pages: {page_label}",
                f"- Type: {_inline(block['type'])}",
            ]
        )
        if block["type"] == "heading":
            level = block["level"]
            label = str(level) if level is not None else "unknown"
            sections.append(f"- Heading level: {label}")

        if "reason" in block:
            sections.append(f"- Reason: {_inline(block['reason'])}")

        sections.append("")
        text = block.get("text")

        if text is None:
            sections.append("No extracted text is available for this block.")
            continue

        text = _visible_controls(text)
        fence = "```"
        while fence in text:
            fence += "`"

        ending = "" if text.endswith("\n") else "\n"
        sections.append(f"{fence}text\n{text}{ending}{fence}")

    return "\n".join(sections) + "\n"
