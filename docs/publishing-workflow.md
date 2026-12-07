# Book publishing workflow

## Direction and implementation status

The goal is to translate technical books through an inspectable, language-independent
book model and produce a readable publication. Reconstructing every detail of the
original page is not the primary acceptance criterion. Content completeness,
translation quality, editable review, and usable output take priority.

This document defines the target architecture. Versioned book schemas, validation,
a PDF adapter, source-evidence checks, readable reports and an inclusive trial
page range are implemented; see the [current reconstruction guide](book-reconstruction.md).
Initial local paragraph/heading classification is also implemented. Independently
repeatable reconstruction from stored evidence, document-wide semantic analysis,
OCR, XLIFF exchange, translation memory and HTML/CSS publication remain planned. Existing TXT, Markdown and ODT translation
remains available separately.

Scribus work is paused while book reconstruction is developed. The maintainer
implements and runs tests from the assistant's instructions; the assistant
maintains documentation. Each section is reviewed together before proceeding.

## Pipeline

| Stage | Responsibility | Persistent result |
| --- | --- | --- |
| 1. Decompose PDF | Extract text, images, vector evidence and font information with PyMuPDF; use OCR selectively for missing or unusable text. | Immutable source evidence and separate assets. |
| 2. Reconstruct structure | Determine reading order, sections, paragraphs, lists, tables, figures and protected content. | Versioned semantic book JSON. |
| 3. Capture layout | Associate source fonts, sizes, colors, spacing and geometry with content. | Referenced source layout records and a readable inventory of required fonts. |
| 4. Translate and review | Translate logical units, reuse approved translations and exchange corrections. | Target-language text associated with stable unit IDs; optional XLIFF exchange. |
| 5. Compose target layout | Apply target styles, place assets and reflow translated content. | HTML/CSS publication and renderer inputs. |
| 6. Publish and inspect | Generate PDF; check completeness, fonts, page breaks and overflow, then visually review. | PDF and readable review reports. |

