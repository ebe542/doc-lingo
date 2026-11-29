"""Render a late book fallback using the project Python environment."""

import argparse
from pathlib import Path


def render(source, number, destination):
    import pymupdf

    with pymupdf.open(source) as pdf:
        pdf[number - 1].get_pixmap(matrix=pymupdf.Matrix(4, 4), alpha=False, annots=True).save(
            destination
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("page", type=int)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    render(args.source, args.page, args.destination)


if __name__ == "__main__":
    main()
