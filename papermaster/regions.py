"""Locate visual evidence in unrotated page coordinates and render the original."""
from contextlib import redirect_stdout
import math
from pathlib import Path
import re
import sys
import tempfile

import pymupdf as fitz

from .structure import CAPTION, EQUATION, references


def bounds(page):
    return page.rect * page.derotation_matrix


def coordinates(rect):
    return [round(v, 2) for v in rect]


def intersects_column(a, b):
    return min(a.x1, b.x1) - max(a.x0, b.x0) > 0.25 * min(a.width, b.width)


def equations(page, boxes):
    words = page.get_text("words")
    labels = [(fitz.Rect(word[:4]), word[4]) for word in words if EQUATION.fullmatch(word[4])]
    remaining = [(r, label) for r, label in labels if not any(box.intersects(r) for box in boxes)]
    if remaining:
        # Mathematical fonts can split one equation across many adjacent blocks.
        runs = [(fitz.Rect(b[:4]), b[4]) for b in words]
        for r, label in remaining:
            mid = (r.y0+r.y1)/2
            line = sorted(((b, s) for b, s in runs if b.y0 <= mid <= b.y1
                           and b.height < 2.5*r.height and b.x1 <= r.x1+2), key=lambda pair: -pair[0].x1)
            if not line or not line[0][1].endswith(label):
                continue
            box, text = fitz.Rect(line[0][0]), line[0][1]
            for b, s in line[1:]:
                if box.x0-b.x1 > (80 if text == label else 12):
                    break
                box |= b
                text = s + " " + text
            if re.search(r"[=≤≥≈∑∫]", text) and not re.search(r"[a-z]{3,}\s+[a-z]{3,}", text):
                boxes.append(box)
    for box in boxes:
        numbers = sorted(((r.y0 + r.y1) / 2, label) for r, label in labels
                         if box.y0-2 <= (r.y0+r.y1)/2 <= box.y1+2 and abs(r.x1-box.x1) < 12)
        if not numbers:
            yield box, None
            continue
        top = box.y0
        for i, (y, label) in enumerate(numbers):
            bottom = (y + numbers[i+1][0])/2 if i+1 < len(numbers) else box.y1
            yield fitz.Rect(box.x0, top, box.x1, bottom), label
            top = bottom


def linked_regions(identifier, pdf, rows, parts_on, part, query=None):
    """Resolve explicit references only when a matching original region exists."""
    explicit = set(references(query or ""))
    wanted = explicit.copy() or set(references(part["text"]))
    if not wanted and query is None:
        return []
    result = []
    for row in sorted(rows, key=lambda r: abs(part["page"]-r["number"])):
        number = row["number"]
        if number != part["page"] and not any(
                (CAPTION.match(line) or line.rstrip().endswith((")", "）"))) and wanted.intersection(references(line))
                for line in row["text"].splitlines()):
            continue
        for region in regions(identifier, pdf[number-1], parts_on(number)):
            label = region.get("label", "")
            keys = wanted.intersection(references(label))
            inside = (number == part["page"] and
                      (region.get("caption_block") == part["block_id"] or contains_block(region, part)))
            if keys or inside and not explicit:
                result.append({k: region[k] for k in ("region_id", "kind", "label") if k in region} | {"page": number})
                wanted -= keys
        if query is not None or not wanted:
            break
    return result


def contains_block(region, part):
    if not part["bbox"]:
        return False
    box = fitz.Rect(part["bbox"])
    return (box & fitz.Rect(region["bbox"])).get_area() > .85*box.get_area()


def graphics(page):
    """Collect image panels and vector drawings, excluding full-page scans."""
    area = bounds(page)
    shapes = [fitz.Rect(im["bbox"]) for im in page.get_image_info()]
    shapes.extend(page.cluster_drawings())
    return [r for r in shapes if r.width >= 24 and r.height >= 14 and r.get_area() < .90*area.get_area()]


