"""Run inside Scribus (Python 3.8 compatible) to create an editable SLA from a plan."""

import hashlib
import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile


def _base(name):
    return re.sub(r"^[A-Z]{6}\+", "", name).casefold()


def _asset(root, name, hashes):
    path = (root / name).resolve()
    if root.resolve() not in path.parents or name not in hashes:
        raise ValueError("Asset outside plan or absent from manifest")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != hashes[name]:
        raise ValueError(f"Changed asset: {name}")
    return path


def _fallback_font(available):
    # Deterministic, available regular faces; no claim of metric or glyph equivalence.
    for name in (
        "Noto Sans Regular",
        "DejaVu Sans Book",
        "DejaVu Sans Regular",
        "Arial Regular",
        "Liberation Sans Regular",
        "Helvetica Regular",
    ):
        if name in available:
            return name
    if not available:
        raise ValueError("No usable fonts available in Scribus; install a text font first")
    return sorted(
        available, key=lambda name: ("regular" not in name.casefold(), name.casefold(), name)
    )[0]


def _automatic_font(candidates, metadata, cache):
    """Choose the first verified available candidate; missing proposals never block import."""
    for index, candidate in enumerate(candidates):
        matches = []
        for name, row in metadata.items():
            if _base(row[2]) != _base(candidate["postscript_name"]) or len(row) < 6 or not row[5]:
                continue
            path = str(row[5])
            if path not in cache:
                try:
                    digest = hashlib.sha256()
                    with Path(path).open("rb") as stream:
                        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                            digest.update(chunk)
                    cache[path] = digest.hexdigest()
                except OSError:
                    cache[path] = None
            if cache[path] == candidate["sha256"]:
                matches.append(name)
        if matches:
            reason = "automatic local candidate: " + candidate["reason"]
            if candidate.get("tied") or len(matches) > 1:
                reason += "; equally ranked candidates; deterministic provisional choice"
            if index:
                reason += "; preferred candidates unavailable in Scribus"
            return sorted(matches)[0], reason + "; verify layout; text widths not measured"
    return None, None


def _resolve_fonts(scribus, plan, *, allow_fallback=False):
    available = set(scribus.getFontNames())
    metadata = {row[0]: row for row in scribus.getXFontNames() if row[0] in available}
    resolved, log = {}, []
    selected_cache = {}
    automatic_cache = {}
    file_cache = {}
    for page in plan["pages"]:
        for frame in page["texts"]:
            for run in frame["runs"]:
                choice = run["choice"]
                warning = None
                uncertainty = run.get("source_font_uncertainty")
                resource_names = uncertainty.get("candidates", []) if uncertainty else []
                duplicate_names = len(resource_names) > 1 and all(
                    _base(candidate) == _base(run["pdf_font"]) for candidate in resource_names
                )
                selection = (
                    None
                    if choice
                    else plan.get("font_selections", {}).get(
                        re.sub(r"^[A-Z]{6}\+", "", run["pdf_font"])
                    )
                )
                if selection:
                    key = (selection["postscript_name"], selection["sha256"])
                    if key not in selected_cache:
                        matches = []
                        for candidate, row in metadata.items():
                            if _base(row[2]) != _base(selection["postscript_name"]):
                                continue
                            if len(row) < 6 or not row[5]:
                                continue
                            with Path(row[5]).open("rb") as stream:
                                digest = hashlib.sha256()
                                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                                    digest.update(chunk)
                            if digest.hexdigest() == selection["sha256"]:
                                matches.append(candidate)
                        if len(matches) != 1:
                            raise ValueError(
                                "Selected font is unavailable, changed or ambiguous in Scribus: "
                                + selection["postscript_name"]
                                + "; install it and restart Scribus"
                            )
                        selected_cache[key] = matches[0]
                try:
                    if (
                        uncertainty
                        and not (duplicate_names and allow_fallback)
                        and not selection
                        and (not choice or choice["kind"] != "replacement")
                    ):
                        raise ValueError(f"Uncertain PDF source font: {run['pdf_font']}")
                    if selection:
                        name = selected_cache[key]
                    elif choice:
                        name = choice["scribus_name"]
                        if name not in available:
                            raise ValueError(f"Font unavailable in Scribus: {name}")
                        if choice["kind"] == "original" and (
                            name not in metadata
                            or _base(metadata[name][2]) != _base(run["pdf_font"])
                        ):
                            raise ValueError(f"Original font name mismatch: {name}")
                    else:
                        matches = [
                            name
                            for name, row in metadata.items()
                            if _base(row[2]) == _base(run["pdf_font"])
                        ]
                        if len(matches) != 1:
                            raise ValueError(
                                f"Choose a Scribus font explicitly for {run['pdf_font']}"
                            )
                        name = matches[0]
                    if duplicate_names and not choice and not selection:
                        warning = (
                            "Multiple PDF resources share the text font name; using the unique "
                            "available PostScript-name match; "
                            "PDF resource identity remains uncertain"
                        )
                except ValueError as error:
                    if not allow_fallback:
                        raise
                    warning = str(error)
                    pdf_name = re.sub(r"^[A-Z]{6}\+", "", run["pdf_font"])
                    if pdf_name not in automatic_cache:
                        automatic_cache[pdf_name] = _automatic_font(
                            plan.get("automatic_fonts", {}).get(pdf_name, []), metadata, file_cache
                        )
                    auto_name, auto_reason = automatic_cache[pdf_name]
                    preferred = plan.get("font_preferences", {}).get(
                        re.sub(r"^[A-Z]{6}\+", "", run["pdf_font"])
                    )
                    candidates = [
                        name
                        for name, row in metadata.items()
                        if preferred and _base(row[2]) == _base(preferred)
                    ]
                    name = auto_name or (
                        candidates[0] if len(candidates) == 1 else _fallback_font(available)
                    )
                    if auto_name:
                        warning += "; " + auto_reason
                    elif len(candidates) == 1:
                        warning += "; using the procurement catalog alternative"
                    elif plan.get("automatic_fonts", {}).get(pdf_name):
                        warning += "; proposed candidates unavailable; using general fallback"
                resolved[(page["pdf_page"], frame["id"], run["start"])] = name
                entry = {
                    "page": page["pdf_page"],
                    "block": frame["id"],
                    "original": run["pdf_font"],
                    "scribus_name": name,
                    "kind": "automatic_replacement"
                    if warning
                    else ("replacement" if selection else choice["kind"] if choice else "original"),
                    "reason": (
                        warning
                        + "; automatic available-font replacement. Review glyphs and wrapping."
                        if warning
                        else (
                            "Explicit user selection; font file checksum verified"
                            if selection
                            else choice["reason"]
                            if choice
                            else "Unique available PostScript name"
                        )
                    ),
                }
                if uncertainty:
                    entry["source_font_uncertainty"] = uncertainty
                    entry["reason"] += (
                        "; PDF source font unresolved for fragment "
                        + uncertainty["fragment"]
                        + "; candidate names: "
                        + (", ".join(uncertainty["candidates"]) or "none")
                    )
                if entry not in log:
                    log.append(entry)
    return resolved, log


