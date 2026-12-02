"""Phase 1: inspect a PDF, acquire known fonts and offer installation."""

import argparse
import sys
from pathlib import Path

from doc_lingo.pdf_layout.font_acquisition import prepare_fonts
from doc_lingo.pdf_layout.font_install import offer_installation


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--font-dir",
        type=Path,
        action="append",
        help="Additional directory to scan alongside system fonts",
    )
    parser.add_argument("--no-install", action="store_true", help="Skip the installation prompt")
    args = parser.parse_args(argv)
    from doc_lingo.pdf_layout.fonts import system_font_dirs

    try:
        state = prepare_fonts(
            args.source,
            args.output,
            directories=system_font_dirs() + (args.font_dir or []),
            on_progress=lambda n, total: print(f"Inspecting fonts: page {n}/{total}", flush=True),
            on_status=lambda message: print(message, flush=True),
        )
        print(f"Font procurement complete: {args.output / 'Fonts.md'}")
        if not args.no_install:
            messages = offer_installation(state)
            if messages:
                with (args.output / "Fonts.md").open("a", encoding="utf-8", newline="\n") as out:
                    out.write("\n## Installation attempt\n\n" + "\n\n".join(messages) + "\n")
        print("Phase 1 finished. Obtain missing fonts, then start phase 2 explicitly.")
    except KeyboardInterrupt:
        print("Font procurement cancelled; rerun to resume.", file=sys.stderr)
        return 130
    except (OSError, ValueError, RuntimeError, ImportError) as error:
        print(f"Font procurement failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