def ruled_table(page, caption):
    # A vector-only table can have horizontal rules and no embedded characters.
    segments = [fitz.Rect(box) for kind, box in page.get_bboxlog() if kind.endswith("path")
                and box[3]-box[1] < 2 and box[2]-box[0] > 8 and box[1] >= caption.y1-1]
    rules = []
    for segment in sorted(segments, key=lambda r: (round(r.y0), r.x0)):
        if rules and abs(rules[-1].y0-segment.y0) < 1 and segment.x0 <= rules[-1].x1+2:
            rules[-1] |= segment
        else:
            rules.append(segment)
    rules = [r for r in rules if r.width > 70 and intersects_column(r, caption)]
    if not rules or rules[0].y0 - caption.y1 > 60:
        return None
    box = fitz.Rect(rules[0])
    for previous, rule in zip(rules, rules[1:]):
        if rule.y0-previous.y1 > 85:
            break
        if abs(rule.x0-box.x0) < 8 and abs(rule.x1-box.x1) < 8:
            box |= rule
    return box if box.height >= 12 else None


def regions(identifier, page, parts):
    """Run the local layout model only for a requested page."""
    layout = []
    if page.get_text("words"):
        with redirect_stdout(sys.stderr):
            import pymupdf.layout
            page.get_layout(return_raw=True)
        layout = [(b["class_name"], fitz.Rect(b["group_bbox"])) for b in page.layout_information]
    tables = [r for kind, r in layout if kind == "table"]
    pictures = [r for kind, r in layout if kind == "picture" and r.height >= 14]
    panels = graphics(page)
    result = []

    def add(kind, box, label=None, caption=None):
        box = box & bounds(page)
        if box.is_empty:
            return
        item = {"kind": kind, "bbox": coordinates(box)}
        if label:
            item["label"] = label
        if caption:
            item["caption"] = caption["text"]
            item["caption_block"] = caption["block_id"]
            item["caption_bbox"] = caption["bbox"]
        result.append(item)

    captions = []
    for part in parts:
        match = CAPTION.match(part["text"])
        if not match or not part["bbox"]:
            continue
        if re.match(r"^\s+(?:shows?|provides?|lists?|summarizes?|presents?|is|compares?)\b",
                    part["text"][match.end():]):
            continue
        kind = "table" if match[1].lower().startswith(("tab", "表")) else "figure"
        captions.append((kind, fitz.Rect(part["bbox"]), match[0], part))

    for kind, rect, label, part in captions:
        if kind != "table":
            continue
        nearby = [b for b in tables if (-40 <= b.y0-rect.y1 <= 70 or -4 <= rect.y0-b.y1 <= 32)
                  and intersects_column(b, rect)]
        if nearby:
            table = min(nearby, key=lambda r: min(abs(r.y0-rect.y1), abs(rect.y0-r.y1)))
            tables.remove(table)
        else:
            table = ruled_table(page, rect)
        if table:
            add(kind, table, label, part)

    for kind, rect, label, part in captions:
        if kind != "figure":
            continue
        # A timeline may be classified as a table. The author's figure label takes precedence.
        candidates = pictures + panels + tables
        nearby = [r for r in candidates if -4 <= rect.y0-r.y1 <= 40 and intersects_column(r, rect)]
        if not nearby:
            continue
        box = fitz.Rect(min(nearby, key=lambda r: abs(r.y1-rect.y0)))
        for r in sorted(candidates, key=lambda b: -b.y1):
            if rect.y0+4 >= r.y1 >= box.y0-24 and intersects_column(r, rect | box):
                box |= r
        pictures = [r for r in pictures if not box.intersects(r)]
        tables = [r for r in tables if not box.intersects(r)]
        panels = [r for r in panels if not box.intersects(r)]
        add(kind, box, label, part)

    for table in tables:
        add("table", table)
    for picture in pictures:
        add("figure", picture)
    for image in page.get_image_info():
        rect = fitz.Rect(image["bbox"])
        if (.04 < rect.get_area()/bounds(page).get_area() < .9
                and not any(rect.intersects(fitz.Rect(v["bbox"])) for v in result)):
            add("figure", rect)
    for box, label in equations(page, [r for kind, r in layout if kind == "formula"]):
        add("formula", box, label)
    result.sort(key=lambda item: (item["bbox"][1], item["bbox"][0], item["kind"]))
    for i, item in enumerate(result, 1):
        item["region_id"] = f"{identifier}:page:{page.number+1}:region:{i}"
        if item["kind"] == "formula":
            box = fitz.Rect(item["bbox"])
            prose = [(fitz.Rect(p["bbox"]), p["block_id"]) for p in parts
                     if p["bbox"] and p["kind"] == "paragraph" and len(p["text"]) >= 40
                     and intersects_column(box, fitz.Rect(p["bbox"]))]
            above = [(r.y1, key) for r, key in prose if r.y1 <= box.y0+2]
            below = [(r.y0, key) for r, key in prose if r.y0 >= box.y1-2]
            if above:
                item["before_block"] = max(above)[1]
            if below:
                item["after_block"] = min(below)[1]
    return result