def _draw_frame(scribus, page, frame, resolved, resources=None):
    x0, y0, x1, y1 = frame["bbox"]
    name = scribus.createText(x0, y0, x1 - x0, y1 - y0, frame["id"])
    scribus.setText(frame["text"], name)
    scribus.setTextDistances(0, 0, 0, 0, name)
    scribus.setFirstLineOffset(scribus.FLOP_REALGLYPHHEIGHT, name)
    if resources is None:
        resources = {"styles": {}, "colors": set()}
    # Exact values only: do not round away intentional layout differences.
    key = (frame["line_spacing"], frame["first_indent"], frame.get("alignment", "left"))
    if key not in resources["styles"]:
        style = "dl-" + frame["id"]
        scribus.createParagraphStyle(
            name=style,
            linespacingmode=0,
            linespacing=key[0],
            firstindent=key[1],
            gapbefore=0,
            gapafter=0,
            alignment=1 if key[2] == "center" else 0,
        )
        resources["styles"][key] = style
    style = resources["styles"][key]
    scribus.setParagraphStyle(style, name)
    if frame["runs"]:
        first = frame["runs"][0]
        base_font = resolved[(page["pdf_page"], frame["id"], first["start"])]
        base_size = first["size"]
        scribus.setFont(base_font, name)
        scribus.setFontSize(base_size, name)
    for run in frame["runs"]:
        scribus.selectText(run["start"], run["length"], name)
        # The whole frame already has the base font and size. Only override
        # differences; compare against that base, not the preceding run.
        font = resolved[(page["pdf_page"], frame["id"], run["start"])]
        if font != base_font:
            scribus.setFont(font, name)
        if run["size"] != base_size:
            scribus.setFontSize(run["size"], name)
        color = run["color"]
        color_name = "dl-color-" + str(color)
        if color not in resources["colors"]:
            scribus.defineColorRGB(color_name, (color >> 16) & 255, (color >> 8) & 255, color & 255)
            resources["colors"].add(color)
        scribus.setTextColor(color_name, name)
    scribus.selectText(0, 0, name)
    return bool(scribus.textOverflows(name))


