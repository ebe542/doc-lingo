# Experimental PDF book reconstruction

## Scope

Reconstruction creates an inspectable book package from a PDF. It reuses the
existing extraction and page-local grouping, then validates the resulting package
before publishing it. It does not translate, perform OCR, infer chapter hierarchy,
or render a new PDF. Scribus is not used.

The adapter assigns provisional `paragraph` and `heading` roles using local
geometric hints. Other blocks retain `unknown` and a reason. Successful validation
establishes data consistency, not correct semantics or verified reading order.

## Run from the repository root

Use the active development environment with the optional PDF dependencies. If
these are not installed yet:

```bash
python -m pip install -e ".[pdf]"
```

Process a complete PDF:

```bash
python -m scripts.reconstruct_pdf_book \
  "local-data/input.pdf" \
  --language en \
  --output "local-data/book-reconstruction-01"
```

For a repeatable trial, select an inclusive physical page range:

```bash
python -m scripts.reconstruct_pdf_book \
  "local-data/input.pdf" \
  --language en \
  --page-from 2 \
  --page-to 5 \
  --output "local-data/book-reconstruction-02"
```

Replace `local-data/input.pdf` with your own input file. Both range arguments must
be supplied together. Pages start at 1; the upper bound is included. The range
must lie within the PDF. Without these options the whole document is processed.
The original PDF is unchanged, and selected pages retain their original numbers.
The output parent directory must exist; the output directory must not exist.

The command prints a start message and, on success, the manifest and report paths.
It does not currently display a per-page progress bar. No model, GPU, font download
or font installation is involved.

## Files

```text
book.json
content.json
fonts.json
layout.json
Fonts.md
Text-blocks.md
Notes.md
evidence/
  extraction/
    manifest.json
    pages/
    assets/images/
    assets/graphics/
    fonts/                 # empty: embedded font export is disabled
  grouping/
    manifest.json
    page-0001.json          # filenames retain physical page numbers
```

Keep the package together. Relative references bind its files; do not copy only
the top-level JSON files and discard the evidence directory.

| File | Responsibility |
| --- | --- |
| `book.json` | Book ID, source filename/hash/total page count, language, file references and optional page selection. |
| `content.json` | Ordered blocks with IDs, text where available, provisional roles and source/layout references. |
| `fonts.json` | Original font resource names and reported embedding/subset status. Unknown names, family and style may be null. |
| `layout.json` | Physical pages, unrotated source geometry and text runs referring to fonts. |
| `evidence/` | Unmodified outputs of the extraction and grouping stages, including image and vector evidence. |

`source.page_count` always describes the original PDF. When a selection is used,
`selected_pages` lists the physical pages represented by the package. Layout and
extraction page sets must match that explicit selection. Without it, layout data
must contain all source pages. The loader also accepts older evidence attachments
that cover only a subset when no explicit selection was declared; this is not a
claim that those attachments prove complete reconstruction.

Book schemas use version `"1.0"`; existing extraction and grouping documents use
their separate integer version `1`. The contracts remain experimental and
unreleased. The current schema additions permit optional evidence/page selection
and null source font names or heading levels; they do not introduce a migration
system. A heading must include `level`, but `null` explicitly means that its
hierarchy level has not been determined.

## Readable reports

Start with `Text-blocks.md`. It lists block IDs, physical PDF pages, type, the
reason for unknown roles, heading levels where applicable and literal text.
An undetermined heading level is displayed as `unknown`. Text is fenced so Markdown-like source text is not interpreted
as markup. Control characters are displayed as `[U+XXXX]`; this affects only the
report, not the stored source text. These labels expose extraction problems and
do not recover missing characters. Blocks without a layout association show
`not assigned`; blocks without text are explicitly identified.

`Fonts.md` lists required source resource names, IDs and embedding/subset status.
Unnamed resources appear as `Unknown font name`. The workflow does not acquire,
install or substitute fonts, and it does not infer a family/style from a base name.
Text-run font references retain the extractor's name-matching uncertainty; raw
candidate and matching information remains in the evidence.

`Notes.md` explains reconstruction limitations. These reports are for inspection.
Editing them does not update the book package and is not a translation-review
import operation.

## Validation and integrity boundaries

JSON Schema validates the four book documents. Additional checks reject duplicate
IDs, invalid geometry, missing layout/font references and inconsistent page sets.
The loader rejects duplicate JSON keys, invalid UTF-8, invalid JSON syntax and
unsupported file paths. References must stay within their package directory;
references inside evidence manifests are relative to that manifest's directory.

Declared evidence manifest hashes are checked against exact bytes. Extraction
source hash and total page count must agree with the book manifest. Extraction
page numbers and IDs are checked. When grouping is present, its manifest must
reference the exact extraction manifest, cover the same page set and retain the
expected extracted page IDs and byte hashes. Line-ending changes affect hashes.

