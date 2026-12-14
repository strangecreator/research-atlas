"""Read text and rectangular results from PDFs, retaining the original page coordinates."""

import re
import hashlib
from io import BytesIO
from threading import Lock
from decimal import Decimal
from typing import NamedTuple
from unicodedata import normalize

import pdfplumber
import pypdfium2 as pdfium

from .ruled import NUMBER, ruled_tables
from .schema import key, Row, Paper, Table, Column, Section

MAX_BYTES = 30 * 1024 * 1024
MAX_PAGES = 100
RENDER_LOCK = Lock()

CAPTION = re.compile(r"^(?:Table|Таблица)\s*([SA]?\d+|[IVXLCDM]+)\s*[:.]\s*(.+)", re.I)
HEADER = re.compile(
    r"^(?:model|lang(?:uage)?|method|system|architecture|approach|tasks?|encoder|model name|baseline|type|модель|метод)\.?\s+", re.I
)
LANGUAGES = re.compile(r"^(?:[a-z]{2,3} ){3,}(?:[a-z]{2,3}|avg)$")
VALUE = r"(?:[+\-]?(?:\d+(?:\.\d+)?|\.\d+)%?|[-–—]+|N/A)"
CELL = re.compile(rf"^{VALUE}(?:/{VALUE})?$", re.I)
HEADLINE = re.compile(r"^(\d{1,2}(?:\.\d+){0,2}\.?|[A-J]\.?)\s+([A-ZА-Я][^.;!?]{1,82})$")
SUBSCRIPT = re.compile(r"^(?:base|large|small|tiny|xl|xxl|[0-9]+[mb])$", re.I)


class PDFError(ValueError):
    pass


class Line(NamedTuple):
    text: str
    x: float
    y: float
    right: float
    bottom: float
    chars: tuple = ()


def clean(text: str) -> str:
    return " ".join(normalize("NFKC", text).replace("−", "-").replace("\u0000", "").split())


def lines(region) -> list[Line]:
    data = region.extract_text_lines(x_tolerance=1.5, y_tolerance=3, return_chars=True)
    result = []
    for item in data:
        line = Line(clean(item["text"]), item["x0"], item["top"], item["x1"], item["bottom"], tuple(item["chars"]))

        # In some PDFs the superscript baseline splits one numerical row into three fragments.
        if len(result) >= 2 and SUBSCRIPT.fullmatch(result[-1].text):
            prefix, size = result[-2:]
            if abs(prefix.y - line.y) < 2 and prefix.right < line.x and len(prefix.text) < 40:
                line = line._replace(text=f"{prefix.text}-{size.text} {line.text}", x=prefix.x)
                del result[-2:]

        result.append(line)

    return result


def page_title(page) -> str:
    top = [line for line in lines(page) if line.y < page.height * 0.32 and len(line.text) >= 8]
    if not top:
        return ""

    first = max(top, key=lambda line: line.bottom - line.y)
    title = [first]
    for line in top[top.index(first) + 1 :]:
        if line.y - title[-1].bottom > 9 or abs((line.bottom - line.y) - (first.bottom - first.y)) > 1.5:
            break

        title.append(line)

    return " ".join(line.text for line in title)[:250]


def cell_boxes(line: Line, scores: list[str], width: float, height: float) -> list[tuple]:
    """Align the exact trailing score string to glyphs, including both halves of a paired metric."""
    if not line.chars:
        return []

    chars = [(text, char) for char in line.chars if (text := clean(char["text"]))]
    suffix = "".join(scores)
    content = "".join(text for text, _ in chars)

    if not content.endswith(suffix) or any(len(text) != 1 for text, _ in chars):
        return []

    offset = len(chars) - len(suffix)
    boxes = []
    for value in scores:
        parts = value.split("/") if value != "N/A" else [value]

        for part in parts:
            points = [char for _, char in chars[offset : offset + len(part)]]
            if not points:
                return []

            box = (
                min(c["x0"] for c in points) / width,
                min(c["top"] for c in points) / height,
                max(c["x1"] for c in points) / width,
                max(c["bottom"] for c in points) / height,
            )
            boxes.append(tuple(round(value, 6) for value in box))
            offset += len(part) + 1

        offset -= 1

    return boxes


