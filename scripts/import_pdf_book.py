"""Run in Scribus (Python 3.8): import a prepared book, with page fallbacks."""

import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile


@contextmanager
def _timed(root, label):
    """Flush before calling Scribus so an interrupted operation remains identifiable."""
    started = time.perf_counter()
    with (root / "Import-timings.md").open("a", encoding="utf-8", newline="\n") as report:
        report.write(f"- Started: {label}\n")
        report.flush()
        try:
            yield
        except BaseException:
            report.write(f"- Failed: {label}; {time.perf_counter() - started:.3f} seconds\n")
            raise
        else:
            report.write(f"- Completed: {label}; {time.perf_counter() - started:.3f} seconds\n")


class _TextTiming:
    """Measure native text API calls without changing their arguments or results."""

    def __init__(self, api):
        self.api = api
        self.durations = {}

    def __getattr__(self, name):
        value = getattr(self.api, name)
        if not callable(value):
            return value

        def call(*args, **kwargs):
            started = time.perf_counter()
            try:
                return value(*args, **kwargs)
            finally:
                self.durations[name] = self.durations.get(name, 0) + time.perf_counter() - started

        return call

    def record(self, root, page, block):
        with (root / "Text-timings.md").open("a", encoding="utf-8", newline="\n") as report:
            report.write(f"\n## PDF page {page}, block {block}\n\n")
            for name, duration in sorted(self.durations.items(), key=lambda item: -item[1]):
                report.write(f"- {name}: {duration:.6f} seconds\n")
        self.durations.clear()


class GraphicImportError(RuntimeError):
    """Stop after the first failed graphic instead of repeating native dialogs."""


def _late_fallback(root, page):
    project = Path(__file__).resolve().parent.parent
    python = project / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        raise RuntimeError("Late page rendering requires the project's .venv Python with PyMuPDF.")
    target = root / ".internal" / f"fallback-{page['pdf_page']:04d}.png"
    print(f"Rendering original PDF page {page['pdf_page']} on demand...", flush=True)
    # Scribus embeds its own Python; do not inherit its Python home/search path.
    try:
        subprocess.run(
            [
                str(python),
                "-I",
                str(project / "scripts/render_pdf_book_page.py"),
                str(root / "assets/source.pdf"),
                str(page["pdf_page"]),
                str(target),
            ],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or error.stdout or "No renderer diagnostic available.").strip()
        diagnostic = root / ".internal" / f"render-error-{page['pdf_page']:04d}.txt"
        diagnostic.write_text(detail + "\n", encoding="utf-8")
        message = f"Could not render PDF page {page['pdf_page']} (exit {error.returncode})."
        with (root / "Notes.md").open("a", encoding="utf-8", newline="\n") as report:
            report.write("\n## Page rendering failed\n\n" + message + "\n\n")
            report.write("Renderer diagnostic: " + detail + "\n")
        raise RuntimeError(message + "\n" + detail + "\nDiagnostic: " + str(diagnostic)) from error
    return target


def _import_graphic(scribus, root, page, graphic, path):
    message = f"PDF page {page['pdf_page']}: {graphic['file']}"
    (root / ".internal/current-import.txt").write_text(message + "\n", encoding="utf-8")
    print("Importing " + message, flush=True)
    try:
        x0, y0, x1, y1 = graphic["bbox"]
        if graphic["kind"] == "vector":
            scribus.setActiveLayer("Vectors")
            before = {row[0] for row in scribus.getPageItems()}
            scribus.placeSVG(path, *graphic["placement_origin"])
            if not ({row[0] for row in scribus.getPageItems()} - before):
                raise RuntimeError("SVG import created no objects")
        else:
            scribus.setActiveLayer(
                "List symbols" if graphic.get("role") == "list_marker" else "Images"
            )
            name = scribus.createImage(x0, y0, x1 - x0, y1 - y0, graphic["id"])
            scribus.loadImage(path, name)
            scribus.setScaleImageToFrame(True, False, name)
    except Exception as error:
        detail = message + "\n" + str(error)
        with (root / "Notes.md").open("a", encoding="utf-8", newline="\n") as report:
            report.write("\n## Import stopped\n\n" + detail + "\nNo completed SLA was published.\n")
        raise GraphicImportError(detail) from error


