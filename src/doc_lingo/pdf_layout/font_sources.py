"""Small, explicit acquisition catalog; unknown names remain unresolved."""

from .extract import _base_name


def font_source(name, *, alternative=False):
    """Return a known desktop download or a human acquisition lead.

    Replacements are candidates, never claims of identical metrics. Add sources
    here only with a desktop license and a verified upstream file layout.
    """
    name = _base_name(name)
    compact = name.lower().replace("-", "").replace(" ", "")
    lead = None
    family = None
    if compact.startswith("librefranklin"):
        family = "LibreFranklin"
    elif compact.startswith("librebaskerville"):
        family = "LibreBaskerville"
    elif compact.startswith("franklingothic"):
        lead = "https://fonts.adobe.com/fonts/franklin-gothic-urw"
        family = "LibreFranklin" if alternative else None
    elif compact.startswith("newbaskerville"):
        lead = "https://www.myfonts.com/collections/new-baskerville-font-itc"
        family = "LibreBaskerville" if alternative else None
    elif compact.startswith(("humanist521", "humanistmann521")):
        lead = "https://www.myfonts.com/collections/humanist-521-font-bitstream"
    elif compact.startswith("wingdings"):
        lead = "https://learn.microsoft.com/en-us/typography/font-list/wingdings"
    if family is None:
        return {"acquisition_url": lead}
    italic = "ital" in compact or "oblique" in compact
    weight = "Regular"
    for token, style in (
        ("thin", "Thin"),
        ("extralight", "ExtraLight"),
        ("light", "Light"),
        ("semibold", "SemiBold"),
        ("demi", "SemiBold"),
        ("extrabold", "ExtraBold"),
        ("bold", "Bold"),
        ("black", "Black"),
        ("medium", "Medium"),
    ):
        if token in compact:
            weight = style
            break
    style = ("Italic" if weight == "Regular" else weight + "Italic") if italic else weight
    # Do not silently invent unavailable condensed or Baskerville cuts.
    if "cond" in compact or (
        family == "LibreBaskerville"
        and style
        not in {
            "Regular",
            "Italic",
            "Bold",
            "BoldItalic",
            "Medium",
            "MediumItalic",
            "SemiBold",
            "SemiBoldItalic",
        }
    ):
        return {"acquisition_url": lead}
    repo = "Libre-Franklin" if family == "LibreFranklin" else "Libre-Baskerville"
    if compact.startswith(family.lower()) and compact != (family + style).lower():
        return {"acquisition_url": f"https://github.com/impallari/{repo}"}
    folder = "fonts/TTF" if family == "LibreFranklin" else "fonts/ttf"
    base = f"https://raw.githubusercontent.com/impallari/{repo}/master"
    return {
        "acquisition_url": lead or f"https://github.com/impallari/{repo}",
        "url": f"{base}/{folder}/{family}-{style}.ttf",
        "license_url": f"{base}/OFL.txt",
        "postscript_name": f"{family}-{style}",
        "kind": "name_match" if compact.startswith(family.lower()) else "replacement",
    }
