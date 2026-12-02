"""Prepare complete books with visible-page fallbacks and readable reports."""

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from .book_graphics import prepare_graphics
from .extract import _json, _page
from .grouping import group_page
from .list_spacing import normalize_list_spacing
from .scribus_plan import _text_frame


def _fenced(text):
    fence = "`" * max(3, 1 + max((len(m.group()) for m in re.finditer(r"`+", text)), default=0))
    return f"{fence}text\n{text}\n{fence}\n"


def _sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _raw_blocks(page):
    """Join original spans without inserting guessed spaces or repairing words."""
    blocks = defaultdict(lambda: defaultdict(list))
    for obj in page["objects"]:
        if obj["kind"] == "text_fragment":
            blocks[obj["engine_block"]][obj["engine_line"]].append(obj["text"])
    return [
        (key, "\n".join("".join(spans) for spans in lines.values()))
        for key, lines in blocks.items()
    ]


def _has_regular_baseline_peer(fragment, objects):
    source = fragment["source"]
    size = source["size"]
    baseline = source["origin"][1]

    for other in objects:
        if (
            other["kind"] != "text_fragment"
            or other["id"] == fragment["id"]
            or other["engine_block"] != fragment["engine_block"]
            or not other["text"].strip()
        ):
            continue

        peer = other["source"]
        if peer.get("flags", 0) & 1:
            continue

        if (
            abs(peer["size"] - size) <= 0.08 * size
            and abs(peer["origin"][1] - baseline) <= 0.2 * size
        ):
            return True

    return False


def _group_book_page(page):
    """Keep inline raised text and its line neighbors in separate source-sized frames."""
    objects = page["objects"]
    affected_lines = {
        (obj["engine_block"], obj["engine_line"])
        for obj in objects
        if obj["kind"] == "text_fragment"
        and obj["source"].get("flags", 0) & 1
        and not _has_regular_baseline_peer(obj, objects)
    }
    isolated = {
        obj["id"]
        for obj in objects
        if obj["kind"] == "text_fragment"
        and (obj["engine_block"], obj["engine_line"]) in affected_lines
    }
    return group_page(page, isolated_fragment_ids=isolated)


def _reason(pdf_page, page, groups, paths):
    if page["rotation"]:
        return "Rotated page; original page appearance retained."
    if pdf_page.first_annot or pdf_page.first_widget:
        return "Annotations or forms are present; original page appearance retained."
    if any(o["kind"] not in {"text_fragment", "image"} for o in page["objects"]):
        return "Unrecognized content requires original page preservation."
    if any(
        p["kind"] not in {"fill-text", "fill-image", "fill-path", "stroke-path"}
        for p in page["paint_log"]
    ):
        return "Unsupported drawing operations require original page preservation."
    if any(not line["horizontal"] for line in groups["lines"]):
        return "Vertical or angled text requires original page preservation."
    marker_ids = {
        fid for b in groups["blocks"] if b["kind"] == "list_marker" for fid in b["fragment_ids"]
    }
    for obj in page["objects"]:
        if obj["kind"] != "text_fragment" or obj["id"] in marker_ids:
            continue
        source = obj["source"]
        if (
            source.get("flags", 0) & 1
            and obj["id"] not in groups.get("isolated_fragment_ids", [])
            and not _has_regular_baseline_peer(obj, page["objects"])
        ):
            return "Raised text requires original page preservation."

        if source.get("alpha", 255) != 255:
            return "Transparent text requires original page preservation."
        if any(ord(c) > 0xFFFF or 0xE000 <= ord(c) <= 0xF8FF for c in obj["text"]):
            return "Special characters require original page preservation."
    for trace in pdf_page.get_texttrace():
        if trace.get("opacity", 1) != 1 or trace.get("type", 0) != 0:
            return "Special text rendering requires original page preservation."
    return None


