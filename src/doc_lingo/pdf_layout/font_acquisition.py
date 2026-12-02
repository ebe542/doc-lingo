"""Resumable font procurement, separate from PDF layout generation."""

import hashlib
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .book import _sha256_file
from .extract import _base_name, _json
from .font_identity import (
    embedded_names,
    local_candidates,
    next_action,
    page_ranges,
    resource_candidates,
)
from .font_sources import font_source
from .fonts import _cell, _same_name, read_faces, scan_fonts, system_font_dirs

MAX_DOWNLOAD = 32 * 1024 * 1024


def fetch(url):
    """Bounded HTTPS downloads from the catalog's upstream host only."""

    def allowed(value):
        parsed = urlparse(value)
        return parsed.scheme == "https" and parsed.netloc == "raw.githubusercontent.com"

    if not allowed(url):
        raise ValueError("Unsupported font download host")
    request = Request(url, headers={"User-Agent": "doc-lingo font procurement"})
    with urlopen(request, timeout=30) as response:
        if not allowed(response.url):
            raise ValueError("Unexpected font download redirect")
        data = response.read(MAX_DOWNLOAD + 1)
    if len(data) > MAX_DOWNLOAD:
        raise ValueError("Font download exceeds size limit")
    return data


def pdf_requirements(source, on_progress=None):
    """Read text font names and resource names without rendering page images."""
    import pymupdf

    names = {}
    metadata = {}
    with pymupdf.open(source) as pdf:
        if pdf.needs_pass:
            raise ValueError("Unlock the encrypted PDF before font analysis")
        for index in range(len(pdf)):
            page = pdf.load_page(index)
            resources = {}
            for resource in page.get_fonts(full=True):
                xref, name = resource[0], _base_name(resource[3])
                if xref not in metadata:
                    metadata[xref] = embedded_names(pdf, xref)
                resources.setdefault(name, []).append(
                    {
                        "name": name,
                        "page": index + 1,
                        "xref": xref,
                        "metadata": metadata[xref],
                    }
                )
            # TEXTFLAGS_TEXT excludes image bytes from this font-only analysis.
            data = page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)
            if not isinstance(data, dict):
                raise ValueError("Unexpected PDF text extraction result")
            observed = {
                _base_name(span["font"])
                for block in data["blocks"]
                if block["type"] == 0
                for line in block["lines"]
                for span in line["spans"]
                if span["text"].strip()
            }
            for name in set(resources) | observed:
                row = names.setdefault(
                    name,
                    {
                        "name": name,
                        "pages": [],
                        "observed": False,
                        "resource_evidence": [],
                    },
                )
                row["pages"].append(index + 1)
                row["observed"] |= name in observed
                for candidate in resource_candidates(name, resources):
                    row["resource_evidence"].extend(resources[candidate])
            if on_progress:
                on_progress(index + 1, len(pdf))
    return sorted(names.values(), key=lambda row: row["name"])


def _state_path(root):
    return Path(root) / ".internal/font-session.json"


def load_session(root, source=None):
    state = json.loads(_state_path(root).read_text(encoding="utf-8"))
    if state.get("schema_version") != 1 or state.get("kind") != "pdf_font_session":
        raise ValueError("Unsupported font session")
    if source is not None and _sha256_file(Path(source)) != state["source_sha256"]:
        raise ValueError("Font session belongs to a different PDF")
    return state


def _save(root, state):
    # Replace only a completely written checkpoint; previous state survives errors.
    path = _state_path(root)
    with TemporaryDirectory(prefix=".font-state-", dir=path.parent) as temporary:
        pending = Path(temporary) / "state.json"
        _json(pending, state)
        pending.replace(path)


