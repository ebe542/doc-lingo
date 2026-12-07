# Changelog

## [Unreleased]

### Added

- Assign provisional paragraph and heading roles from grouped PDF text without
  changing text or geometry. Infer decimal numbering depth only after heading
  detection; retain unknown heading levels as null and display them in reports.
  Same-size headings and image-based list markers remain unresolved.

- Reconstruct PDFs into validated book packages with immutable extraction/grouping
  evidence and readable text-block, font and status reports. Do not translate,
  render or acquire fonts.
- Support inclusive physical page ranges for reconstruction trials while retaining
  original PDF page numbers and total page count.
- Verify evidence manifest hashes, source identity claims, page references and
  grouping links to extraction page bytes. Represent unnamed fonts as unknown and
  expose control characters in reports without altering stored text.
- Reduce fragmentation of long text lines with relative-width grouping tolerance
  in `conservative-lines-v4`, retaining existing boundary guards.

- Remove evidenced list-prefix spacing artifacts from derived PDF layouts while
  preserving raw extraction, and support re-extracting selected physical pages.
- Handle evidenced control prefixes inside visible list text spans, preserving
  visible characters and rebuilding run offsets without changing raw evidence.

- Separate resumable PDF font procurement from book layout preparation, with
  readable acquisition reports, selected upstream desktop font downloads and
  confirmed Windows user installation. Rescan before layout and prefer original
  Scribus fonts over available catalog alternatives; retain reported fallbacks.
- Explain possible local font identities using same-page PDF resources, embedded
  name metadata and local family/style candidates. Add next actions and compact
  page ranges to procurement reports, upgrading older analysis without discarding downloads.
- Select local font candidates interactively, save source-bound choices and a
  readable selection report, and verify selected font files again in Scribus.
- Generate provisional font choices automatically for the first layout, with
  evidence/style ordering, deterministic ambiguity reporting and available-font
  fallback. Manual choices remain optional overrides after visual review.
- Preserve automatic candidates, catalog preferences and manual font selections
  when the book importer resolves fonts for individual pages.
- Penalize contradictory family metadata and retain available same-name fonts
  for duplicate PDF resources without claiming resolved resource identity.
  Allow isolated trials to refresh automatic ranking from a matching font session.

- Retain flagged raised text when same-block regular text supports its baseline
  and size; preserve inline raised fragments and their line neighbors in separate
  source-sized editable frames while retaining transparency checks.

- Retain list symbols on enclosing opaque background panels as small image
  assets above vectors, with reported crop limitations and paint-order checks.

- Prepare complete PDF books for Scribus with readable font, text and layout
  reports, preserved source evidence, and on-demand page fallbacks for unsupported
  content. Keep text editable with reported replacement fonts, uncertain source
  fonts, hyperlinks and overlapping frames; retain frame geometry and report overflow.
- Limit Scribus object counts by rasterizing complex vector layers separately from
  text, retaining source SVGs and reporting resolution. Reuse text styles and colors,
  avoid duplicate font assignments, and provide isolated page trials and timing reports.
- Group aligned centered multiline labels across extraction block boundaries and
  preserve centered alignment in Scribus without enlarging text frames.

- Source-bound PDF object plans with explicit formula/code membership, automatic
  image objects, ordered text/object references and unassigned-content inventories.
  Preserve raw evidence and reject duplicate ownership; no rectangle-based crops
  or translation/rendering integration is included.

- Preserve source image sampling in Scribus graphic preparation, place curves by
  geometric extrema and separate images, vectors and text onto unlocked layers.
  Keep original text-frame bounds and report overflows for manual adjustment.

- Experimental Scribus export preparation and an in-application import script:
  editable grouped text, explicit font choices, image/vector assets and export
  reports for substitutions and overflows. Include an empty font-map template and
  synthetic preparation/import-contract tests. Real Scribus review remains required.

- Local PDF font reports with internal family/style/PostScript names, collection
  face indexes, a limited German-character probe, affected PDF resource pages and
  explicit original/replacement mappings. Preserve raw extraction and report
  ambiguous matches, scan errors and unresolved fragment font assignments.
  Suggest unverified family/style candidates when exact names differ, without
  silently selecting a replacement or weakening explicit mapping checks.
  Add a script run inside Scribus to capture actual available font names and
  document the explicit replacement policy for the upcoming layout experiment.
  Document original-font purchase sources, free alternative download sources and
  installation/recheck steps. Keep the Scribus catalog optional diagnostics.

- Derive candidate PDF text lines and paragraphs in separate JSON with fragment
  provenance and extraction hashes. Add grouping commands, synthetic regression
  cases and independently switchable group bounds in the offline preview.
  Preserve source evidence, line breaks and hyphenation for later review.
  Rebuild visual rows independently of engine line numbers, retain standalone
  bullet glyphs separately, connect aligned list continuations across engine
  blocks and expose first-line indentation as layout metadata.

