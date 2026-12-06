# Developer guide

For the planned PDF publishing architecture, delivery sequence and acceptance
gates, see [Book publishing workflow](publishing-workflow.md). Existing modules
remain in place until an executable integration step requires a change. The
[current reconstruction guide](book-reconstruction.md) covers the implemented
book contracts, PDF adapter, reports and inclusive page-range CLI.

## Working agreement

This is a productive learning project. Discuss each proposed commit with the
maintainer before implementing its changes: explain its purpose, scope, expected
behavior, and validation steps. Agree on one small, coherent step at a time.

- Every commit must leave the project installable and executable. Do not commit
  broken intermediate states or advertise unfinished behavior as available.
- Keep commits focused and small enough to review and understand independently.
  Commit subjects must contain at most 50 characters, including the prefix.
  Documentation-only changes must preserve the runnable state of the project.
- The maintainer applies implementation and test changes, runs validation, and
  creates commits. The assistant supplies code, complete tests and Git Bash
  commands as instructions, and edits English documentation directly. It does not
  edit implementation/test files, run tests, stage, commit, push or tag unless
  explicitly authorized. Review each section before advancing.
- Discuss each commit before it is created, including its exact files and a
  proposed Conventional Commit message. Avoid blanket staging commands.
- Create releases at agreed, useful milestones, not after every commit. Discuss
  the release scope and version before the maintainer creates a tag.
- Use English for project artifacts and German for collaboration.

An explicit request to edit an agreed document authorizes that documentation
change. It does not authorize creating a Git commit.

## Library and CLI architecture

The [translation review workflow](translation-review.md) uses persistent TXT jobs
and plain-text original/proposal/correction blocks. Library and CLI both use the
[TXT review contract](text-review-format.md). The unreleased ODT review interface
was removed; normal ODT translation remains available. Markdown review extraction, translation and finalization are available in the
library and CLI; see [Markdown review jobs](markdown-review.md). Schema 1 remains TXT-only;
schema 2 stores Markdown evidence. Markdown reconstruction uses optional
alignment without retranslating reviewed text and returns formatting issues.
Model preparation hides formatting and protects visible code with internal
markers. CLI finalization optionally loads an aligner and publishes formatting
diagnostics separately from the completed document.

The package is organized by responsibility:

```text
src/doc_lingo/
  __init__.py                 Public library exports
  interfaces/
    __init__.py
    cli.py                    Argument parsing and CLI entry point
  translation/
    __init__.py
    protocols.py              TranslationBackend and TranslationError
    alignment.py              Alignment contract and validated text correspondences
    model_input.py            Opt-in content marker preparation and validation
    model_chunks.py           Budgeted units with source and formatting references
    service.py                translate_document orchestration
    prompts.py                Versioned translation instructions
    huggingface.py            Local model adapter
  documents/
    __init__.py
    protocols.py              DocumentReader and DocumentWriter
    models.py                 TextSegment
    source_layout.py          Source ranges and opt-in wrapper extraction
    errors.py                 SegmentMismatchError
    plain_text/
      __init__.py             TXT adapter exports
      reader.py               Incremental TXT reader
      writer.py               Source-preserving TXT writer
      blocks.py               Shared prose/list boundaries
    markdown/
      __init__.py             Markdown adapter exports
      reader.py               Markdown reader
      writer.py               Markdown writer
      _parser.py              Shared regions and syntax validation
      layout.py               Inline source-range discovery
    html/
      __init__.py             Embedded HTML exports
      text.py                 HTML ranges and exclusion context
```

Document segments may provide `repair_translation(text)` for a narrowly scoped
formatting repair. The service uses it only with issue reporting enabled.
`TextSegment.unrepaired_text` is an optional keyword-only field carrying the
pre-repair translation so the Markdown writer can independently recompute and
validate the repair. The issue `action` distinguishes `formatting_repaired` from
`retained_original`; existing source-retention reports default to the latter.
`TranslationIssue.diagnostics` optionally contains a `TranslationDiagnostics`
value with the attempted translation, validation stage, failed checks and marker
mapping. Adapters expose `validation_errors(text)` alongside the boolean check.
Diagnostic context is scoped to an issue callback and reset even if it raises.

Interfaces depend on the translation service. The service depends on document
and backend contracts, not concrete providers. Document adapters own formatting;
translation adapters own model/provider behavior. Future GUI code belongs in
`interfaces`, and additional providers belong in `translation`.

Public imports such as `from doc_lingo import HuggingFaceBackend, translate_document`
remain unchanged. The CLI module is now `doc_lingo.interfaces.cli`. After pulling
this structural change, refresh the installed console entry point in Git Bash:

