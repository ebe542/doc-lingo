# Complete PDF book export

The book workflow prepares every physical PDF page and exports a Scribus document
with readable font, text and layout reports. It does not translate the book.

## Prepare

For the two-phase acquisition workflow, start with
[PDF font procurement](pdf-font-procurement.md). Use `--font-session` below only
when you explicitly want to continue from font acquisition into layout preparation.

From Git Bash with the project environment active:

```bash
python -m scripts.prepare_pdf_book input.pdf --output book-export
```

The destination must be new and its parent must exist. Progress is printed for
every page. Optionally add `--font-map font-map.json` using the mapping format in
[Scribus export](scribus-export.md). Original fonts are preferred when no explicit
replacement is supplied. Without `--font-session`, this command does not install
or download fonts. With a font session it rescans fonts, attempts supported
alternatives and offers installation; `--no-install` suppresses the prompt.

Use `--pages 2 5` to re-extract only selected physical PDF pages with the current
layout rules. Physical page numbers remain in reports and the full source PDF
is retained. Unlike `prepare_pdf_book_trial`, this performs fresh extraction and
grouping; it is useful when testing changes to those rules on a small sample.

The derived layout omits synthetic list-prefix padding before the first visible
text. A separate control-only prefix is omitted only when the PDF character trace
at the same font/origin contains whitespace overlapping that text start. This
avoids exporting non-displayable control artifacts and allows aligned list
continuations to group normally. Raw extraction and original text reports remain
unchanged; omitted fragment IDs stay in internal diagnostics and layout warnings
summarize the correction. No arbitrary control-character deletion or general
paragraph merging is performed.

The same evidence check handles a control prefix embedded in a visible text span.
It compares horizontal character bounds as well as font and origin, so a real
letter painted at the same origin is retained. Only the derived prefix is removed;
text-run offsets and bounds are rebuilt from retained characters. Ambiguous traces
remain unchanged, and partial repairs are recorded separately from omitted spans.

The final page counter does not mean preparation has finished. Asset checksums,
plan/report writing and publication follow. These stages are displayed explicitly;
checksum progress includes the current filename and file count. Files are hashed
in 1 MiB chunks to avoid loading entire assets into memory. This still requires
reading all asset bytes and can take time on slow storage. Ctrl-C cancels with a
short message and exit code 130; temporary staging is cleaned on normal interruption.

## Create the SLA

In Scribus, choose **Script > Execute Script** and run
`scripts/import_pdf_book.py` from the repository. Select the prepared output
**folder** in the dialog; users do not need to open an internal JSON file.
The script shares helper code with `scripts/import_scribus_layout.py`, so keep
both scripts together. It uses Python 3.8-compatible standard-library code.

Alternatively, from the repository root in Git Bash (adjust the installed version):

```bash
"/c/Program Files/Scribus 1.6.7/Scribus.exe" \
  --python-script "$(pwd -W)/scripts/import_pdf_book.py"
```

Select the prepared folder in the dialog. Scribus remains a GUI application;
long native operations can temporarily make its window unresponsive.

The output folder contains:

| File or directory | Purpose |
| --- | --- |
| `Book.sla` | Scribus document, created by the import script |
| `Fonts.md` | Original font names, Scribus availability and applied replacements |
| `Text-blocks.md` | Physical page, PDF page label, block ID and unmodified extracted span text |
| `Notes.md` | Page preservation decisions, unresolved layout issues and review status |
| `Import-timings.md` | Started/completed graphics, text, save and reopen operations |
| `Text-timings.md` | Per-block timings for individual Scribus text API calls |
| `assets/` | Graphics, prepared fallback images and the unchanged source PDF |
| `.internal/` | Private extraction evidence, plans, diagnostics and machine-readable results |

Before Scribus import, font availability is explicitly pending. Import updates
the readable reports. Only replacements actually used on editable pages are listed
as applied. A fallback page does not require its fonts to be installed.

Text reports use the extractor's original text blocks and line boundaries, not
the grouping heuristics' rewritten strings. They do not remove hyphens, insert
guessed spaces or translate text. Code fences prevent Markdown interpretation.
Extraction itself can still have incorrect reading order or character mappings;
these reports are not semantic formula reconstruction. Missing extraction is
reported rather than represented as an empty successful transcription.

## Preservation policy

Full-page RGB fallback images at 288 dpi are generated only when needed.
Preparation renders known fallback pages; late text-creation failures are rendered
from the preserved source PDF using the project `.venv` Python and PyMuPDF.
Keep that environment and `scripts/render_pdf_book_page.py` available during import.
Vector paths are bundled into one SVG per page, preserving path order and unique
clipping references. Images and text remain separate objects.
A failed SVG import stops the book import instead of repeating dialogs across pages.
Read `Notes.md` for the affected page and asset; internal diagnostics record the
current import in `.internal/current-import.txt`. No completed SLA is published
after such a failure. A native Scribus warning may still precede the stop. Supported text,
inline font changes, isolated list markers, images and vector paths use the same
reconstruction primitives as the single-page experiment. Their presence alone
never triggers a page fallback. Images and vectors are placed on separate layers;
the current graphics-below-text ordering remains approximate and requires review.

