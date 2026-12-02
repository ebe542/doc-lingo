"""Copy selected physical pages from an existing book package for isolated import."""

import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.import_scribus_layout import _asset


def prepare_trial(source, destination, pages, *, font_session=None):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if destination.exists():
        raise FileExistsError(destination)
    plan = json.loads((source / ".internal/book-plan.json").read_text(encoding="utf-8"))
    if plan.get("kind") != "scribus_book_plan" or plan.get("schema_version") != 1:
        raise ValueError("Unsupported book package")
    selected = [p for p in plan["pages"] if p["pdf_page"] in set(pages)]
    if not selected or {p["pdf_page"] for p in selected} != set(pages):
        raise ValueError("Select physical PDF pages present in the source package")
    assets = {"assets/source.pdf"}
    for page in selected:
        assets.update(g["file"] for g in page["graphics"])
        assets.update(g["vector_source"] for g in page["graphics"] if "vector_source" in g)
        if page["fallback"] in plan["assets"]:
            assets.add(page["fallback"])
    if any(Path(name).is_absolute() or ".." in Path(name).parts for name in assets):
        raise ValueError("Asset path must remain inside the trial package")
    # Verify before publication; never copy the aborted import's outputs or diagnostics.
    verified = {name: _asset(source, name, plan["assets"]) for name in sorted(assets)}
    if font_session:
        from doc_lingo.pdf_layout.font_acquisition import load_session
        from doc_lingo.pdf_layout.font_automatic import automatic_fonts

        state = load_session(font_session, verified["assets/source.pdf"])
        plan["automatic_fonts"] = automatic_fonts(state)
    with TemporaryDirectory(prefix=".book-trial-", dir=destination.parent) as temporary:
        root = Path(temporary) / "trial"
        (root / ".internal").mkdir(parents=True)
        for name, path in verified.items():
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
        plan["pages"] = selected
        plan["assets"] = {name: plan["assets"][name] for name in verified}
        (root / ".internal/book-plan.json").write_text(
            json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n"
        )
        (root / "Notes.md").write_text(
            "# Isolated book import trial\n\nPhysical PDF pages: "
            + ", ".join(str(p["pdf_page"]) for p in selected)
            + ".\n\nOnly selected pages will appear in the SLA. "
            "Original physical page numbers remain in reports. "
            "Preparation and original assets are unchanged.\n",
            encoding="utf-8",
            newline="\n",
        )
        (root / "Text-blocks.md").write_text(
            "# Trial text frames\n\n"
            "Grouped text from the existing import plan; not a new extraction.\n\n"
            + "\n\n".join(
                f"## PDF page {page['pdf_page']}, block {frame['id']}\n\n"
                + "\n".join("    " + line for line in frame["text"].splitlines())
                for page in selected
                for frame in page["texts"]
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
        root.rename(destination)
    return destination


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--pages", type=int, nargs="+", required=True)
    parser.add_argument(
        "--font-session",
        type=Path,
        help="Recompute automatic ranking from the saved font inventory",
    )
    args = parser.parse_args(argv)
    result = prepare_trial(args.source, args.output, args.pages, font_session=args.font_session)
    print(f"Book trial prepared: {result}")
    print("Run scripts/import_pdf_book.py inside Scribus and select this folder.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
