"""Choose local font candidates before starting PDF layout preparation."""

import argparse
import sys
from pathlib import Path

from doc_lingo.pdf_layout.font_selection import select_fonts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", type=Path)
    args = parser.parse_args(argv)
    try:
        choices = select_fonts(args.session)
    except KeyboardInterrupt:
        print("Selection interrupted; earlier saved choices remain.", file=sys.stderr)
        return 130
    except (OSError, ValueError, KeyError, ImportError) as error:
        print(f"Font selection failed: {error}", file=sys.stderr)
        return 1
    print(f"Font selection saved: {len(choices)} choices. {args.session / 'Font-selections.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