```bash
python -m pip install -e ".[dev,release]"
```

This does not remove an already installed `local` extra or replace a compatible
CUDA build. Tests continue to live in the existing `tests/` directory.

### Test organization

Keep tests outside the distributable `src/` package. Organize them by the main
responsibility under test:

```text
tests/
  documents/
    plain_text/       TXT reading, writing and block handling
    markdown/         Markdown and embedded HTML adapter behavior
    test_source_layout.py
    test_translation_input.py
  translation/        Backends, alignment, chunking, markers and glossary
  interfaces/         CLI behavior
  scripts/            Evaluation and benchmark tooling
  integration/        Service orchestration, progress and diagnostics
  fixtures/           Shared, versioned input data
```

Some adapter and translation test files also contain integration cases. Keep
these coherent files together rather than splitting them solely for directory
purity. Add a dedicated `documents/html/` directory when standalone HTML module
tests warrant it. Use `conftest.py` only when shared pytest fixtures are needed.
No test package `__init__.py` files are required: pytest uses importlib mode and
recursively discovers tests beneath the existing `testpaths = ["tests"]` root.
Resolve shared file fixtures from the repository/test root rather than assuming
every test lives directly under `tests/`.

Publish one Python distribution, `doc-lingo`, containing both an importable
`doc_lingo` library and the `doc-lingo` command-line entry point. Other Python
applications must be able to use translation without invoking the CLI.

Build toward these responsibilities incrementally; this is a design target,
not a claim that translation is already implemented:

| Component | Responsibility |
| --- | --- |
| Public library API | Accept explicit translation options and return structured results. |
| Translation service | Coordinate document reading, text translation, and output writing. |
| Document adapters | Handle format-specific content and formatting, starting with plain text. |
| Translation backends | Translate text independently of document formats. |
| CLI | Parse arguments, resolve configuration, call the library, and render results. |

The CLI depends on the library; the library must not depend on the CLI. Keep
argument parsing, terminal output, and process exit codes at the CLI boundary.
Library operations return values or raise documented exceptions. Importing the
library must not load models, read `.env`, contact services, or modify files.

Pass configuration and backend dependencies explicitly to library operations.
Keep credential loading at the application boundary. Decide on the public API
in a dedicated commit discussion before adding it. The current library exposes
reader/writer protocols, plain-text processing, and translation orchestration
with a caller-supplied backend; the CLI connects TXT or Markdown adapters to the local backend.

### Markdown library API

`MarkdownReader` and `MarkdownWriter` implement the same document protocols.
See [Markdown translation](markdown.md) for supported constructs, source retention,
memory requirements and a manual example.

`TextSegment.protected_spans` defaults to an empty tuple. Adapters can supply
ordered, non-overlapping `(start, end)` string offsets for syntax that must remain
unchanged. `TextSegment.accepts_translation(text)` normally returns `True`;
Markdown segments override it to validate parsed structure. The service applies
protection and validation within the existing issue-reporting context. The public
backend protocol remains unchanged. Translated output segments contain restored
text; source offsets are not copied into translated text.

### Plain-text library API

```python
from doc_lingo import DocumentReader, PlainTextReader

reader: DocumentReader = PlainTextReader("document.txt")
with reader.iter_segments() as segments:
    for segment in segments:
        print(segment.id, segment.text)
```

`DocumentReader` is a structural protocol: adapters implement `iter_segments`
without having to inherit from it. The method returns a context manager containing
an iterator of immutable `TextSegment` values (`id`, `text`, and `type`). The type
defaults to `paragraph` for existing two-argument constructors. TXT adapters also
produce `bullet_item` and `numbered_item`; translation preserves these values.
Consume segments
inside the `with` block. Context exit closes the file and iterator after normal
completion, early termination, or an exception. Each call opens an independent
session; constructing the reader does not open a file.

`PlainTextReader` accepts a string or `pathlib.Path`. It reads UTF-8 strictly,
accepting and removing an optional leading BOM. Empty or whitespace-only lines
separate paragraphs and are omitted from the segments. Each recognized list item,
including unmarked continuation lines, forms one segment, excluding its initial
marker and the indentation around that marker.
Other whitespace and line endings, including a segment's final line ending,
remain unchanged. An empty or whitespace-only document yields no segments. Segment IDs are
strings starting at `"1"`, stable for repeated reads of an unchanged document;
callers must treat IDs as opaque and local to that document.

The reader buffers one paragraph at a time, plus normal text I/O buffering.
A document without paragraph separators can therefore still require memory
proportional to its full size. Document segments are not model-sized chunks;
model token limits will be handled separately. Other formats may need to load
their document structure before yielding segments through the same protocol.

