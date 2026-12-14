"""Read tables with a separate caption number and horizontal rules, including two-column layouts."""

import re
from decimal import Decimal
from typing import NamedTuple
from itertools import pairwise
from unicodedata import normalize
from statistics import median, mode

from pdfplumber.utils import extract_words, cluster_objects

from .schema import Row, Table, Column

NUMBER = re.compile(r"(?:Table|Таблица)\s+([IVXLCDM]+|[SA]?\d+)\s*[.:]?", re.I)
VALUE = re.compile(r"([-+]?\d*\.?\d+%?)(?:\s*±\s*(\d*\.?\d+%?))?|[-–—]+|N/A")
SETTING = re.compile(r"(?:#?frames?(?: number| no\.?)?|tok\./fr\.|#?params|#?tokens?)", re.I)


class Cell(NamedTuple):
    text: str
    left: float
    top: float
    right: float
    bottom: float

    @property
    def center(self):
        return (self.left + self.right) / 2

    def box(self, width, height):
        return tuple(round(n, 6) for n in (self.left / width, self.top / height, self.right / width, self.bottom / height))


def grid(chars: list[dict]) -> list[list[Cell]]:
    """Cluster by baseline, then separate columns at gaps wider than a normal word space."""
    words = extract_words(chars, x_tolerance=1.15, y_tolerance=1.4)
    rows = []

    for line in cluster_objects(words, "bottom", 1.5):
        cells = []

        for word in sorted(line, key=lambda w: w["x0"]):
            text = normalize("NFKC", word["text"]).replace("−", "-")
            cell = Cell(text, word["x0"], word["top"], word["x1"], word["bottom"])

            if cells and cell.left - cells[-1].right < 0.6 * word["height"]:
                prev = cells.pop()
                cell = Cell(f"{prev.text} {text}", prev.left, min(prev.top, cell.top), cell.right, max(prev.bottom, cell.bottom))

            cells.append(cell)

        # A detached digit below a radical is its argument. Superscript footnotes stay outside the data rows.
        if len(cells) == 1 and cells[0].text.isdigit() and rows:
            for i, prev in enumerate(rows[-1]):
                if prev.text.endswith("√") and abs(prev.right - cells[0].left) < 1 and 0 < cells[0].top - prev.top < 6:
                    rows[-1][i] = prev._replace(text=prev.text + cells[0].text, right=cells[0].right)
            continue

        rows.append(cells)

    return rows


def headers(lines, centers, rules) -> list[Column]:
    """Project stacked labels and spanning headings onto the centers of the score columns."""
    labels = [[] for _ in centers]

    # A full-width rule under the bottom row separates headers from data.
    rules = [edge for edge in rules if lines and edge["top"] < lines[-1][0].top]
    for line in lines:
        for cell in line:
            if cell.center < centers[0] - 5 or VALUE.fullmatch(cell.text):
                continue

            nearest = min(range(len(centers)), key=lambda i: abs(centers[i] - cell.center))
            span = [nearest]

            # Short rules below a label mark its subcolumns.
            for edge in rules:
                if 0 <= edge["top"] - cell.bottom <= 5 and abs((edge["x0"] + edge["x1"]) / 2 - cell.center) < 3:
                    span = [i for i, x in enumerate(centers) if edge["x0"] <= x <= edge["x1"]] or span
                    break
            else:
                for i, (left, right) in enumerate(pairwise(centers)):
                    if abs((left + right) / 2 - cell.center) < (right - left) * 0.12:
                        span = [i, i + 1]
                        break

            for i in span:
                labels[i].append((cell.text, len(span) > 1))

    columns = []
    for parts in labels:
        name = " ".join(text for text, _ in parts)
        metric = "score"

        if any(group for _, group in parts) and not parts[-1][1]:
            name = " ".join(text for text, group in parts if group)
            metric = " ".join(text for text, group in parts if not group)

        columns.append(Column(name=name, metric=metric))

    return columns


