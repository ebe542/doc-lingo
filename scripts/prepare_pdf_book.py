"""Prepare all PDF pages, readable reports and assets for Scribus."""

import argparse
import sys
from pathlib import Path

from doc_lingo.pdf_layout.book import prepare_book


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--font-map", type=Path)
    parser.add_argument("--font-session", type=Path, help="Phase 1 folder; rescan before layout")
    parser.add_argument("--no-install", action="store_true", help="Skip font installation prompt")
    parser.add_argument(
        "--pages", type=int, nargs="+", help="Re-extract only these physical PDF pages"
    )
    args = parser.parse_args(argv)
    last_width = 0

    def status(message):
        nonlocal last_width
        # Keep the current file visible without thousands of permanent log lines.
        if sys.stdout.isatty():
            print("\r" + message.ljust(last_width), end="", flush=True)
            last_width = len(message)
        else:
            print(message, flush=True)

    try:
        preferences = {}
        selections = {}
        automatic = {}
        if args.font_session:
            from doc_lingo.pdf_layout.font_acquisition import load_session, refresh_fonts
            from doc_lingo.pdf_layout.font_automatic import automatic_fonts
            from doc_lingo.pdf_layout.font_install import offer_installation
            from doc_lingo.pdf_layout.font_selection import validated_choices

            load_session(args.font_session, args.source)
            selections = validated_choices(args.font_session)
            fonts = refresh_fonts(
                args.font_session,
                alternatives=True,
                on_status=status,
                selected_names=selections,
            )
            if not args.no_install:
                offer_installation(fonts)
            automatic = automatic_fonts(fonts)
            preferences = {
                row["name"]: row["source"]["postscript_name"]
                for row in fonts["fonts"]
                if row.get("files") and row["source"].get("kind") == "replacement"
            }
        result = prepare_book(
            args.source,
            args.output,
            font_map=args.font_map,
            on_progress=lambda n, total: print(f"Preparing page {n}/{total}", flush=True),
            on_status=status,
            font_preferences=preferences,
            font_selections=selections,
            automatic_fonts=automatic,
            page_numbers=args.pages,
        )
    except KeyboardInterrupt:
        print("\nBook preparation cancelled.", file=sys.stderr)
        return 130
    except (OSError, ValueError, RuntimeError, ImportError) as error:
        print(f"\nBook preparation failed: {error}", file=sys.stderr)
        return 1
    if last_width:
        print()
    print(f"Book preparation complete: {result}")
    print("Readable reports: Fonts.md, Text-blocks.md, Notes.md")
    print("Next: run scripts/import_pdf_book.py inside Scribus and select this output folder.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