def import_book(scribus, directory):
    # Scribus executes a file rather than a package; make our sibling helper available.
    scripts_dir = str(Path(__file__).resolve().parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from import_scribus_layout import _asset, _draw_frame, _resolve_fonts

    root = Path(directory).resolve()
    internal = root / ".internal"
    output = root / "Book.sla"
    if output.exists() or (internal / "book-import.json").exists():
        raise FileExistsError("Book already imported; prepare a fresh output folder")
    plan = json.loads((internal / "book-plan.json").read_text(encoding="utf-8"))
    if (
        plan.get("kind") != "scribus_book_plan"
        or plan.get("schema_version") != 1
        or not plan.get("pages")
    ):
        raise ValueError("Unsupported or empty book package")
    # Preflight every asset before opening a document. Missing evidence is not a layout fallback.
    for name in plan["assets"]:
        _asset(root, name, plan["assets"])
    decisions, font_log = [], []
    for page in plan["pages"]:
        reason, resolved, log = page["reason"], {}, []
        if reason is None:
            resolved, log = _resolve_fonts(scribus, {**plan, "pages": [page]}, allow_fallback=True)
        font_log.extend(log)
        decisions.append({"page": page, "reason": reason, "resolved": resolved})
    # The installed API does not expose per-page resizing. Preserve scale on a common canvas.
    width = max(p["size"][0] for p in plan["pages"])
    height = max(p["size"][1] for p in plan["pages"])
    if not scribus.newDocument(
        (width, height),
        (0, 0, 0, 0),
        scribus.PORTRAIT if height >= width else scribus.LANDSCAPE,
        1,
        scribus.UNIT_POINTS,
        scribus.PAGE_1,
        0,
        len(decisions),
    ):
        raise RuntimeError("Scribus could not create the book")
    for layer in ("Original pages", "Images", "Vectors", "List symbols", "Editable text"):
        scribus.createLayer(layer)
        # Scribus assigns this flag to isEditable despite the API name.
        scribus.setLayerLocked(layer, True)
    outcomes, issues = [], []
    resources = {"styles": {}, "colors": set()}
    text_api = _TextTiming(scribus)
    for index, decision in enumerate(decisions, 1):
        page, reason = decision["page"], decision["reason"]
        scribus.gotoPage(index)
        if page["size"] != [width, height]:
            issues.append(
                f"PDF page {page['pdf_page']}: original size retained at top left of a larger "
                "canvas; additional blank margin was added."
            )
        if reason is None:
            issues.extend(
                f"PDF page {page['pdf_page']}: {warning}" for warning in page.get("warnings", [])
            )
            for graphic in page.get("graphics", []):
                if graphic.get("warning"):
                    issues.append(
                        f"PDF page {page['pdf_page']}, {graphic['id']}: {graphic['warning']}"
                    )
                raster = graphic.get("rasterization")
                if raster:
                    issues.append(
                        f"PDF page {page['pdf_page']}: {raster['reason']} "
                        f"({raster['elements']} SVG elements, {raster['dpi']} dpi). "
                        "Text remains separate; vector detail retained in "
                        + graphic["vector_source"]
                        + "."
                    )
        overflow = 0
        if reason is None:
            scribus.setActiveLayer("Editable text")
            before = {row[0] for row in scribus.getPageItems()}
            try:
                for graphic in page.get("graphics", []):
                    path = str(_asset(root, graphic["file"], plan["assets"]))
                    with _timed(root, f"PDF page {page['pdf_page']}, graphic {graphic['file']}"):
                        _import_graphic(scribus, root, page, graphic, path)
                scribus.setActiveLayer("Editable text")
                for frame in page["texts"]:
                    with _timed(root, f"PDF page {page['pdf_page']}, text block {frame['id']}"):
                        try:
                            overflow += int(
                                _draw_frame(text_api, page, frame, decision["resolved"], resources)
                            )
                        finally:
                            text_api.record(root, page["pdf_page"], frame["id"])
            except GraphicImportError:
                raise
            except Exception:
                reason = "Object reconstruction failed; original page retained."
            if overflow:
                issues.append(
                    f"PDF page {page['pdf_page']}: {overflow} text frame(s) overflow; "
                    "text remains editable. Adjust frames manually."
                )
            if reason:
                # Remove all attempted objects before inserting the original, avoiding duplication.
                for row in scribus.getPageItems():
                    if row[0] not in before:
                        scribus.deleteObject(row[0])
        if reason:
            scribus.setActiveLayer("Original pages")
            w, h = page["size"]
            name = scribus.createImage(0, 0, w, h, f"original-page-{index}")
            fallback = (
                _asset(root, page["fallback"], plan["assets"])
                if page["fallback"] in plan["assets"]
                else _late_fallback(root, page)
            )
            scribus.loadImage(str(fallback), name)
            scribus.setScaleImageToFrame(True, False, name)
        outcomes.append(
            {
                "pdf_page": page["pdf_page"],
                "fallback": bool(reason),
                "reason": reason,
                "overflow_frames": overflow,
            }
        )
        print(f"Imported page {index}/{len(decisions)}")
    temporary = None
    try:
        with NamedTemporaryFile(dir=root, suffix=".sla", delete=False) as stream:
            temporary = Path(stream.name)
        scribus.setActiveLayer("Editable text")
        with _timed(root, "Save SLA"):
            scribus.saveDocAs(str(temporary))
        os.link(temporary, output)
    finally:
        if temporary is not None:
            temporary.unlink()
    fallback_pages = {row["pdf_page"] for row in outcomes if row["fallback"]}
    with (root / "Fonts.md").open("w", encoding="utf-8", newline="\n") as report:
        report.write("# Font overview\n\n## Original PDF fonts\n\n")
        available = {row[2].casefold() for row in scribus.getXFontNames()}
        for font in plan["fonts"]:
            status = (
                "name available in Scribus"
                if font["base_name"].casefold() in available
                else "no exact installed name found"
            )
            report.write(f"- {font['pdf_name']}: {status}.\n")
        report.write("\n## Applied fonts\n\n")
        for item in font_log:
            if item["page"] not in fallback_pages:
                report.write(
                    f"- PDF page {item['page']}, block {item['block']}: {item['original']} → "
                    f"{item['scribus_name']} ({item['kind']}); {item['reason']}\n"
                )
        report.write(
            "\nOriginal-page images use the PDF's rendered fonts and require no installation.\n"
        )
    with (root / "Notes.md").open("w", encoding="utf-8", newline="\n") as report:
        report.write(
            f"# Book export notes\n\nSLA created. Visual review pending.\n\n"
            f"Pages: {len(outcomes)}; original-page images: {len(fallback_pages)}; "
            f"editable pages: {len(outcomes) - len(fallback_pages)}.\n\n"
            "Original-page images are 288 dpi and not editable text. "
            "Original vector detail and PDF features remain in assets/source.pdf. "
            "Interactive behavior is not recreated in the SLA.\n\n"
        )
        for item in outcomes:
            report.write(
                f"- PDF page {item['pdf_page']}: "
                + (item["reason"] or "Editable text; compare line wrapping with the source.")
                + "\n"
            )
        replacements = [
            item
            for item in font_log
            if item["kind"] == "automatic_replacement" and item["page"] not in fallback_pages
        ]
        report.write(
            f"\nAutomatic font replacements: {len(replacements)} block/font assignments. "
            "See Fonts.md for original names, replacements and affected blocks. "
            "Check glyphs and line wrapping; frame sizes were retained.\n"
        )
        report.write("\n" + "\n".join(issues) + "\n")
    with (internal / "book-import.json").open("x", encoding="utf-8", newline="\n") as stream:
        json.dump({"pages": outcomes, "font_choices": font_log, "issues": issues}, stream, indent=2)
    scribus.closeDoc()
    with _timed(root, "Open completed SLA"):
        scribus.openDoc(str(output))
    return output


def main():
    try:
        # Provided by the embedded Scribus interpreter, not the project venv.
        import scribus  # pyright: ignore[reportMissingImports]
    except ImportError:
        print("Run inside Scribus: Script > Execute Script")
        return 1
    directory = scribus.fileDialog("Choose prepared book folder", "", "", False, False, True)
    if not directory:
        return 0
    try:
        result = import_book(scribus, directory)
    except Exception as error:
        scribus.messageBox("Book import failed", str(error))
        return 1
    scribus.messageBox(
        "Book import complete - review required",
        str(result) + "\nRead Notes.md, Fonts.md and Text-blocks.md in the output folder.",
    )
    return 0


if __name__ == "__main__":
    main()