def _download(root, spec):
    key = hashlib.sha256(spec["url"].encode()).hexdigest()
    destination = root / "fonts" / key
    if destination.exists():
        provenance = json.loads((destination / "source.json").read_text(encoding="utf-8"))
        if (
            _sha256_file(destination / "font.ttf") != provenance["sha256"]
            or _sha256_file(destination / "LICENSE.txt") != provenance["license_sha256"]
        ):
            raise ValueError("Cached font or license changed; inspect the font directory")
        return destination / "font.ttf"
    with TemporaryDirectory(prefix=".font-download-", dir=root / "fonts") as temporary:
        stage = Path(temporary) / "download"
        stage.mkdir()
        license_data = fetch(spec["license_url"])
        if b"SIL OPEN FONT LICENSE" not in license_data:
            raise ValueError("Expected upstream Open Font License was not received")
        (stage / "LICENSE.txt").write_bytes(license_data)
        font = stage / "font.ttf"
        font.write_bytes(fetch(spec["url"]))
        faces = read_faces(font)
        if len(faces) != 1 or faces[0]["postscript_name"] != spec["postscript_name"]:
            raise ValueError("Downloaded font does not match the expected PostScript name")
        if faces[0]["variable"]:
            raise ValueError("Variable font selection is not supported yet")
        _json(
            stage / "source.json",
            {
                **spec,
                "sha256": _sha256_file(font),
                "license_sha256": _sha256_file(stage / "LICENSE.txt"),
            },
        )
        stage.rename(destination)
    return destination / "font.ttf"


def _cached_faces(root):
    """Validate managed downloads before considering them as local font files."""
    for provenance in (root / "fonts").glob("*/source.json"):
        spec = json.loads(provenance.read_text(encoding="utf-8"))
        _download(root, spec)
    return scan_fonts([root / "fonts"])


def refresh_fonts(root, *, directories=None, alternatives=False, on_status=None, selected_names=()):
    """Rescan local files; retry unresolved downloads and reuse validated cached files."""
    root = Path(root)
    state = load_session(root)
    directories = (
        list(dict.fromkeys([*map(str, system_font_dirs()), *state.get("directories", [])]))
        if directories is None
        else list(directories)
    )
    state["directories"] = [str(Path(directory).resolve()) for directory in directories]
    faces, errors = scan_fonts(directories)
    supplied, supplied_errors = _cached_faces(root)
    state["scan_errors"] = errors + supplied_errors
    for row in state["fonts"]:
        if on_status:
            on_status(f"Checking font: {row['name']}")
        row.pop("error", None)
        installed = [f for f in faces if _same_name(row["name"], f)]
        local = [f for f in supplied if _same_name(row["name"], f)]
        row["files"] = installed or local
        row["install_files"] = [] if installed else [f["file"] for f in local]
        row["status"] = "Found locally" if installed else "Ready to install" if local else "Missing"
        row["identity_candidates"] = [] if row["files"] else local_candidates(row, faces + supplied)
        if row["identity_candidates"]:
            row["status"] = "Possible local match"
        spec = font_source(row["name"], alternative=alternatives)
        row["source"] = spec
        strong_local = any(
            "Family and style names correspond" in c["reasons"]
            or any(r.startswith("PDF resource ") for r in c["reasons"])
            for c in row["identity_candidates"]
        )
        if (
            row["name"] not in selected_names
            and not row["files"]
            and spec.get("url")
            and not strong_local
            and (alternatives or not row["identity_candidates"])
        ):
            candidates = [f for f in faces + supplied if _same_name(spec["postscript_name"], f)]
            try:
                row["files"] = candidates or read_faces(_download(root, spec))
                installed_files = {f["file"] for f in faces}
                row["install_files"] = [
                    f["file"] for f in row["files"] if f["file"] not in installed_files
                ]
                row["status"] = (
                    "Alternative available" if spec["kind"] == "replacement" else "Ready to install"
                )
            except Exception as error:
                # One unavailable vendor/file must not hide the remaining font needs.
                row["error"] = f"{type(error).__name__}: {error}"
        _save(root, state)
    write_report(root, state)
    return state