- Experimental PDF layout evidence export with versioned page JSON, text fragments
  and character geometry, separate image/vector assets, font inventory and opt-in
  embedded font extraction. Add synthetic PDF tests and an extraction script;
  paragraph grouping, system font discovery and Scribus export remain future work.
  Include conservative truncated-font candidates and an offline HTML inspection
  view with source-page references and extracted bounding rectangles.

- Markdown review preparation and finalization in the CLI. Translate plain blocks
  with protected content markers, restore readable proposals, and retain originals
  on recoverable failures. Optional finalization alignment reports formatting
  warnings beside the completed Markdown output. Add deterministic CLI and
  preparation tests without model downloads.

- Fixture-driven TXT review integration tests from job creation to final output,
  covering corrections, proposal fallback, reordered blocks, LF/CRLF and BOM.
- Finalize Markdown review jobs in the library without retranslating corrections.
  Restore protected source syntax, retain block structure and optionally project
  inline formatting with the existing aligner protocol. Return formatting issues,
  escape literal correction text and validate complete output before publication.

- Library-only Markdown review jobs with plain-text blocks, schema-2 source
  evidence, TXT export/import and protected inline-code validation. Preserve
  schema-1 TXT archives. Reject ambiguous protected occurrences and unsupported
  mixed HTML/images until their review representation is supported.

- Plain-text translation review in the library and CLI. `review prepare` creates
  a versioned job archive and UTF-8 `review.txt`; `review finalize` validates block
  IDs and references, selects corrections or saved proposals, and publishes TXT
  without model loading. Control lines are escaped; BOM/editor newlines and reordered
  blocks are supported. Progress, backends, glossaries and diagnostics use existing
  translation services. Preserve source snapshots and refuse existing outputs.

### Changed

- Replace the unreleased ODT review experiment with TXT as the only review format.
  Remove ODT review export/import and the format selector. Normal ODT document
  translation is unchanged. Review files contain text only, without a cover page;
  Markdown source evidence and reconstruction are available in the library;
  ODT review reconstruction remains planned.

### Fixed

- Avoid unnecessary backslashes before commas when finalizing Markdown review text.
- Ignore blank presentation lines throughout TXT/Markdown review files, including
  whitespace-only lines and spacing between controls. Keep source paragraph
  structure and exact stored proposals independent of review spacing.

- Treat trailing review line endings as source-owned Markdown block endings,
  accepting editor-added final newlines without rejecting otherwise valid text.
  Include the affected block ID when final visible-text validation fails.
- Preserve complete ODT paragraph styles after unwrapped leading soft page breaks
  without sending those boundary elements to the model. Partial scopes still
  require alignment evidence. Omit plain whitespace-only optical scopes without
  warning; retain explicit whitespace elements and link validation.

## [0.3.0] - 2026-10-27

OpenDocument text (ODT) support joins TXT and Markdown in the library and CLI.
ODT is a conservative subset; translated text can change wrapping and pagination.

### Added

- ODT package inspection and readers/writers for headings, paragraphs, lists,
  textual table cells, supported textboxes/captions and headers/footers, including
  left/first-page variants. Preserve XML structure, images and package payloads
  outside edited text; reject unsupported or damaged package structures.
- Optional awesome-align formatting projection for ODT. Hide style/link syntax
  from model input, split optical styles, expand links and report uncertain scopes.
  Without alignment, inline XML uses conservative marker protection.
- Independent nested textbox translation and recovery. Patch `content.xml` and
  `styles.xml` with part-qualified IDs while preserving page templates and fields.
- ODT CLI progress and JSONL diagnostics for retained text, dropped formatting and
  unsupported text. Published outputs with warnings return exit code 3.
- Reproducible ODT review tooling with source/output hashes, package preservation
  checks, model metadata and inventories. Report version 2 includes header/footer
  paragraphs in totals; `peripheral_text` is a filtered view of the same blocks.
- Installed-wheel ODT translation smoke check without model dependencies.

### Fixed

- Protect recognized preformatted paragraph styles and inherited styles, including
  code comments and indentation. Preserve cells with formulas or stored values.
- Exclude verified language-only styles from optical formatting projection and
  preserve eligible leading image anchors outside model input.
- Bypass models for field-only paragraphs with whitespace/separators, such as
  page-number/count footers, without producing unnecessary recovery warnings.

### Documentation

- Correct OpenDocument terminology: the intended format is ODT text documents,
  not ODP presentations. Document supported scope, review evidence and limitations.

### Known limitations

- Unsupported containers/inline content remain unchanged with diagnostics.
  Text in images and image descriptions is not translated. Preformatted protection
  depends on recognized styles; arbitrary unmarked code is not detected.
- Alignment may drop uncertain style/link scopes while retaining translated text.
  The reviewed six-page sample has ten remaining formatting warnings; this is
  sample-specific evidence, not a general quality guarantee.
- No guarantee of identical pagination, textbox fit or linguistic correctness.
  XML and block indexes are held in memory; no resume support is provided.
  Metadata statistics, thumbnails and document language are not recalculated.
- Local model/alignment dependencies remain optional. Package checks do not verify
  GPU compatibility; existing TXT/Markdown limitations still apply.

