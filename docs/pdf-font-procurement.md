# Two-phase PDF font procurement

Font procurement and layout generation are separate, explicitly started steps.
The first step does not render pages or create an SLA. The second step creates
the existing book export package; Scribus then builds the editable document.

## Phase 1: inspect, acquire, decide

Run from the repository root in Git Bash, with the project environment active:

```bash
python -m scripts.prepare_pdf_fonts input.pdf --output book-fonts
```

The command reads PDF text-span names and font resource names, scans local fonts,
and downloads missing cuts supported by the acquisition catalog. It creates:

- `Fonts.md`: original names, physical PDF pages, availability, acquisition
  links and download failures. Resource-only entries can include unused fonts.
- `fonts/`: downloaded desktop font files with their license and provenance.
  Manually obtained font files can also be placed anywhere below this directory.
- `.internal/`: source fingerprint and resumable procurement state. These files
  are implementation data, not documents users need to edit.

The report separates exact local names, possible local matches, downloadable files
and unresolved acquisition needs. It includes a next action and compact physical
page ranges. Counts refer to PDF names, not distinct font faces. Existing local
fonts are not listed as requiring manual acquisition.

For possible matches, the analysis compares related local family/style names and
long span-name prefixes against resources on the same PDF page. Where supported,
embedded OpenType/TrueType name tables provide additional evidence. Embedded
subsets remain evidence only. Unreadable metadata is retained as an internal
diagnostic; it does not stop the remaining analysis. Candidate names, local files
and supporting resource/page references appear in the report. Different styles
remain explicit, and the limited Latin character probe is not full text coverage.
Phase 1 reports candidates without selecting or installing them. Phase 2 uses a
provisional automatic ordering and records its actual choices in the layout report.
Strong local family/style or resource candidates avoid unnecessary catalog downloads.

Candidate lookup ignores spaces, underscores, hyphens and commas in names and
recognizes style suffixes, including Medium inside a family display name. An
explicit Courier Std / Courier Standard alias supports family discovery without
merging Courier, Courier New or other editions. Demi, Medium, Regular, italic and
condensed cuts remain distinct. A candidate is not proof of the original font's
identity or metrics; exact PostScript-name checks and export mappings remain unchanged.

Older sessions are analyzed once more on the next phase-1 run to add this evidence.
Their PDF fingerprint is verified first, and downloaded files are retained. Later
runs reuse the updated analysis. Phase 2 alone does not upgrade old font evidence;
rerun phase 1 first if the session predates this report format.

At the end, the command lists files proposed for installation and asks for
confirmation. Empty input, EOF or a negative answer performs no installation.
Use `--no-install` to skip the prompt. The application installs for the current
Windows account and does not replace an existing registration pointing to a
different file. Restart Scribus after installation.

If account policy prevents installation, the report identifies the file. Open
it in Windows, or use **Install for all users** from its context menu. Windows
handles any administrator credentials; doc-lingo never asks for a password.
Automatic system-wide installation/elevation is not implemented. On other
operating systems, install the files through the system's font manager.

Inspect `Fonts.md`, obtain missing commercial fonts if desired, and install them
or place their desktop files under `fonts/`. Nothing starts phase 2 automatically.
Rerun the same command to resume: the PDF fingerprint must match; downloaded
files and licenses are checksum-verified, and existing analysis is reused.
Failed downloads are retried. `--font-dir DIRECTORY` adds a local search location;
finding a font file there is not proof that Scribus has registered it.

## Initial source catalog

