"""Reconstruct a complete PDF or an inclusive physical page range."""

import argparse
import sys
from pathlib import Path

from doc_lingo.book.pdf_adapter import reconstruct_pdf


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--language",
        required=True,
        help="Source language, for example en",
    )
    parser.add_argument(
        "--page-from",
        type=int,
        help="First physical PDF page, starting at 1; requires --page-to",
    )
    parser.add_argument(
        "--page-to",
        type=int,
        help="Last physical PDF page, inclusive; requires --page-from",
    )
    args = parser.parse_args(argv)

    pages = None
    scope = "the complete PDF"

    if args.page_from is not None or args.page_to is not None:
        if args.page_from is None or args.page_to is None:
            parser.error("--page-from and --page-to must be supplied together")

        if args.page_from < 1 or args.page_to < args.page_from:
            parser.error("Expected 1 <= page-from <= page-to")

        pages = tuple(range(args.page_from, args.page_to + 1))
        scope = f"physical PDF pages {args.page_from} to {args.page_to}, inclusive"

    print(f"Reconstructing {args.source}; processing {scope}...", flush=True)

    try:
        manifest = reconstruct_pdf(
            args.source,
            args.output,
            language=args.language,
            pages=pages,
        )
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Book reconstruction failed: {error}", file=sys.stderr)
        return 1

    directory = manifest.parent
    print(f"Book reconstruction complete: {manifest}")
    print(f"Text blocks: {directory / 'Text-blocks.md'}")
    print(f"Required fonts: {directory / 'Fonts.md'}")
    print(f"Notes: {directory / 'Notes.md'}")
    print("Semantic classification and reading-order review remain pending.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