def write_report(root, state):
    counts = Counter(row.get("status", "Pending") for row in state["fonts"])
    text = [
        "# Font procurement",
        "",
        f"Source: {_cell(state['source_name'])}",
        "",
        "A matching name is not proof of identical metrics or availability in Scribus.",
        "Resource-only entries may be unused. Truncated span names remain explicit; "
        "they are not silently equated with a resource font.",
        "",
        "Counts refer to PDF names, not necessarily distinct font faces.",
        "Summary: " + "; ".join(f"{status}: {count}" for status, count in sorted(counts.items())),
        "",
        "| PDF font | PDF pages | Evidence | Status | Next action |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in state["fonts"]:
        text.append(
            "| "
            + " | ".join(
                _cell(v)
                for v in (
                    row["name"],
                    page_ranges(row["pages"]),
                    "Text span" if row["observed"] else "Resource only",
                    row.get("status", "Pending"),
                    next_action(row),
                )
            )
            + " |"
        )
    for row in state["fonts"]:
        text += ["", f"## {_cell(row['name'])}", ""]
        spec = row.get("source", {})
        text.append(next_action(row) + ".")
        if spec.get("acquisition_url"):
            text.append(f"Source: {spec['acquisition_url']}")
        elif not row.get("files") and not row.get("identity_candidates"):
            text.append("No verified acquisition source in the current catalog.")
        for face in row.get("files", []):
            text.append(f"- {_cell(face['postscript_name'])}: {_cell(face['file'])}")
        for candidate in row.get("identity_candidates", []):
            face = candidate["face"]
            text.append(
                f"- Possible match: {_cell(face['postscript_name'])}; "
                f"{_cell(face['family'])} / {_cell(face['style'])}; {_cell(face['file'])}."
            )
            # Group page evidence for readers; retain full provenance internally.
            reasons = candidate["reasons"]
            resource_reasons = [r for r in reasons if r.startswith("PDF resource ")]
            text.extend(f"  - {_cell(r)}." for r in reasons if r not in resource_reasons)
            resource_pages = {}
            for reason in resource_reasons:
                label, page = reason.rsplit(" on page ", 1)
                resource_pages.setdefault(label, []).append(int(page))
            for label, pages in resource_pages.items():
                text.append(f"  - {_cell(label)}; PDF pages {page_ranges(pages)}.")
            missing = face.get("missing_probe_characters")
            if missing:
                text.append(f"  - Missing characters in the limited Latin probe: {_cell(missing)}.")
            text.append("  - Candidate only; not automatically selected or installed.")
        if row.get("error"):
            text.append(f"Download incomplete: {_cell(row['error'])}")
    text += [
        "",
        "## Next steps",
        "",
        "Install the proposed fonts only after confirmation. Add manually obtained "
        "desktop fonts under fonts/ or install them yourself. Restart Scribus. "
        "Start phase 2 explicitly when ready; it rescans fonts and reports replacements.",
        "",
        "## Scan problems",
        "",
    ]
    text.extend(f"- {_cell(e['path'])}: {_cell(e['error'])}" for e in state.get("scan_errors", []))
    (Path(root) / "Fonts.md").write_text("\n".join(text) + "\n", encoding="utf-8", newline="\n")


def prepare_fonts(source, root, *, directories=None, on_progress=None, on_status=None):
    """Create or resume a source-bound session; never start layout generation."""
    source, root = Path(source), Path(root)
    if root.exists():
        state = load_session(root, source)
        if state.get("identity_evidence_version") != 1:
            state["fonts"] = pdf_requirements(source, on_progress)
            state["identity_evidence_version"] = 1
            _save(root, state)
    else:
        requirements = pdf_requirements(source, on_progress)
        root.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".font-session-", dir=root.parent) as temporary:
            stage = Path(temporary) / "session"
            (stage / ".internal").mkdir(parents=True)
            (stage / "fonts").mkdir()
            _save(
                stage,
                {
                    "schema_version": 1,
                    "kind": "pdf_font_session",
                    "identity_evidence_version": 1,
                    "source_name": source.name,
                    "source_sha256": _sha256_file(source),
                    "fonts": requirements,
                },
            )
            stage.rename(root)
    return refresh_fonts(root, directories=directories, on_status=on_status)
