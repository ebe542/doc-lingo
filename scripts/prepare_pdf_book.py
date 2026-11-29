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
        result = prepare_book(
            args.source,
            args.output,
            font_map=args.font_map,
            on_progress=lambda n, total: print(f"Preparing page {n}/{total}", flush=True),
            on_status=status,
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