These are logical stages, not six mandatory passes over the PDF. Extraction can
capture text and layout together. Later stages consume stored evidence rather
than repeatedly extracting the source. Each stage must ultimately be independently restartable
and record its input revisions, options and output version. The current book
command still runs extraction through classification together. Its next step is
to reconstruct repeatedly from a saved extraction snapshot, considering text,
images and vector evidence together. Derived roles may be revised without
changing source evidence. See [the reconstruction plan](book-reconstruction.md#next-step-independently-repeatable-reconstruction).

## Data contract

Use JSON as the canonical internal representation, validated against a versioned
JSON Schema (Draft 2020-12). Do not maintain a second canonical XML representation.
XLIFF is an exchange adapter rather than the internal book model.

Separate four concerns:

1. **Source evidence:** original text fragments, coordinates, page numbers,
   extraction details and assets. Preserve it without rewriting it during grouping.
2. **Book semantics:** reading order, hierarchy and typed content with stable IDs.
3. **Translation:** source and target languages, source revision, proposed text,
   reviewed text and their relation to a translation unit.
4. **Presentation:** source appearance and independent target styles and layout rules.

The following describes the target model beyond the current four-document
contract. A book manifest should identify the schema version, book ID, source digest,
languages, ordered chapter files, asset index and layout index. Split large books
into chapter files using the same node definitions; chapter boundaries must not
change the data contract. A book without reliable chapters can initially use
ordered sections without inventing a hierarchy.

Initial semantic roles should cover sections, headings, paragraphs, lists and
list items, tables with rows and cells, figures and captions, code, math, and
unknown content. Heading level is explicit. Table cells can contain blocks;
merged cells require explicit spans. Inline text, emphasis, links and protected
objects have their own representation inside text-bearing blocks.

Every reconstructed node references its source evidence, including physical PDF
page and geometry where available. Printed page labels are separate from physical
page numbers. IDs are persisted, not regenerated from translated text or a new
page position. Corrections to grouping produce an explicit revision and invalidate
or remap affected translations rather than silently reusing them.

Store uncertain classifications and reading-order decisions explicitly. Unknown
content must remain represented, with a retained asset or source reference and a
review reason. A PDF does not necessarily contain reliable headings, table
structure or semantic mathematics. OCR and inferred structure must be distinguishable
from directly extracted evidence.

Source font references and geometry describe evidence, not hard constraints on the
translated publication. Font handling in the reconstruction workflow only records
requirements: original names, identifiable families and styles, embedding/subset
status, usage references and uncertainty. Generate a readable Fonts.md from this
inventory. Do not acquire, download, install or automatically substitute fonts.
Separate font files are not a required output. Existing procurement tools are not
part of this workflow.

### Validation

JSON Schema checks structure, required fields, types and allowed variants.
Additional semantic checks must enforce unique IDs, valid cross-file references,
asset existence, hierarchy and reading-order consistency, table spans and matching
source revisions for translations. Unknown schema versions must fail clearly;
changes require a documented migration instead of implicit reinterpretation.

Define the first executable schema and synthetic fixtures before adapting the
extractor to it. Avoid adding fields speculatively: each initial field must serve
the first complete publishing example. Namespaced extensions may be introduced
through an explicit schema policy, not arbitrary fields in individual chapters.

## Translation and review

Translate logical paragraphs and complete list items where possible, retaining
semantic role as context. Backend token limits remain the responsibility of the
existing translation/chunking layer. Protected code, formulas and asset references
must survive as identifiable objects; translation must not alter their content.

Keep the two user paths:

- Direct use: produce the translated publication and a concise readable report.
- Professional review: export original/proposal/correction blocks, accept corrected
  text and regenerate the publication from the reviewed content.

The review document remains plain text with stable block identification. Formatting
and structure stay in metadata; reviewers need not edit JSON or reconstruct layout.
XLIFF provides an additional exchange route for translation tools, not a mandatory
replacement for this review document.

XLIFF is a localization interchange format, not a translation memory. A separate
memory stores approved source/target pairs with language, context and provenance.
Exact reuse and fuzzy suggestions must be distinguished. Unreviewed generated text
must not silently become approved memory. A changed source invalidates stale review
imports and automatic exact reuse.

## Rendering strategy

Use HTML/CSS with Vivliostyle as the first publishing experiment. This tests one
open-source reflow path before introducing additional rendering engines. Treat
InDesign as an optional future adapter. Scribus is set aside for now. Do not make
SLA the canonical book representation. Rendering follows book reconstruction;
no renderer work belongs to the initial book-contract step.

The target document may have different line breaks and page counts. Preserve
meaningful hierarchy, figures, captions, references and table relationships rather
than forcing translated text into the original frames. Formula images or vector
fragments can be preserved initially; editable semantic formulas are a separate task.

## Delivery sequence and acceptance gates

### 1. Executable book contract

The initial manifest/content/font/layout contract and PDF adapter are implemented.
The full semantic fixture below is still a target, not a description of current
automatic classification. Create a minimal versioned schema, semantic validator and small synthetic book
fixture containing a heading, paragraph, list, figure with caption and table.
Verify round-trip persistence, stable references and clear rejection of invalid
input. Document the mapping from current extraction evidence without moving all
existing modules merely to match the planned architecture.

### 2. One complete publishing example

Adapt a representative short PDF section into the contract. Translate it through
the existing backend, export/import a plain-text correction, render HTML/CSS and
produce a PDF. Preserve unsupported objects as assets with a visible report.
Success means all source content is accounted for, corrections reach the final
PDF, assets remain present and text is readable. This is the first end-to-end gate,
not a claim of arbitrary-book support.

### 3. Translation exchange and reuse

Add XLIFF import/export and approved translation memory to the proven flow. Verify
round-trip IDs, protected objects, changed-source rejection and language/context
matching before enabling automatic reuse.

### 4. Broader book coverage

Evaluate a fixed, diverse corpus covering ordinary prose, technical illustrations,
tables, code and formulas. Add scanned material when OCR is introduced. Use public
or synthetic fixtures for reproducible automated checks and private books only for
additional local assessment. Scale to complete books after the short flow works.

Track content omissions, unresolved structural decisions, translation quality,
retained originals, font substitutions and overflow. Automated checks and visual
acceptance are separate evidence. Raster preservation is an explicit limitation,
not successful editable reconstruction.

## Working policy

Complete one meaningful vertical step at a time. Fix detail issues immediately
when they lose content, corrupt references, block the full workflow or materially
harm translation. Otherwise record them in the backlog and continue the complete
flow. Avoid optimizing a single private sample as the sole quality criterion.

Keep user-facing reports readable Markdown (or a rendered equivalent); JSON is
internal evidence. The preceding font commit is complete according to the
maintainer. Introduce this architectural direction separately; implementation follows
in executable, reviewable commits with at most 50-character subjects. The maintainer
runs the agreed checks and creates commits. No release is implied by a planning document.

## References

- [JSON Schema Draft 2020-12](https://json-schema.org/draft/2020-12)
- [OASIS XLIFF 2.1 specification](https://docs.oasis-open.org/xliff/xliff-core/v2.1/os/xliff-core-v2.1-os.html)
- [Vivliostyle CLI](https://github.com/vivliostyle/vivliostyle-cli)
- [Current PDF extraction evidence](pdf-layout.md)
- [Current experimental book export](pdf-book-export.md)
- [Existing font procurement, outside the new workflow](pdf-font-procurement.md)
- [Current review workflow](translation-review.md)