The original PDF is not opened by `load_book`, so its current bytes are not
verified. Images and vector assets are not recursively integrity-checked. Without
grouping there are no recorded extraction-page hashes in this format. Semantic
correctness and all source-object references are not comprehensively validated by
the loader. The adapter does check that every text fragment belongs to exactly
one derived group before publishing.

Extraction and grouping occur inside a temporary staging directory. The final
package is published only after validation and report generation. Ordinary
failures clean up staging; an existing destination is not overwritten.

## Grouping and source fidelity

Grouping revision `conservative-lines-v4` allows right-edge variation up to the
larger of twice the adjacent font size or 10 percent of candidate text width.
Other spacing, indentation, list and engine-boundary checks remain in place.
This heuristic reduces fragmentation of long lines, but does not prove paragraph
boundaries. See [PDF layout evidence](pdf-layout.md) for the grouping rules.

Text groups preserve the grouping output, including line breaks and hyphenation.
Source geometry uses unrotated page coordinates; page dimensions use the CropBox
width and height rather than the rotated display rectangle. No new layout is
calculated. IDs are reproducible for a given extraction and grouping algorithm;
regrouping may change IDs. They are not yet durable translation-job identities.

Blocks follow page order and the grouping's provisional within-page order.
Non-text objects follow text groups on each page. Images have unknown content
blocks; vector drawings remain in evidence without semantic blocks. Tables,
figures, captions, formulas and reading order are not semantically reconstructed.

## Initial semantic classification

Classification runs after grouping and does not change text, geometry or source
references. It is intentionally limited to the following provisional rules:

- A paragraph requires a left-aligned multiline `paragraph_candidate` group with
  horizontal text lines, without recognized list markers or isolated fragments.
- A heading requires one or two horizontal text lines and a directly following
  paragraph candidate. Every heading line must be at least 1.2 times that body's
  median line font size. The bounding boxes must overlap horizontally; the gap
  must be nonnegative and no greater than three times the body font size.
- Heading numbering is interpreted only after the heading test succeeds. Leading
  decimal components such as `2`, `2.3` and `2.3.1` suggest levels 1, 2 and 3.
  An unnumbered or otherwise unsupported prefix leaves `level` null. Numbering
  alone never establishes the heading role.

These are heuristics, not semantic proof. Same-size headings, including bold-only
headings, are not recognized by the heading rule. Single-line text without the
required context remains unknown; multiline text may instead qualify as a paragraph.
Roman numerals, appendix lettering and chapter labels are not interpreted as levels.
Code, tables, captions and unusual lists can still receive incorrect roles. Image
bullets are retained as image evidence but are not yet associated with list items.
Document-wide typography, numbering consistency, recurring headers and footers,
and multicolumn reading order are not analyzed by these local rules.

## Next step: independently repeatable reconstruction

The current command executes extraction, grouping and classification in one run.
Although their evidence is stored separately, the book adapter does not yet expose
reconstruction from an existing extraction package as an independent operation.

The next architectural step is to separate two explicit phases:

1. Extract text fragments, image occurrences, vector evidence, font information
   and geometry once, retaining the extraction snapshot unchanged.
2. Reconstruct the book from that stored evidence in repeatable analysis passes.
   Document-wide patterns and local text/image relationships can then inform
   reading order, grouping and role assignment together.

Derived types may change, and blocks may merge or split as evidence improves.
Keep source references and record reconstruction revisions; do not overwrite raw
extraction or silently reuse old block identities after regrouping. Image-based
bullets require spatial and repeated-pattern evidence, not just small image size.
Stored vector paths are not automatically semantic figures or editable formulas.

Use a richer document with text, images and tables for subsequent manual trials,
alongside reproducible synthetic tests. Existing page-range options remain useful
for small comparisons. This phase separation is planned, not a new command that
is already available.

## Library

```python
from pathlib import Path

from doc_lingo.book import load_book
from doc_lingo.book.pdf_adapter import reconstruct_pdf

manifest = reconstruct_pdf(
    Path("local-data/input.pdf"),
    Path("local-data/book-reconstruction-03"),
    language="en",
    pages=tuple(range(2, 6)),
)
book = load_book(manifest.parent)
```

The library accepts explicit physical page numbers; the trial CLI intentionally
exposes an inclusive range. `BookData` contains mutable dictionaries; changes
require revalidation. `BookLoadError` reports loading/evidence failures and
`BookValidationError` reports book-contract failures.

## Verification

```bash
python -m scripts.check_milestone
```

Synthetic tests cover schemas, loading, source relationships, generated PDFs,
reports, grouping and page-range behavior without private books or network access.
Symlink tests may skip where the operating system does not allow creating links;
those cases are then not locally verified. Manual review must separately inspect
text completeness, source page numbers, grouping and reading order. One successful
sample does not establish support for arbitrary books.

The current classification has passed maintainer-run milestone checks. Manual
inspection confirmed paragraph labels; headings with the same typography as body
text remained unrecognized, as expected. This does not establish heading accuracy
on varied books. The next step is independently repeatable reconstruction from
stored evidence, followed by broader contextual analysis.