def row_groups(page, rect, rows, cells):
    """Report centered labels across ruled row groups without filling blank cells."""
    dividers = sorted({round(b[1]) for kind, b in page.get_bboxlog() if kind.endswith("path")
                       and b[3]-b[1] < 2 and b[0] <= rect.x0+5 and b[2] >= rect.x1-5
                       and rect.y0 < b[1] < rect.y1})
    groups = []
    for start, stop in zip(dividers, dividers[1:] + [rect.y1]):
        band = [i for i, row in enumerate(rows) if start < (row.bbox[1]+row.bbox[3])/2 < stop]
        labels = [i for i in band if cells[i][0]]
        if len(labels) == 1 and labels[0] not in (band[0], band[-1]):
            groups.append({"first_row": band[0]+1, "last_row": band[-1]+1,
                           "label_row": labels[0]+1, "label": cells[labels[0]][0]})
    return groups


def table_data(page, rect):
    with redirect_stdout(sys.stderr):
        tables = page.find_tables(union=True).tables
    for table in tables:
        area = fitz.Rect(table.bbox)
        if (rect & area).get_area() > .65 * max(area.get_area(), rect.get_area()):
            cells = table.extract()
            return {"cells": cells, "row_groups": row_groups(page, area, table.rows, cells)}
    return {"cells": [], "row_groups": []}


def render(page, output, *, clip=None, region=None):
    """Rasterize only the requested physical page or region with a bounded image size."""
    if page is None:
        raise ValueError("This document has no managed PDF.")
    area = bounds(page)
    result = {"page": page.number+1, "rotation": page.rotation}
    if region:
        result.update(region)
        box = fitz.Rect(region["bbox"])
        if region["kind"] == "table":
            result.update(table_data(page, box))
        if "caption_bbox" in region:
            box |= fitz.Rect(region["caption_bbox"])
        pad = 1 if region["kind"] == "formula" else 5
        area &= box + (-5, -pad, 5, pad)
    elif clip is not None:
        if not all(math.isfinite(v) for v in clip) or not area.contains(fitz.Rect(clip)) or fitz.Rect(clip).is_empty:
            raise ValueError("Use a nonempty rectangle inside the unrotated page in points.")
        area = fitz.Rect(clip)
    scale = min(3 if region or clip else 2, 4096 / max(area.width, area.height))
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=area * page.rotation_matrix, alpha=False)
    if output:
        path = Path(output).expanduser().resolve()
        if path.suffix.lower() != ".png":
            raise ValueError("Choose an output file ending in .png.")
        stream = path.open("xb")
    else:
        stream = tempfile.NamedTemporaryFile(prefix="papermaster-", suffix=".png", delete=False)
    with stream:
        stream.write(pix.tobytes("png"))
    return result | {"image": str(stream.name), "clip": coordinates(area),
                     "width": pix.width, "height": pix.height}