Pages with unsupported rotation, annotations, complex drawing groups, dashed
paths or special rendering still use the original-page image. Missing fonts alone
do not trigger page images.
If text object reconstruction fails, all attempted objects on that page are removed
before inserting its original-page image. No reconstructed objects remain over
that fallback. Text overflow alone does **not** trigger fallback: text stays in
its editable frame and Notes.md identifies the page for manual correction.

An image preserves the rendered appearance, not editable mathematics, vector
resolution, spot colors, links, forms or interactive behavior. The unchanged
`assets/source.pdf` retains the original PDF data. Annotation appearances rendered
by the PDF engine are included. Manual source-to-output comparison remains required;
neither extraction nor synthetic API tests prove pixel-perfect fidelity.

Mixed page sizes currently use the maximum width and height as a common Scribus
canvas. Each original page remains at its original scale at the top left; smaller
pages acquire extra blank margins, reported in `Notes.md`. Exact mixed-size
SLA pages are not yet implemented. Original media/crop information remains in
internal evidence and the source PDF.

## Failures and resource use

Unreadable/encrypted source files, failure to render a page, disk errors and
missing/modified prepared assets are fatal. These are not silently bypassed.
Preparation stages the package and cleans its temporary directory on ordinary
failure. Existing output directories and existing SLA files are not overwritten.
An import failure can leave a newly created Scribus document open; if writing a
report fails after saving the SLA, the SLA may already exist. Use a fresh package
for a retry. Existing user documents are not closed by the importer.

PDF extraction, character evidence and required image assets consume time
and disk space. Images are processed one page at a time; the PDF snapshot and
prepared text plans remain in memory. Move or archive the **entire output folder**
with the SLA, including `assets/` and `.internal/`: late-rendered fallback images
in `.internal/` can be referenced by the SLA. The internal directory also contains
reproduction evidence; users can review the Markdown reports without opening it.

## Validation

```bash
python -m scripts.check_milestone
```

Synthetic tests cover full-page preparation, readable reports, exclusive fallback,
automatic font replacement, text creation failure, overflow and asset integrity. A complete book
import and visual checks of representative pages are separate user-run checks.

## Layer editing and missing fonts

The importer enables editing on its layers and saves the book with `Editable text`
active. Scribus 1.6.7's `setLayerLocked` implementation assigns its argument directly
to the layer's `isEditable` flag, contrary to its documented name: the importer
passes `True`. Verify layer editing in the real application after import; API mocks
alone cannot validate the resulting SLA.

Missing fonts do not turn pages into images. Explicit font mappings remain preferred;
otherwise a unique installed original PostScript name is used. If a mapping is
unavailable or invalid, or the original cannot be resolved, the book importer uses
an available standard face and records an automatic replacement. The preference
order is Noto Sans Regular, DejaVu Sans Book/Regular, Arial Regular, Liberation Sans
Regular, then Helvetica Regular. If none exists, it deterministically selects an
available face, preferring names containing Regular. This is a readability fallback,
not a guarantee of matching metrics, style or character coverage.

`Fonts.md` lists the original font, actual font, reason, physical page and block ID.
`Notes.md` summarizes automatic replacements. Review symbols, bold/italic styling
and line wrapping. Text and frame geometry are retained, including overflow for
manual correction. No fonts are installed or downloaded. If Scribus has no usable
font at all, import stops before creating the document with an actionable error.
The older single-layout experiment retains its strict font preflight.

## Investigating slow imports

Do not repeat a full book import to diagnose one slow page. Prepare a new trial
folder from an existing package, using physical PDF page numbers:

```bash
python -m scripts.prepare_pdf_book_trial book-export --pages 12 --output book-trial
```

Select `book-trial` in the Scribus importer. This copies only referenced assets
and the preserved source PDF; it does not extract or render the PDF again and
does not modify the original package. The trial SLA contains only selected pages;
reports retain their original physical page numbers. `Text-blocks.md` in a trial
lists grouped import text rather than repeating the complete extraction report.

`Import-timings.md` records the start and completion of each graphic, text frame,
save and reopen operation. Start records are flushed before Scribus is called,
so an interrupted native operation remains identifiable. Timing includes wrapper
work and is not proof of a particular native bottleneck. The synchronous Scribus
API can still block its window while a single operation runs.

## Complex vector layers

