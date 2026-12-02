"""Explicit source-bound font choices for ambiguous procurement candidates."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .book import _sha256_file
from .extract import _json
from .font_acquisition import load_session
from .fonts import _cell, read_faces


def load_choices(root):
    root = Path(root)
    state = load_session(root)
    path = root / ".internal/font-selections.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != 1 or data.get("source_sha256") != state["source_sha256"]:
        raise ValueError("Font selections do not match this PDF session")
    choices = data["fonts"]
    if set(choices) - {row["name"] for row in state["fonts"]}:
        raise ValueError("Font selections contain unknown PDF names")
    return choices


def validated_choices(root):
    choices = load_choices(root)
    for name, choice in choices.items():
        path = Path(choice["file"])
        if _sha256_file(path) != choice["sha256"]:
            raise ValueError(f"Selected font changed: {name}; select it again")
        faces = read_faces(path)
        index = choice["face_index"]
        if (
            type(index) is not int
            or not 0 <= index < len(faces)
            or faces[index]["postscript_name"] != choice["postscript_name"]
        ):
            raise ValueError(f"Selected font identity changed: {name}")
    return choices


def _save_choices(root, state, choices):
    root = Path(root)
    with TemporaryDirectory(prefix=".font-choices-", dir=root / ".internal") as temporary:
        pending = Path(temporary) / "choices.json"
        _json(
            pending,
            {"schema_version": 1, "source_sha256": state["source_sha256"], "fonts": choices},
        )
        pending.replace(root / ".internal/font-selections.json")
    text = [
        "# Selected fonts",
        "",
        "Explicit layout choices, not proof of original font identity.",
        "",
        "| PDF name | Selected font | File |",
        "| --- | --- | --- |",
    ]
    for name, choice in sorted(choices.items()):
        text.append(
            "| " + " | ".join(map(_cell, (name, choice["postscript_name"], choice["file"]))) + " |"
        )
    text += ["", "## Still open", ""]
    text.extend(
        "- " + _cell(row["name"])
        for row in state["fonts"]
        if row["name"] not in choices and row.get("status") != "Found locally"
    )
    (root / "Font-selections.md").write_text("\n".join(text) + "\n", encoding="utf-8", newline="\n")


def select_fonts(root, *, ask=input, notify=print):
    """Save each deliberate choice; EOF/cancel preserves earlier choices, never guesses."""
    root = Path(root)
    state = load_session(root)
    choices = load_choices(root)
    for row in state["fonts"]:
        candidates = row.get("identity_candidates", [])
        if not candidates:
            continue
        notify(f"\nPDF font: {row['name']}")
        if row["name"] in choices:
            notify("Current selection: " + choices[row["name"]]["postscript_name"])
        for number, candidate in enumerate(candidates, 1):
            face = candidate["face"]
            notify(
                f"{number}. {face['postscript_name']} | {face['family']} / {face['style']}\n"
                f"   {face['file']} (face {face['face_index']})\n"
                f"   {'; '.join(candidate['reasons'][:2])}"
            )
        while True:
            try:
                answer = ask(
                    "Select number; Enter keeps current/open; 0 clears; q finishes: "
                ).strip()
            except EOFError:
                answer = "q"
            if answer.lower() == "q":
                _save_choices(root, state, choices)
                return choices
            if not answer:
                break
            if answer == "0":
                choices.pop(row["name"], None)
                break
            if not answer.isdecimal() or not 1 <= int(answer) <= len(candidates):
                notify("Choose a displayed number, 0, Enter or q.")
                continue
            face = candidates[int(answer) - 1]["face"]
            if not face.get("postscript_name"):
                notify("This candidate has no PostScript name; choose another font.")
                continue
            if _sha256_file(Path(face["file"])) != face["sha256"]:
                raise ValueError("Candidate file changed; rerun phase 1 before selecting")
            choices[row["name"]] = {
                key: face[key]
                for key in (
                    "file",
                    "sha256",
                    "face_index",
                    "postscript_name",
                )
            }
            break
        _save_choices(root, state, choices)
    _save_choices(root, state, choices)
    return choices