def import_plan(scribus, plan_file):
    """Preflight fonts/assets, then create a new document; preserve existing documents."""
    plan_file = Path(plan_file)
    root = plan_file.parent
    output = root / "layout.sla"
    report = root / "export-report.json"
    readable = root / "export-report.md"
    if any(path.exists() for path in (output, report, readable)):
        raise FileExistsError("Export outputs already exist; use a fresh preparation directory")
    plan = json.loads(plan_file.read_text(encoding="utf-8"))
    if (
        plan.get("schema_version") != 1
        or plan.get("kind") != "scribus_layout_plan"
        or not plan.get("pages")
    ):
        raise ValueError("Unsupported or empty Scribus plan")
    resolved, font_log = _resolve_fonts(scribus, plan)
    assets = {}
    for page in plan["pages"]:
        for graphic in page["graphics"]:
            assets[graphic["file"]] = _asset(root, graphic["file"], plan["assets"])
    width, height = plan["pages"][0]["size"]
    if not scribus.newDocument(
        (width, height),
        (0, 0, 0, 0),
        scribus.PORTRAIT if height >= width else scribus.LANDSCAPE,
        1,
        scribus.UNIT_POINTS,
        scribus.PAGE_1,
        0,
        len(plan["pages"]),
    ):
        raise RuntimeError("Scribus could not create a document")
    issues = list(plan["issues"])
    for layer in ("Images", "Vectors", "Text"):
        scribus.createLayer(layer)
        # Scribus assigns this flag to isEditable despite the API name.
        scribus.setLayerLocked(layer, True)
    overflow_count = 0
    for index, page in enumerate(plan["pages"], 1):
        scribus.gotoPage(index)
        for graphic in page["graphics"]:
            x0, y0, x1, y1 = graphic["bbox"]
            path = str(assets[graphic["file"]])
            if graphic["kind"] == "vector":
                scribus.setActiveLayer("Vectors")
                vx, vy = graphic.get("placement_origin", [x0, y0])
                scribus.placeSVG(path, vx, vy)
            else:
                scribus.setActiveLayer("Images")
                name = scribus.createImage(x0, y0, x1 - x0, y1 - y0, graphic["id"])
                scribus.loadImage(path, name)
                scribus.setScaleImageToFrame(True, False, name)
        scribus.setActiveLayer("Text")
        for frame in page["texts"]:
            if _draw_frame(scribus, page, frame, resolved):
                overflow_count += 1
                issues.append(
                    f"Page {page['pdf_page']}, {frame['id']}: text overflow; "
                    "adjust frame or typography."
                )
    # Scribus remains open for manual inspection even if publication fails.
    temporary = None
    try:
        with NamedTemporaryFile(dir=root, suffix=".sla", delete=False) as stream:
            temporary = Path(stream.name)
        scribus.saveDocAs(str(temporary))
        os.link(temporary, output)
    finally:
        if temporary is not None:
            temporary.unlink()
    data = {
        "schema_version": 1,
        "source": plan["source"],
        "font_choices": font_log,
        "issues": issues,
        "manual_review": "pending",
        "summary": {
            "overflow_frames": overflow_count,
            "font_replacements": len(
                {
                    (_base(item["original"]), item["scribus_name"])
                    for item in font_log
                    if item["kind"] == "replacement"
                }
            ),
        },
    }
    with report.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    with readable.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(
            "# Scribus export review\n\nManual review: pending.\n\n"
            + _summary_text(data["summary"])
            + "\n\n## Font choices\n\n"
        )
        for item in font_log:
            stream.write(
                f"- Page {item['page']}, {item['block']}: {item['original']} -> "
                f"{item['scribus_name']} ({item['kind']}); {item['reason']}\n"
            )
        stream.write("\n## Issues\n\n" + "\n".join("- " + issue for issue in issues) + "\n")
    scribus.closeDoc()
    scribus.openDoc(str(output))
    return output


def _summary_text(summary):
    return (
        f"Text frames with overflow: {summary['overflow_frames']}\n"
        f"Distinct font replacements: {summary['font_replacements']}"
    )


def main():
    try:
        # Provided by the embedded Scribus interpreter, not the project venv.
        import scribus  # pyright: ignore[reportMissingImports]
    except ImportError:
        print("Run inside Scribus: Script > Execute Script")
        return 1
    path = scribus.fileDialog("Choose doc-lingo plan.json", "JSON (*.json)")
    if not path:
        return 0
    try:
        result = import_plan(scribus, path)
        report = result.parent / "export-report.md"
        data = json.loads((result.parent / "export-report.json").read_text(encoding="utf-8"))
    except Exception as error:
        scribus.messageBox("Layout export failed", str(error))
        return 1
    scribus.messageBox(
        "Layout export complete - review required",
        str(result)
        + "\n\n"
        + _summary_text(data["summary"])
        + "\n\nReport: "
        + str(report)
        + "\nManual review remains required, even when no overflow is detected.",
    )
    return 0


if __name__ == "__main__":
    main()