Automatic downloads currently cover static cuts of
[Libre Franklin](https://github.com/impallari/Libre-Franklin/tree/master/fonts/TTF)
and [Libre Baskerville](https://github.com/impallari/Libre-Baskerville/tree/master/fonts/ttf)
from their maintainers' repositories, including the upstream Open Font License.
Only required cuts are requested. The catalog does not search arbitrary download
sites or purchase fonts. Unknown families and unsupported cuts remain visible
in the report; they are not described as unobtainable.

The first phase acquires name-matching fonts only. In phase 2, the catalog can
propose Libre Franklin for missing Franklin Gothic cuts and Libre Baskerville
for missing New Baskerville cuts. These are layout candidates, not verified
metric equivalents. Condensed and symbol fonts are not equated with ordinary
text fonts by this catalog. Other names continue to use the existing reported
Scribus fallback policy when no original or explicit mapping is available.

The catalog is in `src/doc_lingo/pdf_layout/font_sources.py`. New entries need
verified desktop file paths, a license source and explicit supported cuts.
Downloaded bytes are recorded with SHA-256 hashes; upstream URLs may change.
Embedded PDF subsets are not installed as complete desktop fonts.

## Phase 2: refresh and build the layout

**No manual font selection is required before generating the first layout.**
Start phase 2 using the preparation command below, inspect the resulting SLA and
then correct only fonts that look wrong. Automatic decisions prefer original fonts,
then verified available candidates ordered by PDF resource evidence, matching
family/style names, catalog alternatives and related families with different styles.
Within those groups, slant, width and weight differences and the limited character
probe affect ordering. Equal ranks receive a deterministic provisional choice and
an explicit ambiguity note. Text widths and full document glyph coverage are not
measured yet; name/metadata matches are not proof of identical appearance.

A local font whose declared family contradicts the inferred PDF family is ranked
below consistent family matches, even when another internal name matches. In book
import, multiple PDF resources with the same normalized name can use a unique
available PostScript-name match while retaining the resource-identity warning.
Different resource names are not merged by this rule.

To recompute automatic ordering for a small trial from the saved inventory, without
another PDF extraction or download:

```bash
python -m scripts.prepare_pdf_book_trial book-export \
  --pages 1 2 --font-session book-fonts --output book-font-trial
```

The session must match the package's source PDF. This refreshes only automatic
ranking; existing explicit mappings and manual selections in the package remain.
Rerun phase 1 first if the local font inventory has changed.

Scribus checks candidate files against their recorded hashes. Unavailable automatic
candidates are skipped; if none can be used, the existing reported fallback applies.
Actual selections, reasons and uncertainty appear in the exported `Fonts.md`.

For an **optional correction after visual review**, use:

```bash
python -m scripts.select_pdf_fonts book-fonts
```

For each PDF name with candidates, the console shows numbered local fonts, their
styles, files and supporting reasons. Enter a number to choose a font, Enter to
keep the existing choice (or leave it open), `0` to clear a choice, or `q` to finish.
Each deliberate decision is saved. EOF does not choose a font. Rerun the command
to revise choices. `Font-selections.md` lists selected and still-open names;
source-bound file hashes and face indexes are stored internally.

Selections are explicit layout replacements, including same-style name variants;
they do not claim that the selected font is identical to the PDF original. Review
different weights, italic cuts and symbol character mappings before choosing.
Phase 2 verifies selected source files and avoids downloading catalog alternatives
for those PDF names. Install selected fonts if necessary and restart Scribus.
The importer requires a unique available PostScript name with the selected file's
checksum. Missing, changed or ambiguous selections stop preflight with an actionable
message rather than silently substituting a font. Existing `--font-map` choices
have precedence over session selections. These strict checks apply only to deliberate
manual overrides; automatic choices remain provisional and do not require confirmation.
Changing a mapping currently requires preparing/importing a fresh book package;
existing SLA files are not patched in place.

When ready, start this command explicitly with a **new** layout destination:

```bash
python -m scripts.prepare_pdf_book input.pdf \
  --font-session book-fonts \
  --output book-export
```

The command verifies that the session belongs to this PDF, rescans local fonts,
tries catalog alternatives for remaining gaps, and offers installation of newly
available files. Add `--no-install` to suppress that prompt, or `--font-map`
to use an explicit Scribus mapping as before. Phase 2 still performs the full
layout extraction: phase 1 retains font evidence, not page geometry.

Restart Scribus if fonts were installed. From Git Bash:

```bash
"/c/Program Files/Scribus 1.6.7/Scribus.exe" \
  --python-script "$(pwd -W)/scripts/import_pdf_book.py"
```

Select `book-export`. The importer checks the fonts Scribus actually exposes.
Explicit mappings retain their existing precedence. Without an explicit mapping,
a unique original PostScript name wins; otherwise the first verified available
automatic candidate is used, followed by catalog preferences and the reported fallback.
Downloading a font alone never claims it is usable in Scribus.

`Book.sla`, `Fonts.md` and the other book reports describe the final result.
Keep the font session alongside the book package for downloaded files/licenses;
installed commercial fonts are not automatically copied for redistribution.
The SLA itself does not bundle fonts. Original frames remain unchanged; wrapping,
glyph coverage and overflows still need visual review. Font metrics comparison,
broader source coverage and translation are subsequent work.

## Verification

```bash
python -m scripts.check_milestone
```

Synthetic tests cover acquisition, resume, changed files, download failures,
confirmation, installation failure handling and fresh Scribus font selection.
They neither download real fonts nor modify the machine's font registrations.
A real Windows installation and Scribus visual review remain manual checks.