File-system and decoding errors propagate to callers; extensions are not checked.
The reader only extracts text. Omitted separators cannot be reconstructed from
segments alone; the writer rereads the unchanged original to preserve structure.

### Plain-text writing and errors

Reader and writer use `documents/plain_text/blocks.py` for identical segment boundaries.
Prose is grouped until a blank line or recognized list item. Each list item
starts with optional spaces/tabs, then `-`, `*`, `•`, or an
ASCII number followed by `.` or `)`, followed by spaces/tabs and nonblank text.
The exact prefix stays with the adapter; only the body reaches the backend.
Unmarked following lines continue the item, regardless of indentation, until
the next recognized marker, a blank line, or EOF. This keeps context together
in a single backend call. Following prose requires a blank separator line.
Continuation whitespace remains in the source text sent to the model; internal
translated wrapping is not forced back to the original positions. No nesting
semantics are inferred. Marker-only lines and numbers such as `1.5` do not start
new list items.
Changes to segmentation alter IDs for affected documents; do not reuse translations
extracted using older segmentation rules. Ordinary prose behavior is unchanged.

```python
from pathlib import Path

from doc_lingo import DocumentWriter, PlainTextWriter, TextSegment

writer: DocumentWriter = PlainTextWriter("document.txt")
# Supply exactly one translation per original segment, in the original order.
writer.write(Path("document.de.txt"), [TextSegment("1", "Hallo Welt!")])
```

`write(destination, translations)` accepts an iterable, including generators.
The writer checks every ID against the original paragraph order. Missing, extra,
duplicate, and out-of-order IDs raise `SegmentMismatchError`. It does not close
caller-owned iterators: keep reader contexts active while supplying their segments.
The source must not change between extraction and writing; content changes with
the same paragraph IDs are not detected by this contract.

The TXT writer preserves list prefixes (including indentation and spacing),
the original BOM, whitespace-only separator lines, and
each paragraph's final line ending (including no ending at EOF). It removes
trailing CR/LF characters from translated text before restoring that ending.
Internal line breaks come from the translation. Empty translations are permitted.

Output is prepared in a temporary directory next to the destination. After all
validation and file closing, a hard link publishes the complete result without
replacing existing paths, even if another process creates the target during
processing. The destination directory must exist and support hard links (for
example, NTFS); unsupported file systems raise `OSError`. No unsafe replacement
fallback is used. Temporary storage is cleaned up on normal completion and
exceptions; process termination or file-system cleanup failures can leave residue.
Publication is not a guarantee of durability across power loss.

Expected errors propagate as Python exceptions: `FileNotFoundError`,
`FileExistsError`, `UnicodeDecodeError`, `UnicodeEncodeError`, or other `OSError`
subclasses. Translation-iterator errors also propagate before publication.
The library configures no logging and prints no errors. The CLI maps expected
exceptions to concise stderr messages and exit code 1; invalid arguments use 2,
and success uses 0. Unexpected programming errors remain visible for diagnosis.
Optional file logging is a separate step.

Keep originals intact and write a separate result for every supported format.
The shared translation service must not assume slides, XML, or any particular
document format. Format-specific extraction and reconstruction belong in adapters.

### Translation service

`translate_document` accepts an optional `on_progress: Callable[[int, str], None]`.
The callback receives the completed count and original segment type. This replaces
the previous single-count callback; custom callbacks must accept both arguments.
It reports each successfully translated segment before passing it to the writer.
The count does not imply that the final file has been published. Empty documents
produce no callback calls; failed translations do not increase the count.
Callback errors propagate through the same cleanup path as translation failures.
Existing callers can omit the callback. The CLI renders counts, types, and elapsed time
on stderr, leaving the library independent of terminal output. Elapsed time
includes model loading. No up-front counting or background progress thread is used.

`TranslationBackend.translate(text, *, source_lang, target_lang)` returns a string.
Backends know neither document paths nor segment IDs. They validate supported
languages and raise `TranslationError` for expected translation failures, using
messages without document text or credentials. Unexpected programming errors
are not converted into expected backend failures.

Applications supply their backend to the public service:

```python
from pathlib import Path

from doc_lingo import PlainTextReader, PlainTextWriter, TranslationBackend, translate_document


def translate_txt(backend: TranslationBackend) -> None:
    translate_document(
        PlainTextReader("document.txt"),
        PlainTextWriter("document.txt"),
        backend,
        Path("document.de.txt"),
        source_lang="en",
        target_lang="de",
    )
```