The book exporter keeps simple vector layers editable. A combined page SVG with
more than 1,000 XML elements (including clipping/groups) or more than 10,000 source
path commands is rendered as one transparent image instead. These initial limits
are heuristics, not measured performance guarantees. The decision currently applies
to the whole vector layer of a page; it does not identify individual illustrations.

Only the generated SVG is rendered, never a crop of the PDF page. Text frames and
other image objects remain separate, including where their bounds overlap vectors.
Original geometry and the existing layer order are retained. Rendering targets
288 dpi, reduced if necessary to approximately 64 million pixels. `Notes.md` records
the reason, element count and actual DPI. The original SVG and source PDF remain
available. Rasterized vector details are not individually editable in Scribus;
compare curves, clipping, transparency and sharpness in a real import.

Existing prepared packages keep their previous graphics policy. New preparation
is needed to apply these limits; selecting pages from an older package does not
regenerate its graphics.

### Text construction costs

The book importer reuses paragraph styles with exactly matching line spacing and
first-line indentation and alignment, and defines each text color once per document. It does not
round layout values or reuse resources across documents. `Text-timings.md` records
time spent in each Scribus text API function per block, including failing calls
that return to Python. These diagnostic measurements do not yet establish how
performance scales to a complete book.

The first run's font and size are applied once to the entire frame, including gaps
between extracted runs. Subsequent run operations override only values differing
from that frame base. Returning from bold or a different size to the base style
therefore needs no extra operation on an untouched range. Run colors remain
explicit. Mixed-font and mixed-size behavior is covered by a character-level fake;
real Scribus rendering still requires comparison.

### Uncertain PDF source fonts

Book preparation retains text even when an extracted font name cannot be uniquely
assigned to a PDF font resource. The run records its observed name, fragment ID
and candidate names without selecting an arbitrary resource. Explicit source-font
aliases still resolve the ambiguity when they identify exactly one candidate.
Otherwise the book importer uses an explicit replacement, if available, or its
reported automatic fallback. A matching installed name alone does not establish
that the original PDF font resource was identified. `Fonts.md` records this
uncertainty alongside the actual applied font, page and block. Raw extraction
files retain the original evidence. The strict single-layout experiment is unchanged.

### Links and overlapping text frames

PDF hyperlinks alone no longer cause a page image. Page text remains editable;
clickable destinations and link annotation borders are not recreated in Scribus.
The source PDF retains them, and both preparation and import notes report this
limitation. Visible annotations and form fields still require page preservation.

Overlapping text-block bounding boxes are a review warning, not a rejection.
Frame positions and sizes are retained; no merging, deduplication or movement is
performed. Notes identify the overlapping block IDs. Compare stacking, duplicate
source text and overflow visually. Other unsupported content can still require
a page image after these checks pass.

### Centered multiline labels

Grouping v3 can join consecutive horizontal lines across extraction block boundaries
when their centers align, font-name sets and sizes match, and line spacing is
consistent. Unequal line widths provide evidence for centering. List starts,
different font signatures, large gaps and separate column centers remain boundaries.
This is a geometric heuristic, not semantic identification of diagram regions.

Joined labels keep original line breaks and the union of their source bounds.
The import uses centered paragraph alignment with zero first-line indentation;
left-aligned paragraphs retain their existing behavior. No frame enlargement or
font shrinking occurs. Review diagram labels and neighboring headings visually.

### List symbols on background panels

A list-symbol crop may include a plain opaque rectangular background if the
rectangle fully encloses it with a small raster margin and was painted before
all text intersecting the crop. The source background remains in the vector layer;
the small symbol crop is placed on the `List symbols` layer above vectors and
below editable text. Notes identify these crops for inspection of seams and colors.
This is not transparent glyph extraction. Translucent, clipped, foreground or
partially intersecting shapes, and overlaps with other text/images, remain rejected.

### Raised-text classification

A raised-text flag alone does not require a page image when another nonempty,
non-raised text fragment in the same extraction block supports the same baseline
and size. The size tolerance is 8% of the flagged fragment's size; the baseline
tolerance is 20%. This geometric exception retains the original positions and
sizes and does not implement inline superscript positioning. It can accommodate
headings aligned with ordinary text beside larger chapter numbers.

Without such a peer, book preparation isolates every text fragment on the affected
extraction line into its own frame. Original fragment bounds, font sizes and text
are retained; neighboring fragments are separated too so the raised character's
space is not collapsed. This preserves editable visual placement, not linked inline
superscript semantics: moving or editing the surrounding text does not move the
raised frame automatically. Notes identify pages requiring baseline/overflow review.
The table remains a collection of text frames and graphics, not a native editable
Scribus table with semantic cells. Other unsupported content can still cause fallback.
Transparent text remains a separate rejection even for isolated raised fragments.
Synthetic checks cover the distinction; representative visual review is required
before treating the exception as verified for a document.
