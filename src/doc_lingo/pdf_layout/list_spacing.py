"""Remove only evidenced list-prefix spacing artifacts from derived layout."""

from .grouping import _marker


def _painted_space(char, source, traces):
    matches = [
        c
        for trace in traces
        if trace.get("font") == source.get("font")
        for c in trace["chars"]
        if all(abs(c[2][axis] - char["origin"][axis]) <= 0.01 for axis in (0, 1))
        and all(abs(c[3][axis] - char["bbox"][axis]) <= 0.01 for axis in (0, 2))
    ]
    return bool(matches) and all(0 <= c[0] <= 0x10FFFF and chr(c[0]).isspace() for c in matches)


def _trim_control_prefix(fragment, traces):
    source = fragment["source"]
    chars = source.get("chars", [])
    count = 0
    for char in chars:
        if ord(char["c"]) >= 32 or char["c"].isspace():
            break
        count += 1
    if not 0 < count < len(chars) or "".join(c["c"] for c in chars) != fragment["text"]:
        return fragment, []
    if any(
        abs(c["origin"][axis] - chars[count]["origin"][axis]) > 0.01
        for c in chars[:count]
        for axis in (0, 1)
    ):
        return fragment, []
    if not all(_painted_space(c, source, traces) for c in chars[:count]):
        return fragment, []
    kept = chars[count:]
    derived = {
        **source,
        "chars": kept,
        "origin": kept[0]["origin"],
        "bbox": [
            min(c["bbox"][0] for c in kept),
            min(c["bbox"][1] for c in kept),
            max(c["bbox"][2] for c in kept),
            max(c["bbox"][3] for c in kept),
        ],
    }
    return {**fragment, "text": "".join(c["c"] for c in kept), "source": derived}, chars[:count]


def normalize_list_spacing(page, traces):
    removed = set()
    replacements = {}
    repairs = []
    fragments = [obj for obj in page["objects"] if obj["kind"] == "text_fragment"]
    for index, marker in enumerate(fragments):
        if not _marker(marker) or marker["direction"] != [1, 0] and marker["direction"] != (1, 0):
            continue
        prefix = []
        following = None
        for obj in fragments[index + 1 :]:
            if (obj["engine_block"], obj["engine_line"]) != (
                marker["engine_block"],
                marker["engine_line"],
            ):
                break
            if not obj["text"].strip() or all(ord(c) < 32 for c in obj["text"]):
                prefix.append(obj)
            else:
                following = obj
                break
        if not following:
            continue
        following, trimmed = _trim_control_prefix(following, traces)
        if trimmed:
            replacements[following["id"]] = following
            repairs.append(
                {
                    "fragment_id": following["id"],
                    "removed_prefix": trimmed,
                    "text": following["text"],
                }
            )
        start = following["source"]["origin"]
        for obj in prefix:
            source = obj["source"]
            chars = source.get("chars", [])
            if not chars:
                continue
            synthetic_gap = all(c.get("synthetic") and c["c"].isspace() for c in chars)
            if synthetic_gap and source["bbox"][2] <= start[0] + 0.01:
                removed.add(obj["id"])
                continue
            # Never erase arbitrary controls: require the painted PDF character
            # at the same font/origin to be whitespace overlapping the next text.
            if not all(ord(c["c"]) < 32 and not c["c"].isspace() for c in chars):
                continue
            if any(abs(c["origin"][axis] - start[axis]) > 0.01 for c in chars for axis in (0, 1)):
                continue
            if all(_painted_space(c, source, traces) for c in chars):
                removed.add(obj["id"])
    return {
        **page,
        "objects": [
            replacements.get(o["id"], o) for o in page["objects"] if o["id"] not in removed
        ],
        "list_spacing_repairs": repairs,
    }, sorted(removed)