The service opens the reader context, translates each segment only when the
writer requests it, and retains its original ID. The reader stays open throughout
writing. The service closes its translation generator and reader context on
success, early writer termination, and exceptions. The writer manages output
cleanup; the caller owns the backend's lifecycle. Reader and writer must refer
to the same unchanged original document.

Backend, reader, and writer errors propagate unchanged. The service does not
configure logging, print messages, retry, or split paragraphs into model chunks.
One backend call handles one segment. Empty documents require no backend calls.
Language codes are passed through unchanged; model-specific validation belongs
to the backend. The CLI defaults to Marian, with Qwen selectable via `--backend qwen`, and English source
text and a required target language. It accepts TXT or Markdown input and an optional
`--output` path; otherwise it writes `NAME.LANG.EXT` alongside the original.
Output must retain the input format's extension. Argument validation precedes `.env` loading,
so help and version commands do not read local configuration.

See [local model setup](local-model.md) for the CUDA Hugging Face backend,
versioned prompt identities, installation commands, and manual GPU validation.

## Format implementation roadmap

Implement support in the order **TXT, Markdown, then ODT**. Each stage builds on
the same public library API and translation backend and is exposed through the CLI.
The initial ODT scope and inspected sample structure are documented in
[ODT adapter design](odt.md). Package inspection and a limited reader/writer with
conservative inline protection and optional aligned formatting are implemented.
Supported scopes include textual tables, textboxes/captions and headers/footers;
part-local XML patching preserves the surrounding structure.
The CLI selects this limited subset for `.odt` and reports unsupported text
separately with warning exit code 3.
The roadmap describes the target behavior. TXT orchestration currently requires
a backend, such as `MarianBackend` or `HuggingFaceBackend`. The CLI selects it
explicitly and validates the language pair before loading the runtime. Shared
application defaults live in `translation/selection.py`; library callers continue
to inject a backend directly.

1. **Plain text (`.txt`):** establish reading, translation, and separate output
   writing with English-to-German translation first. Preserve paragraph structure.
   Agree on encoding handling and output naming before implementation.
2. **Markdown (`.md`):** translate prose while preserving headings, lists, emphasis,
   code blocks, and link destinations. The initial adapter is available; its
   supported subset and limitations are documented in [markdown.md](markdown.md).
3. **OpenDocument text documents (`.odt`):** preserve document structure, styles,
   headings, paragraphs, lists, images, and non-text content while changing
   translatable text. Longer translations can change wrapping and pagination;
   validate layout separately from formatting. Page numbers are layout-dependent
   and cannot generally be inferred from paragraph order.

Split each stage into small, runnable commits using the working agreement above.
A usable TXT implementation can be a release milestone before Markdown or ODT
support exists; discuss release readiness and limitations with the maintainer.

## Commit and validation sequence

1. Discuss a single behavior or improvement and agree on its boundaries.
2. Implement the agreed production changes and explain the relevant design.
3. The maintainer writes appropriate tests and runs the supplied commands.
4. Review the diff, validation results, and exact staging list together.
5. The maintainer commits and pushes; verify the GitHub Actions result.

Run commands from the project root in Git Bash after activating the environment:

```bash
source .venv/Scripts/activate
python scripts/check_milestone.py
```

The shared gate checks formatting, lint, tests, coverage, and Git whitespace.
The assistant provides specific test and commit commands for each agreed step.
Tests must use synthetic documents and avoid secrets or online model services.

## Temporary files and directories

Remove every task-created temporary directory when the task is finished,
including after failures. Track which paths the task created and check their
resolved locations before cleanup. Never delete pre-existing or user-owned data.
Prefer context-managed temporary directories in tooling so cleanup is automatic.

The current quality command uses `.pytest-tmp`; the person running it must remove
that temporary directory after the check, including after a failed run. The
assistant must clean up its own temporary directories before handing work back.
A reusable `.venv` is a development environment, not a disposable task directory.

## Releases

Use the [translation quality examples](translation-quality.md) to compare model
and prompt changes. Preserve abbreviations and original expansions when translating
technical terms, following the documented first-mention policy. Code test coverage
alone does not measure translation quality.

A release represents a coherent, usable capability with documented limitations.
Agree on the milestone and version, update package metadata and dated changelog
notes, then have the maintainer run quality and package installation checks.
Commit and push the reviewed state and confirm green CI before tagging it.

The existing workflow builds and publishes GitHub release assets from annotated
version tags. See [CONTRIBUTING.md](../CONTRIBUTING.md) for its requirements.
A release must state the supported formats, model requirements, and known
translation-quality limitations.