def headings(data: list[Line], page: int) -> list[Section]:
    sections = []

    for line in data:
        if key(line.text) in {"abstract", "appendix", "references", "acknowledgments", "аннотация", "литература"}:
            sections.append(Section(title=line.text, page=page))
            continue

        match = HEADLINE.match(line.text)
        if page == 1 and match and match[1].isalpha() and match[1] != "A":
            continue

        if match and len(match[2].split()) <= 12 and len(match[1]) <= 8:
            if not re.search(r"[a-zа-я]{2}", match[2]) or match[2].startswith(("Question:", "Million ")):
                continue

            sections.append(Section(title=line.text, page=page, level=match[1].rstrip(".").count(".") + 1))

    return sections


def header(text: str) -> list[str]:
    if LANGUAGES.fullmatch(text):
        return text.split()

    if not HEADER.match(text):
        return []

    fields = HEADER.sub("", text).split()

    # Strip descriptor columns preceding the actual evaluation dimensions.
    while fields and fields[0].lower() in {"d", "#m", "#lg", "#lgs", "pretraining", "train", "data", "params", "#params"}:
        fields.pop(0)

    if len(fields) < 2 or len(fields) > 80 or any(CELL.fullmatch(word) for word in fields):
        return []

    return fields


def parse_row(text: str, width: int, descriptors: int = 0) -> tuple[str, list[str]] | None:
    tokens = re.sub(r"\s*/\s*", "/", text).split()

    if len(tokens) <= width + descriptors:
        return None

    scores = [value.rstrip("†‡∗*") for value in tokens[-width:]]
    if not all(CELL.fullmatch(value) for value in scores):
        return None

    label = " ".join(tokens[: -width - descriptors]).rstrip("†*‡ ")
    if not any(char.isalpha() for char in label) or len(label) > 120 or len(label.split()) > 16:
        return None

    return label, scores


def wrapped_label(data: list[Line], index: int) -> str:
    """A two-line label can straddle a single row of scores in the PDF reading order."""
    if not 0 < index < len(data) - 1:
        return ""

    before, scores, after = data[index - 1 : index + 2]
    if not (before.y < scores.y < before.bottom and scores.y < after.y < scores.bottom):
        return ""

    if max(before.right, after.right) >= scores.x or abs(before.x - after.x) > 3:
        return ""

    if not re.fullmatch(r"\([^()]{1,60}\)", after.text):
        return ""

    return f"{before.text} {after.text}"


def score(text: str) -> Decimal | None:
    return Decimal(text.rstrip("%")) if any(c.isdigit() for c in text) else None


def columns(labels: list[str], caption: str, records: list[tuple]) -> list[Column]:
    metric = "score"
    if re.search(r"\bacc(?:uracy)?\b", caption, re.I):
        metric = "ACC"
    elif re.search(r"\bF1\b", caption, re.I):
        metric = "F1"
    elif re.search(r"\bBLEU\b", caption, re.I):
        metric = "BLEU"

    result = []

    for index, name in enumerate(labels):
        if any("/" in values[index] and values[index] != "N/A" for _, _, values, _ in records):
            pair = ("1", "2")
            if re.search(r"F1(?: score)?\s*(?:/|and)\s*(?:EM|Exact Match)", caption, re.I):
                pair = ("F1", "EM")
            elif re.search(r"(?:EM|Exact Match)\s*(?:/|and)\s*F1", caption, re.I):
                pair = ("EM", "F1")
            description = re.fullmatch(r"(.+?)-?\((\w+)/(\w+)\)|(.+)-(m)/(mm)", name)

            if description:
                name, *pair = (value for value in description.groups() if value)

            result.extend(Column(name=name, metric=part) for part in pair)
        else:
            result.append(Column(name=name, metric=metric))

    return result


