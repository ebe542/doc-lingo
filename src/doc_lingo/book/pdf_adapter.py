"""Build a provisional book package from existing PDF extraction tools."""

import hashlib
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast

from doc_lingo.book.classification import classify_group
from doc_lingo.book.loading import _book_path, _read_json, load_book
from doc_lingo.book.reports import render_text_blocks
from doc_lingo.pdf_layout import extract_layout
from doc_lingo.pdf_layout.grouping import group_layout


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _read_mapping(path: Path) -> dict[str, Any]:
    value = _read_json(path)
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return cast(dict[str, Any], value)


def _evidence_reference(root: Path, path: Path) -> dict[str, str]:
    return {
        "file": path.relative_to(root).as_posix(),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def _font_inventory(extraction: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "fonts": [
            {
                "id": font["id"],
                "source_name": font["pdf_name"] if font["pdf_name"].strip() else None,
                "family": None,
                "style": None,
                "embedded": font["embedded"],
                "subset": bool(font["subset_prefix"]),
                "identification": "unknown",
            }
            for font in extraction["fonts"]
        ],
    }


def _text_run(fragment: dict[str, Any]) -> dict[str, Any]:
    source = fragment["source"]
    color = source.get("color")
    size = source.get("size")

    return {
        "source_ref": fragment["id"],
        "bbox": source["bbox"],
        "font_id": fragment["font_id"],
        "font_size": size if size is not None and size > 0 else None,
        "color": f"#{color:06X}" if type(color) is int and 0 <= color <= 0xFFFFFF else None,
    }


def _convert_page(
    page: dict[str, Any], grouped: dict[str, Any]
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    fragments = {item["id"]: item for item in page["objects"] if item["kind"] == "text_fragment"}

    memberships = Counter(
        identifier for group in grouped["blocks"] for identifier in group["fragment_ids"]
    )
    if memberships != Counter(fragments.keys()):
        raise ValueError(
            f"PDF page {page['pdf_page']}: grouping must cover every text fragment exactly once"
        )

    blocks: list[dict[str, Any]] = []
    regions: list[dict[str, Any]] = []
    lines = {line["id"]: line for line in grouped["lines"]}

    groups = grouped["blocks"]
    for index, group in enumerate(groups):
        following = groups[index + 1] if index + 1 < len(groups) else None
        region_id = f"layout-{group['id']}"
        block: dict[str, Any] = {
            "id": f"block-{group['id']}",
            **classify_group(group, lines, following=following),
            "source_refs": group["fragment_ids"],
            "layout_refs": [region_id],
        }
        if group["text"].strip():
            block["text"] = group["text"]
        blocks.append(block)

        regions.append(
            {
                "id": region_id,
                "page": page["pdf_page"],
                "bbox": group["bbox"],
                "source_refs": group["fragment_ids"],
                "text_runs": [
                    _text_run(fragments[identifier]) for identifier in group["fragment_ids"]
                ],
            }
        )

    for item in page["objects"]:
        if item["kind"] == "text_fragment":
            continue

        region_refs = []
        bbox = item["source"].get("bbox")
        if bbox is not None:
            region_id = f"layout-{item['id']}"
            region_refs.append(region_id)
            regions.append(
                {
                    "id": region_id,
                    "page": page["pdf_page"],
                    "bbox": bbox,
                    "source_refs": [item["id"]],
                    "text_runs": [],
                }
            )

        blocks.append(
            {
                "id": f"block-{item['id']}",
                "type": "unknown",
                "reason": (
                    f"Unclassified source object ({item['kind']}); "
                    "its position in reading order has not been determined."
                ),
                "source_refs": [item["id"]],
                "layout_refs": region_refs,
            }
        )

    x0, y0, x1, y1 = page["crop_box"]
    page_layout = {
        "number": page["pdf_page"],
        "width": x1 - x0,
        "height": y1 - y0,
    }
    return page_layout, blocks, regions


def _write_font_report(root: Path, inventory: dict[str, Any]) -> None:
    lines = [
        "# Required source fonts",
        "",
        "Names are copied from PDF resources.",
        "Family and style identification remains unresolved.",
        "Fonts are not acquired, installed, or substituted.",
        "",
    ]

    for font in inventory["fonts"]:
        name = font["source_name"]
        if name is None:
            name = "Unknown font name"
        name = name.replace("\r", " ").replace("\n", " ")
        lines.append(
            f"- {name} ({font['id']}): embedded={font['embedded']}, subset={font['subset']}"
        )

    if not inventory["fonts"]:
        lines.append("No font resources were reported.")

    (root / "Fonts.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def reconstruct_pdf(
    source: Path,
    destination: Path,
    *,
    language: str,
    pages: tuple[int, ...] | None = None,
) -> Path:
    """Create a provisional book package from all or selected PDF pages.

    The destination parent must exist. Existing destinations are never
    replaced. The source PDF is not copied into the package.
    """
    if not language.strip():
        raise ValueError("A source language is required")

    source = Path(source)
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(destination)

    with TemporaryDirectory(prefix=".book-reconstruction-", dir=destination.parent) as temporary:
        root = Path(temporary) / "book"
        evidence = root / "evidence"
        evidence.mkdir(parents=True)

        extraction_root = evidence / "extraction"
        grouping_root = evidence / "grouping"

        extraction_path = extract_layout(
            source,
            extraction_root,
            pages=pages,
            export_fonts=False,
        )
        grouping_path = group_layout(extraction_root, grouping_root)

        extraction = _read_mapping(extraction_path)
        grouping = _read_mapping(grouping_path)
        grouping_refs = {
            reference["pdf_page"]: reference["file"] for reference in grouping["pages"]
        }

        layout_pages = []
        blocks = []
        regions = []

        for reference in sorted(extraction["pages"], key=lambda entry: entry["pdf_page"]):
            page = _read_mapping(_book_path(extraction_root, reference["file"]))
            grouped = _read_mapping(_book_path(grouping_root, grouping_refs[reference["pdf_page"]]))
            page_layout, page_blocks, page_regions = _convert_page(page, grouped)
            layout_pages.append(page_layout)
            blocks.extend(page_blocks)
            regions.extend(page_regions)

        source_info = extraction["source"]
        manifest = {
            "schema_version": "1.0",
            "book_id": f"book-{source_info['sha256']}",
            "language": language,
            "source": {
                "filename": source_info["name"],
                "sha256": source_info["sha256"],
                "page_count": source_info["page_count"],
            },
            "files": {
                "content": "content.json",
                "fonts": "fonts.json",
                "layout": "layout.json",
            },
            "evidence": {
                "extraction": _evidence_reference(root, extraction_path),
                "grouping": _evidence_reference(root, grouping_path),
            },
        }
        if pages is not None:
            manifest["selected_pages"] = sorted(
                reference["pdf_page"] for reference in extraction["pages"]
            )
        inventory = _font_inventory(extraction)

        _write_json(root / "book.json", manifest)
        _write_json(root / "content.json", {"schema_version": "1.0", "blocks": blocks})
        _write_json(root / "fonts.json", inventory)
        _write_json(
            root / "layout.json",
            {
                "schema_version": "1.0",
                "coordinate_system": {
                    "unit": "pt",
                    "origin": "top-left",
                    "x_direction": "right",
                    "y_direction": "down",
                },
                "pages": layout_pages,
                "regions": regions,
            },
        )

        _write_font_report(root, inventory)
        (root / "Notes.md").write_text(
            "# Reconstruction status\n\n"
            "This package is a provisional reconstruction, not a finished book.\n\n"
            "- Text groups retain their extracted line breaks.\n"
            "- Paragraph and heading roles are geometric heuristics; "
            "semantic roles and reading order remain unverified.\n"
            "- Other semantic roles and reading order remain unverified.\n"
            "- Non-text objects follow text groups within each page's block list.\n"
            "- Images and vector drawings remain in the extraction evidence.\n"
            "- Vector drawings do not yet have semantic content blocks.\n"
            "- Font-resource matching retains the extractor's uncertainty.\n"
            "- Source geometry uses unrotated page coordinates.\n"
            "- No translation or rendering has been performed.\n",
            encoding="utf-8",
            newline="\n",
        )

        book = load_book(root)
        (root / "Text-blocks.md").write_text(
            render_text_blocks(book),
            encoding="utf-8",
            newline="\n",
        )

        if destination.exists():
            raise FileExistsError(destination)
        root.rename(destination)

    return destination / "book.json"
