"""Explain possible font identities without silently selecting a replacement."""

from io import BytesIO

from .extract import _base_name
from .fonts import _related_faces


def embedded_names(document, xref):
    """Read embedded OpenType/TrueType names as evidence, never as installable fonts."""
    from fontTools.ttLib import TTFont

    if not xref:
        return {"status": "Not embedded", "names": []}
    try:
        _, _, _, data = document.extract_font(xref)
        if not data:
            return {"status": "Not embedded", "names": []}
        with BytesIO(data) as stream, TTFont(stream, lazy=True) as font:
            names = font["name"]
            return {
                "status": "Read",
                "names": sorted(
                    {
                        _base_name(value)
                        for identifier in (4, 6)
                        if (value := names.getDebugName(identifier))
                    }
                ),
                "family": names.getBestFamilyName(),
                "style": names.getBestSubFamilyName(),
            }
    except Exception as error:
        return {"status": "Metadata unavailable", "names": [], "error": str(error)}


def resource_candidates(name, resources):
    """Only long prefixes are candidates; shared page presence is not identity proof."""
    base = _base_name(name).casefold()
    return sorted(
        {
            resource
            for resource in resources
            if resource.casefold() == base
            or (len(base) >= 16 and resource.casefold().startswith(base))
        }
    )


def local_candidates(row, faces):
    candidates = {}

    def add(face, reason):
        key = (face["file"], face["face_index"])
        entry = candidates.setdefault(key, {"face": face, "reasons": []})
        if reason not in entry["reasons"]:
            entry["reasons"].append(reason)

    for candidate in _related_faces(row["name"], faces):
        add(
            candidate["face"],
            (
                "Family and style names correspond"
                if candidate["reason"] == "family_and_style_name"
                else "Related family; style differs"
            ),
        )
    for resource in row.get("resource_evidence", []):
        names = {
            resource["name"].casefold(),
            *(name.casefold() for name in resource.get("metadata", {}).get("names", [])),
        }
        for face in faces:
            if (face.get("postscript_name") or "").casefold() in names:
                add(face, f"PDF resource {resource['name']} on page {resource['page']}")
    return sorted(candidates.values(), key=lambda c: (c["face"]["file"], c["face"]["face_index"]))


def page_ranges(pages):
    values = sorted(set(pages))
    runs = []
    for value in values:
        if runs and value == runs[-1][1] + 1:
            runs[-1][1] = value
        else:
            runs.append([value, value])
    return ", ".join(str(a) if a == b else f"{a}–{b}" for a, b in runs)


def next_action(row):
    if row.get("error"):
        return "Inspect download failure; retry or obtain manually"
    if row.get("status") == "Found locally":
        return "No acquisition needed; verify in Scribus"
    if row.get("status") == "Ready to install":
        return "Confirm installation"
    if row.get("status") == "Alternative available":
        return "Review replacement and availability in Scribus"
    if row.get("identity_candidates"):
        return "Phase 2 chooses provisionally; review the resulting layout"
    if not row.get("observed"):
        return "Check whether this resource is used before acquiring fonts"
    if row.get("source", {}).get("acquisition_url"):
        return "Decide whether to obtain the original font"
    return "Acquisition source still unknown"