def _layout_warnings(pdf_page, group):
    warnings = []
    if group.get("isolated_fragment_ids"):
        warnings.append(
            f"{len(group['isolated_fragment_ids'])} text fragments on raised-text lines "
            "retained in separate editable frames at original bounds. "
            "They are not linked superscript text; review baselines and overflow."
        )
    links = pdf_page.get_links()
    if links:
        warnings.append(
            f"{len(links)} PDF link(s): page text retained; clickable destinations and "
            "link annotation borders are not recreated. Original links remain in source.pdf."
        )
    blocks = [block for block in group["blocks"] if block["kind"] != "list_marker"]
    for index, block in enumerate(blocks):
        box = block["bbox"]
        overlaps = [
            other["id"]
            for other in blocks[:index]
            if box[0] < other["bbox"][2]
            and other["bbox"][0] < box[2]
            and box[1] < other["bbox"][3]
            and other["bbox"][1] < box[3]
        ]
        if overlaps:
            warnings.append(
                f"Text block {block['id']} overlaps "
                + ", ".join(overlaps)
                + "; original frame positions retained. Review stacking and text overflow."
            )
    return warnings


def prepare_book(
    source,
    destination,
    *,
    font_map=None,
    on_progress=None,
    on_status=None,
    font_preferences=None,
    font_selections=None,
    automatic_fonts=None,
    page_numbers=None,
):
    """Prepare every page. Scribus performs font preflight and SLA creation later."""
    import pymupdf

    source, destination = Path(source), Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    mapping = {"schema_version": 1, "fonts": {}, "fragment_fonts": {}}
    if font_map:
        mapping = json.loads(Path(font_map).read_text(encoding="utf-8"))
        if mapping.get("schema_version") != 1:
            raise ValueError("Unsupported font mapping")
        if mapping.get("extraction_sha256"):
            raise ValueError("Book font maps must not be bound to a different extraction")
    data = source.read_bytes()
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        if not pdf.is_pdf or pdf.needs_pass or not len(pdf):
            raise ValueError("A readable, unencrypted PDF with pages is required")
        selected_pages = (
            list(range(1, len(pdf) + 1)) if page_numbers is None else sorted(set(page_numbers))
        )
        if not selected_pages or any(
            type(n) is not int or not 1 <= n <= len(pdf) for n in selected_pages
        ):
            raise ValueError("Select physical PDF pages within the source document")
        with TemporaryDirectory(prefix=".book-export-", dir=destination.parent) as tmp:
            root = Path(tmp) / "book"
            internal = root / ".internal"
            evidence = internal / "extraction"
            for folder in (
                root / "assets",
                evidence / "assets/images",
                evidence / "assets/graphics",
                evidence / "fonts",
                evidence / "pages",
            ):
                folder.mkdir(parents=True, exist_ok=True)
            # Preserve original vectors, embedded fonts and PDF features as source evidence.
            (root / "assets/source.pdf").write_bytes(data)
            fonts, pages, notes = {}, [], []
            with (root / "Text-blocks.md").open("w", encoding="utf-8", newline="\n") as text_report:
                text_report.write(
                    "# Extracted text blocks\n\nOriginal engine blocks and span text; "
                    "no translation, whitespace repair or dehyphenation.\n"
                    "Line boundaries are represented by line breaks. "
                    "PDF text extraction is not semantic formula reconstruction.\n\n"
                )
                for number in selected_pages:
                    pdf_page = pdf.load_page(number - 1)
                    if on_progress:
                        on_progress(number, len(pdf))
                    size = [pdf_page.rect.width, pdf_page.rect.height]
                    asset = f"assets/page-{number:04d}.png"
                    frames, graphics, reason, blocks = [], [], None, []
                    warnings = []
                    try:
                        page = _page(pdf, pdf_page, evidence, fonts, False)
                        _json(evidence / "pages" / f"page-{number:04d}.json", page)
                        blocks = _raw_blocks(page)
                        page, spacing_removed = normalize_list_spacing(
                            page, pdf_page.get_texttrace()
                        )
                        spacing_repairs = page.get("list_spacing_repairs", [])
                        if spacing_removed or spacing_repairs:
                            _json(
                                internal / f"spacing-{number:04d}.json",
                                {
                                    "omitted_fragment_ids": spacing_removed,
                                    "repaired_fragments": spacing_repairs,
                                },
                            )
                        group = _group_book_page(page)
                        _json(internal / f"groups-{number:04d}.json", group)
                        paths = json.loads(
                            (evidence / page["graphics_file"]).read_text(encoding="utf-8")
                        )["paths"]
                        reason = _reason(pdf_page, page, group, paths)
                        if reason is None:
                            warnings = _layout_warnings(pdf_page, group)
                            if spacing_removed or spacing_repairs:
                                warnings.append(
                                    f"{len(spacing_removed) + len(spacing_repairs)} "
                                    "list-prefix spacing artifacts omitted "
                                    "from editable text using PDF character evidence. "
                                    "Original extraction retained."
                                )
                            objects = {o["id"]: o for o in page["objects"]}
                            lines = {line["id"]: line for line in group["lines"]}
                            frames = [
                                _text_frame(
                                    b, lines, objects, fonts, mapping, allow_uncertain_fonts=True
                                )
                                for b in group["blocks"]
                                if b["kind"] != "list_marker"
                            ]
                            graphics = prepare_graphics(
                                pdf_page, page, group, paths, evidence, root
                            )
                    except (ValueError, RuntimeError, KeyError, TypeError) as error:
                        reason = (
                            "Text or layout reconstruction could not be completed; "
                            "original page retained."
                        )
                        _json(internal / f"diagnostic-{number:04d}.json", {"error": str(error)})
                        frames = []
                        graphics = []
                    for graphic in graphics:
                        if graphic.get("warning"):
                            notes.append(
                                f"- PDF page {number}, {graphic['id']}: {graphic['warning']}"
                            )
                        raster = graphic.get("rasterization")
                        if raster:
                            notes.append(
                                f"- PDF page {number}: {raster['reason']} "
                                f"({raster['elements']} SVG elements, {raster['dpi']} dpi). "
                                "Text remains separate; original vector SVG retained."
                            )
                    if reason is None:
                        notes.extend(f"- PDF page {number}: {warning}" for warning in warnings)
                    label = pdf_page.get_label()
                    text_report.write(
                        f"## PDF page {number}\n\nPrinted label: "
                        f"{json.dumps(label, ensure_ascii=False)}\n\n"
                    )
                    if not blocks:
                        text_report.write(
                            "No extractable text blocks were obtained. "
                            "See the original page asset.\n\n"
                        )
                    for key, text in blocks:
                        text_report.write(
                            f"### Block page-{number:04d}-engine-{key}\n\n" + _fenced(text) + "\n"
                        )
                    if reason:
                        pdf_page.get_pixmap(
                            matrix=pymupdf.Matrix(4, 4), alpha=False, annots=True
                        ).save(root / asset)
                        notes.append(f"- PDF page {number}: {reason}")
                    pages.append(
                        {
                            "pdf_page": number,
                            "size": size,
                            "label": label,
                            "fallback": asset,
                            "reason": reason,
                            "texts": frames,
                            "graphics": graphics,
                            "warnings": warnings if reason is None else [],
                        }
                    )
            _json(internal / "fonts.json", list(fonts.values()))
            assets = {}
            asset_files = sorted((root / "assets").iterdir())
            for index, path in enumerate(asset_files, 1):
                if on_status:
                    on_status(f"Checksumming asset {index}/{len(asset_files)}: {path.name}")
                assets[path.relative_to(root).as_posix()] = _sha256_file(path)
            if on_status:
                on_status("Writing book plan and reports...")
            _json(
                internal / "book-plan.json",
                {
                    "schema_version": 1,
                    "kind": "scribus_book_plan",
                    "source": {"name": source.name, "sha256": hashlib.sha256(data).hexdigest()},
                    "pages": pages,
                    "assets": assets,
                    "fonts": list(fonts.values()),
                    "font_preferences": font_preferences or {},
                    "font_selections": font_selections or {},
                    "automatic_fonts": automatic_fonts or {},
                },
            )
            with (root / "Fonts.md").open("w", encoding="utf-8", newline="\n") as report:
                report.write(
                    "# Font overview\n\nAvailability and replacements will be checked "
                    "inside Scribus. Original-page images need no installed fonts.\n\n"
                )
                for font in fonts.values():
                    report.write("- " + font["pdf_name"] + "\n")
            (root / "Notes.md").write_text(
                "# Book export notes\n\nPreparation complete; "
                "SLA creation and visual review pending.\n\n"
                "Fallback pages use a single 288 dpi image without editable overlays. "
                "The source PDF is retained in assets/source.pdf for original vector detail. "
                "Interactive PDF behavior is not reproduced in the SLA.\n\n"
                + "\n".join(notes)
                + "\n",
                encoding="utf-8",
                newline="\n",
            )
            if destination.exists():
                raise FileExistsError(destination)
            if on_status:
                on_status("Publishing completed book package...")
            root.rename(destination)
    return destination