## [0.2.0] - 2026-10-10

Markdown translation and optional alignment-based formatting, building on the
TXT workflow introduced in 0.1.0. Local alignment repair remains an evaluation
experiment and is not enabled in document translation.

### Added

- Markdown readers, writers and CLI format selection, including headings, lists,
  block quotes, table cells and supported embedded HTML text. Preserve code,
  destinations, attributes, excluded content and source structure conservatively.
- Optional awesome-align integration through `--aligner awesome` and a caller-owned
  local checkpoint. Formatting projection supports split emphasis, expanded links,
  nested styles and exact protected-marker validation.
- Exact translation-unit boundaries and sentence-paired alignment with token-budget
  subdivision, target-expansion headroom and global character-coordinate merging.
- Structured JSONL recovery and formatting diagnostics, plus aligned-path timing
  and call statistics. Exit code 3 covers published outputs with formatting warnings
  as well as retained source text.
- Reproducible alignment comparisons, SimAlign/awesome-align adapters, fixed-pair
  suites and real-model review guides. Experimental local review records independent
  proposals and rejects overlapping windows; manual review remains required.

### Changed

- Organize document adapters by format and tests by responsibility. Public root
  library exports remain available; internal adapter import paths have changed.
- Use deterministic collision-checked protection markers. Preserve complete-unit
  formatting without inventing word links; keep strict checks at partial boundaries.

### Fixed

- Preserve Markdown block prefixes and outer whitespace outside model input, while
  allowing translated soft wraps without weakening structural validation.
- Bypass models for standalone registered marker units and retain diagnostic
  evidence for encoder overflow, invalid markers and rejected formatting.
- Ignore whitespace-only uncertainty remaining between complete translation units.

### Known limitations

- Markdown is a documented subset, not full GitHub Flavored Markdown. Images and
  implicit reference labels remain untranslated; relative links and heading-fragment
  destinations are not rewritten. ODT and standalone HTML files are not supported.
- Markdown parsing retains the source document in memory. Sentence recognition is
  heuristic; there is no resume support or guaranteed text-layout equivalence.
- Partial formatting can be dropped when words are omitted, repeated ambiguously
  or combined into one translated word. Links may expand over intervening text;
  inspect diagnostics and rendered output. Successful fixtures do not prove general
  linguistic accuracy, including for the experimental local-review proposals.
- Local translation still requires CUDA. Optional alignment requires its own extra
  and model files. Model weights, credentials and private reports are not bundled.
- Existing output files are never overwritten; publication requires filesystem
  hard-link support. Fatal file/model errors can still abort processing.

Release assets are a wheel and source archive on GitHub; no PyPI publication is
configured. Evaluation scripts are provided in the source archive, not as public
library APIs in the wheel.

## [0.1.0] - 2026-09-18

First release of the document translation library and CLI, focused on local
English-to-German translation of UTF-8 plain text.

### Added

- Importable reader, writer, and translation protocols with incremental document
  processing and a separate CLI interface.
- TXT paragraphs, simple bullet and numbered lists, wrapped list items, and
  conservative heading detection. Preserve source files, BOM, blank separators,
  list prefixes, and final line endings; reflow collapsed multiline translations.
- Local CUDA translation with pinned Marian (default) and selectable Qwen models.
  Optional local dependencies and CUDA 13.2 setup instructions; versioned Qwen
  prompts and explicit language validation.
- Sentence-sized model calls and token-aware splitting of oversized input.
  Recoverable failures retain original text with segment-linked JSONL reports;
  exit code 3 identifies a published, partially translated document.
- Optional JSON/gzip terminology glossaries with keep, translate, and annotate
  rules, prefix-trie matching, placeholder checks, sentence capitalization, and
  direct rendering of segments matching a complete glossary entry.
- A 36-entry example glossary with source notes, reusable synthetic evaluation
  inputs, manual quality reports, and an offline glossary benchmark.
- CLI progress with segment count, type, and elapsed time. Safe publication
  without overwriting existing output files; temporary-output cleanup on failure.
- Offline automated tests, a 90% package-coverage gate, clean-install checks,
  wheel/sdist verification, and GitHub release automation.

### Known limitations

- Markdown and ODT are not supported yet. The local backends require CUDA;
  automatic CPU fallback is not included. Marian supports only English to German.
- Translation still needs human review: terminology, grammar, and semantic
  omissions cannot be detected reliably by successful generation alone.
- TXT heading/sentence recognition is heuristic. Exact physical wrapping is not
  preserved, and some long lines remain. TXT has no reliable page numbering.
- Glossaries do not infer inflection, automatically recognize terminology, or
  track first mentions. Placeholder failures retain the entire source segment.
  Random placeholder identities can affect model output between runs.
- Processing is incremental between segments, but the current segment remains
  in memory. There is no resume support. Fatal model or file errors still abort;
  output publication requires filesystem hard-link support.

Release assets contain the wheel and source archive. Model weights, credentials,
private documents, and local measurement outputs are not bundled. No PyPI
publication is configured.
