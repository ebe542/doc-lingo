"""Provisional font ordering for layout review, never a claim of font identity."""

from .fonts import _name_parts


def automatic_fonts(state):
    result = {}
    weights = {
        "light": 300,
        "regular": 400,
        "book": 400,
        "medium": 500,
        "demi": 600,
        "bold": 700,
        "heavy": 800,
        "black": 900,
    }
    for row in state["fonts"]:
        if row.get("status") == "Found locally":
            continue
        source_family, source_style = _name_parts(row["name"])
        candidates = list(row.get("identity_candidates", []))
        if row.get("source", {}).get("kind") == "replacement":
            candidates += [
                {"face": face, "reasons": ["Catalog alternative"]} for face in row.get("files", [])
            ]
        ordered = []
        seen = set()
        for candidate in candidates:
            face, reasons = candidate["face"], candidate["reasons"]
            if not face.get("postscript_name") or face.get("variable"):
                continue
            identity = (face["sha256"], face["face_index"], face["postscript_name"])
            if identity in seen:
                continue
            seen.add(identity)
            _, style = _name_parts((face.get("family") or "") + "-" + (face.get("style") or ""))
            resource = any(reason.startswith("PDF resource ") for reason in reasons)
            same_style = "Family and style names correspond" in reasons
            catalog = "Catalog alternative" in reasons
            declared_family, _ = _name_parts(face.get("family") or "")
            family_conflict = bool(
                same_style and declared_family and declared_family != source_family
            )
            rank = (
                0 if resource else 1 if same_style and not family_conflict else 2 if catalog else 3,
                int(family_conflict),
                int(style[2] != source_style[2]),
                int(style[1] != source_style[1]),
                abs(weights.get(style[0], 400) - weights.get(source_style[0], 400)),
                len(face.get("missing_probe_characters") or ""),
            )
            ordered.append(
                {
                    "postscript_name": face["postscript_name"],
                    "sha256": face["sha256"],
                    "face_index": face["face_index"],
                    "rank": rank,
                    "reason": (
                        "Name match but declared family differs from PDF family"
                        if family_conflict
                        else "PDF resource evidence"
                        if resource
                        else "Matching family and style names"
                        if same_style
                        else "Catalog alternative"
                        if catalog
                        else "Related family; style differs"
                    ),
                }
            )
        ordered.sort(
            key=lambda c: (c["rank"], c["postscript_name"].casefold(), c["sha256"], c["face_index"])
        )
        if ordered:
            for candidate in ordered:
                candidate["tied"] = sum(c["rank"] == candidate["rank"] for c in ordered) > 1
            result[row["name"]] = ordered
    return result
