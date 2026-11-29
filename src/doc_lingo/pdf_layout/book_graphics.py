"""Reconstruct supported book graphics; reject unsupported content without skipping."""

import xml.etree.ElementTree as ET

from .scribus_graphics import image_png, vector_origin, vector_svg

# Count clipping and group nodes too: they also become Scribus objects.
MAX_VECTOR_ELEMENTS = 1000
MAX_VECTOR_COMMANDS = 10000
RASTER_DPI = 288
MAX_RASTER_PIXELS = 64_000_000


def prepare_graphics(pdf_page, page, group, paths, evidence, root):
    import pymupdf

    number = page["pdf_page"]
    graphics = []
    for index, block in enumerate(group["blocks"]):
        if block["kind"] != "list_marker":
            continue
        rect = pymupdf.Rect(block["bbox"])
        members = set(block["fragment_ids"])
        # A marker crop may not silently include another text/image object.
        for obj in page["objects"]:
            if obj["id"] not in members and rect.intersects(pymupdf.Rect(obj["source"]["bbox"])):
                raise ValueError("A list symbol overlaps other content and cannot be isolated.")
        if any(
            "rect" in path
            and path["type"] not in {"clip", "group"}
            and rect.intersects(pymupdf.Rect(path["rect"]))
            for path in paths
        ):
            raise ValueError("A list symbol overlaps a graphic and cannot be isolated.")
        name = f"assets/page-{number}-marker-{index}.png"
        pdf_page.get_pixmap(clip=rect, matrix=pymupdf.Matrix(4, 4), alpha=True).save(root / name)
        graphics.append({"kind": "image", "file": name, "bbox": block["bbox"], "id": block["id"]})
    for index, obj in enumerate(page["objects"]):
        if obj["kind"] == "image":
            name = f"assets/page-{number}-image-{index}.png"
            (root / name).write_bytes(image_png(evidence, obj))
            graphics.append(
                {"kind": "image", "file": name, "bbox": obj["source"]["bbox"], "id": obj["id"]}
            )
    clips = {}
    vectors = []
    for index, path in enumerate(paths):
        level = path.get("level", 0)
        clips = {key: clip for key, clip in clips.items() if key < level}
        if path["type"] == "clip":
            clips[level] = path
            continue
        if path["type"] not in {"f", "s", "fs"} or path.get("dashes", "[] 0") != "[] 0":
            raise ValueError("A drawing group or dashed path is not supported yet.")
        box = path["rect"]
        pad = max((path.get("width") or 0) / 2, 0.01)
        box = [box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad]
        content = ET.fromstring(vector_svg(path, list(clips.values()), box))
        # Clip IDs must remain unique when independent SVG trees are combined.
        for node in content.iter():
            if "id" in node.attrib:
                node.set("id", f"p{index}-" + node.attrib["id"])
            if "clip-path" in node.attrib:
                node.set("clip-path", node.attrib["clip-path"].replace("url(#", f"url(#p{index}-"))
        vectors.append((box, vector_origin(path), content))
    if vectors:
        box = [
            min(v[0][0] for v in vectors),
            min(v[0][1] for v in vectors),
            max(v[0][2] for v in vectors),
            max(v[0][3] for v in vectors),
        ]
        x, y, right, bottom = box
        svg = ET.Element(
            "{http://www.w3.org/2000/svg}svg",
            {
                "width": f"{right - x}pt",
                "height": f"{bottom - y}pt",
                "viewBox": f"{x} {y} {right - x} {bottom - y}",
            },
        )
        for _, _, content in vectors:
            svg.extend(content)
        name = f"assets/page-{number}-vectors.svg"
        (root / name).write_bytes(ET.tostring(svg, encoding="utf-8", xml_declaration=True))
        elements = sum(1 for _ in svg.iter())
        commands = sum(len(path.get("items", [])) for path in paths)
        graphic = {
            "kind": "vector",
            "file": name,
            "bbox": box,
            "placement_origin": [min(v[1][0] for v in vectors), min(v[1][1] for v in vectors)],
            "id": f"vectors-{number}",
        }
        if elements > MAX_VECTOR_ELEMENTS or commands > MAX_VECTOR_COMMANDS:
            # Render only the reconstructed vector layer, never a PDF page crop:
            # underlying text and images must not be baked in or duplicated.
            import math

            content = (root / name).read_bytes()
            with pymupdf.open(stream=content, filetype="svg") as drawing:
                width, height = drawing[0].rect.width, drawing[0].rect.height
                scale = min(RASTER_DPI / 72, math.sqrt(MAX_RASTER_PIXELS / (width * height)))
                raster = f"assets/page-{number}-vectors.png"
                drawing[0].get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=True).save(
                    root / raster
                )
            graphic.update(
                {
                    "kind": "image",
                    "file": raster,
                    "vector_source": name,
                    "rasterization": {
                        "elements": elements,
                        "commands": commands,
                        "dpi": round(scale * 72, 2),
                        "reason": "Complex vector layer rasterized to reduce Scribus object count",
                    },
                }
            )
        graphics.append(graphic)
    return graphics