def detect_tables(data: list[Line], page: int, width: float, height: float, *, half: bool = False) -> list[Table]:
    captions = {i: match for i, line in enumerate(data) if (match := CAPTION.match(line.text))}
    results = []
    captions_below = None

    for index, start in enumerate(data):
        if not half and (start.x > width * 0.49 or start.right < width * 0.51):
            continue

        labels = header(start.text)
        if not labels or not captions:
            continue

        sublabels = []
        if index + 1 < len(data):
            lower = data[index + 1].text.split()

            if len(lower) == 2 * len(labels) and all(t in {"F1", "EM", "Acc", "P", "R"} for t in lower):
                sublabels = lower

        records = []
        group = ""
        descriptors = len(start.text.split()) - len(labels) - 1 if HEADER.match(start.text) else 0
        last = index

        for i in range(index + 1, len(data)):
            line = data[i]
            if i in captions or line.y - data[last].bottom > 40 or header(line.text):
                break

            parsed = parse_row(line.text, len(sublabels or labels), descriptors)
            if not parsed and not descriptors and (prefix := wrapped_label(data, i)):
                parsed = parse_row(f"{prefix} {line.text}", len(sublabels or labels))

            if parsed:
                label, values = parsed

                if i + 1 < len(data) and SUBSCRIPT.fullmatch(data[i + 1].text) and data[i + 1].y - line.y < 6:
                    base, separator, extra = label.partition(" (")
                    label = f"{base}-{data[i + 1].text}{separator}{extra}"

                setting = group
                if descriptors and start.text.lower().startswith("model train "):
                    setting = line.text[len(parsed[0]) :].strip("†*‡ ").split()[0]

                records.append((label, setting, values, line))
                last = i
            elif line.text.startswith(("Fine-tune ", "Translate ", "Train ", "Zero-shot ", "Few-shot ")):
                match = re.search(r"\(([^)]+)\)$", line.text)
                group = match[1] if match else line.text

        if len(records) < 2:
            continue

        def distance(caption_index, top=start.y, bottom=data[last].y):
            y = data[caption_index].y
            return min(abs(y - top), abs(y - bottom))

        previous = [n for n in captions if n < index]
        above = data[previous[-1] + 1 : index] if previous else []
        # A multi-line caption ends close to the header. A larger gap usually starts a new table.
        caption_above = (
            len(above) <= 7
            and start.y - data[index - 1].y <= 24
            and all(parse_row(r.text, 2) is None and not header(r.text) for r in above)
        )

        following = [n for n in captions if n > last]
        if captions_below is None:
            captions_below = not previous

        if captions_below and following:
            caption_index = following[0]
        elif previous and (LANGUAGES.fullmatch(start.text) or caption_above):
            caption_index = previous[-1]
        else:
            caption_index = min(captions, key=distance)

        if distance(caption_index) > 140:
            continue

        number, caption = captions[caption_index].groups()
        if sublabels:
            cols = [Column(name=labels[i // 2], metric=metric) for i, metric in enumerate(sublabels)]
        else:
            hints = data[index + 1].text
            if re.fullmatch(r"(?:\([\w./]+\) *)+", hints):
                cols = columns(labels, caption + " " + hints, records)
                units = re.findall(r"\(([\w./]+)\)", hints)
                if len(units) == len(labels):
                    for name, unit in zip(labels, units, strict=True):
                        if unit.lower().rstrip(".") == "acc":
                            for col in cols:
                                if col.name == name:
                                    col.metric = "ACC"
            else:
                cols = columns(labels, caption, records)

        paired = {j for _, _, scores, _ in records for j, value in enumerate(scores) if "/" in value and value != "N/A"}
        rows = []

        for name, setting, values, line in records:
            if not sublabels:
                values = ["-/-" if i in paired and value in {"-", "–", "—", "N/A"} else value for i, value in enumerate(values)]

            boxes = cell_boxes(line, values, width, height)
            values = [score(v) for value in values for v in (value.split("/") if value != "N/A" else [value])]

            if len(values) == len(cols):
                rows.append(Row(name=name, group=setting, values=values, top=round(line.y / height, 5), boxes=boxes))

        if len(rows) < 2:
            continue

        region = data[index : last + 1]
        box = (min(r.x for r in region) / width, start.y / height, max(r.right for r in region) / width, data[last].bottom / height)

        results.append(
            Table(
                id=f"p{page}-{round(start.x)}-{round(start.y)}",
                page=page,
                number=number,
                caption=caption,
                columns=cols,
                rows=rows,
                box=tuple(round(n, 5) for n in box),
            )
        )

    return results


def read_page(page) -> tuple[str, list[Section], list[Table]]:
    width, height = float(page.width), float(page.height)
    p = page.page_number
    data = lines(page)
    tables = detect_tables(data, p, width, height) + ruled_tables(page, data)
    sections = headings(data, p)

    # Read each column separately on two-column pages to avoid mixing unrelated sentences.
    middle = width / 2
    halves = [lines(page.crop((x, 0, x + middle, height))) for x in (0, middle)]
    split = [line for part in halves for line in part]
    crossing = [word for word in page.extract_words() if word["x0"] < middle < word["x1"]]
    two_columns = len(data) > 16 and len(crossing) < len(data) / 5 and all(len(part) > len(data) * 0.4 for part in halves)

    for part in halves:
        for table in detect_tables(part, p, width, height, half=True) + ruled_tables(page, part, half=True):
            if any(full.box[1] - 0.008 <= table.box[1] <= full.box[3] and full.box[2] - full.box[0] > 0.48 for full in tables):
                continue

            if not any(t.id == table.id for t in tables):
                tables.append(table)

    if two_columns:
        sections = headings(split, p)
    elif tables:
        sections = headings([line for line in split if not any(t.box[1] <= line.y / height <= t.box[3] for t in tables)], p)

    reading = split if two_columns and not tables else data
    if two_columns and tables:
        # Keep a full-width table intact above a pair of separately captioned columns.
        starts = [line.y for line in split if NUMBER.fullmatch(line.text) and abs(line.x - middle) > 30]
        if starts:
            boundary = min(starts)
            reading = [line for line in data if line.y < boundary] + [line for line in split if line.y >= boundary]

    # Standalone Roman captions follow the printed order (full width, then each column).
    if not all(re.fullmatch(r"[IVXLCDM]+", t.number) for t in tables):
        tables.sort(key=lambda t: t.box[1])

    text = "\n".join(line.text for line in reading)
    return re.sub(r"(?<=\w)-\n(?=[a-zа-я])", "", text), sections, tables


def parse_pdf(content: bytes, source: str = "", title: str = "") -> Paper:
    if len(content) > MAX_BYTES or b"%PDF-" not in content[:1024]:
        raise PDFError("Use a PDF of up to 30 MiB.")

    try:
        with pdfplumber.open(BytesIO(content)) as document:
            if not 1 <= len(document.pages) <= MAX_PAGES:
                raise PDFError(f"Choose a PDF with 1–{MAX_PAGES} pages.")

            title = clean(title or document.metadata.get("Title") or page_title(document.pages[0]))
            paper = Paper(id=hashlib.sha256(content).hexdigest()[:20], title=title, source=source, pages=[])

            for page in document.pages:
                text, sections, tables = read_page(page)
                paper.pages.append(text)
                for section in sections:
                    if paper.sections and paper.sections[-1].title == "References" and not section.title.startswith(("A ", "Appendix")):
                        continue

                    paper.sections.append(section)
                paper.tables.extend(tables)
                page.close()
    except PDFError:
        raise
    except Exception as exc:
        raise PDFError("Could not read the PDF. Try a text-based, unlocked version.") from exc

    if not any(page.strip() for page in paper.pages):
        raise PDFError("This document needs OCR. Import the version with a text layer.")

    if not title:
        paper.title = next(line for text in paper.pages for line in text.splitlines() if line.strip())[:160]

    paper.title = re.sub(r"(?<=[a-z])for (?=[A-Z])", " for ", paper.title)
    return paper


def render_page(content: bytes, number: int) -> bytes:
    # PDFium shares process state. Serialize its calls even when the API receives concurrent requests.
    with RENDER_LOCK, pdfium.PdfDocument(content) as document:
        page = document[number - 1]
        scale = min(2, 1800 / max(page.get_size()))
        bitmap = page.render(scale=scale)
        out = BytesIO()
        bitmap.to_pil().save(out, format="PNG")
        bitmap.close()
        page.close()

    return out.getvalue()