def read_grid(page, region, number, caption, rules) -> Table | None:
    width, height = float(page.width), float(page.height)
    chars = [
        c
        for c in page.chars
        if region.left <= (c["x0"] + c["x1"]) / 2 <= region.right and region.top < (c["top"] + c["bottom"]) / 2 < region.bottom
    ]
    lines = grid(chars)
    candidates = {}
    for i, line in enumerate(lines):
        count = 0
        for cell in line[:0:-1]:
            if not VALUE.fullmatch(cell.text):
                break
            count += 1

        if count:
            candidates[i] = count

    if len(candidates) < 2:
        return None

    # Row labels can span multiple rows. Align the numeric suffix, independent of the number of descriptors.
    count = mode(candidates.values())
    records = [lines[i] for i, n in candidates.items() if n >= count]
    if len(records) < 2:
        return None

    start = next(i for i, n in candidates.items() if n >= count)
    centers = [median(line[j].center for line in records) for j in range(-count, 0)]
    columns = headers(lines[:start], centers, rules)
    settings = []

    while columns and SETTING.fullmatch(columns[0].name):
        label = columns.pop(0).name.lower()
        settings.append((centers.pop(0), "frames" if "frame" in label else label))

    if not columns or any(not c.name for c in columns):
        return None

    count = len(columns)

    # A descriptor present only at the start of each block spans the rows below it.
    grouped = len(records[0]) > min(map(len, records))
    rows = []
    group = ""

    for i, line in enumerate(lines):
        if len(line) == 1 and line[0].right < centers[0] and i + 1 in candidates:
            group = line[0].text
            continue

        if i < start or candidates.get(i, 0) < count:
            continue

        scores = line[-count:]
        if any(abs(c.center - x) > max(5, (c.right - c.left) / 2) for c, x in zip(scores, centers, strict=True)):
            continue

        parts = [c.text for c in line[:-count]]
        for j, cell in enumerate(line[:-count]):
            for x, setting in settings:
                if abs(cell.center - x) < 5:
                    parts[j] += f" {setting}"

        if grouped and len(parts) > 1 and abs(line[0].left - records[0][0].left) < 3:
            group = parts.pop(0)

        name = " · ".join(parts)
        values, spreads = [], []
        for cell in scores:
            value, spread = VALUE.fullmatch(cell.text).groups()
            values.append(Decimal(value.rstrip("%")) if value else None)
            spreads.append(spread)

        rows.append(
            Row(
                name=name,
                group=group,
                values=values,
                spreads=spreads if any(spreads) else [],
                boxes=[cell.box(width, height) for cell in scores],
                top=round(scores[0].top / height, 5),
            )
        )

    if len(rows) < 2:
        return None

    return Table(
        id=f"p{page.page_number}-{round(region.left)}-{round(region.top)}",
        number=number,
        page=page.page_number,
        caption=caption,
        columns=columns,
        rows=rows,
        box=region.box(width, height),
    )


def ruled_tables(page, lines, *, half=False) -> list[Table]:
    captions = [(i, m[1]) for i, line in enumerate(lines) if (m := NUMBER.fullmatch(line.text))]
    if not captions:
        return []

    rules = sorted((e for e in page.edges if e["orientation"] == "h"), key=lambda e: e["top"])
    tables = []

    for index, number in captions:
        label = lines[index]
        middle = (label.x + label.right) / 2
        if not half and abs(middle - page.width / 2) > 5:
            continue

        stop = next((lines[i].y for i, _ in captions if i > index), page.height)
        aligned = [e for e in rules if label.bottom < e["top"] < stop and e["width"] > 70 and abs((e["x0"] + e["x1"]) / 2 - middle) < 3]

        if not aligned or aligned[0]["top"] - label.bottom > 90:
            continue

        first = aligned[0]
        borders = [e for e in aligned if abs(e["width"] - first["width"]) < 2]
        if len(borders) < 3:
            continue

        caption = " ".join(line.text for line in lines[index + 1 :] if line.y < first["top"] - 2)
        region = Cell("", first["x0"], first["top"], first["x1"], borders[-1]["top"])
        if caption and (table := read_grid(page, region, number, caption, rules)):
            tables.append(table)

    return tables
