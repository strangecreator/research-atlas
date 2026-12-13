"""Produce a short, reproducible explanation of every numerical verdict."""

import re
from decimal import Decimal

from .search import SearchResults
from .schema import Claim, Paper, Result

OP = {">=": "≥", "<=": "≤", "==": "=", "<": "<", ">": ">"}
LABELS = {
    "supported": ("Supported", "Подтверждено"),
    "refuted": ("Refuted", "Опровергнуто"),
    "insufficient": ("Insufficient evidence", "Недостаточно данных"),
}


def russian(text: str) -> bool:
    return bool(re.search("[а-яА-ЯёЁ]", text))


def inline(text: str) -> str:
    return re.sub(r"([\\\[\]()*_])", r"\\\1", " ".join(text.split()))


def reference(paper: Paper, page: int, ru: bool, table: str = "") -> str:
    link = paper.source or f"http://127.0.0.1:8765/api/papers/{paper.id}/pdf"
    label = ("табл. " if ru else "Table ") + table + ", " if table else ""
    label += ("с. " if ru else "p. ") + str(page)
    return f"[{label}]({link}#page={page})"


def formula(claim: Claim, ru: bool) -> str:
    left = claim.left + (f" ({claim.left_group})" if claim.left_group else "")
    right = claim.right + (f" ({claim.right_group})" if claim.right_group else "")
    delta = f"{inline(left)} − {inline(right)}"

    if claim.quantifier == "mean":
        delta = ("Среднее" if ru else "Mean") + f"({delta})"
    elif claim.quantifier == "any":
        delta = ("Хотя бы один раз " if ru else "At least once ") + delta
    else:
        delta = ("В каждом случае " if ru else "In every case ") + delta

    return f"{delta} {OP[claim.op]} {claim.margin:f}"


def verification(result: Result, paper: Paper, ru: bool) -> str:
    claim, cells = result.claim, result.cells
    count, passed = len(cells), sum(cell.passed for cell in cells)
    title = LABELS[result.verdict][ru]
    test = "Проверка" if ru else "Test"
    lines = [f"**{title}.** {test} · {formula(claim, ru)}."]

    if cells:
        numbers = list(dict.fromkeys(c.table for c in cells))
        plural = len(numbers) > 1
        table = ("Таблицы" if plural else "Таблица") if ru else ("Tables" if plural else "Table")
        scope = f"{table} {', '.join(numbers)}."

        if ru:
            lines.append(f"{scope} Условие выполнено в **{passed} из {count}**. Исключений — **{count - passed}**.")
        else:
            lines.append(f"{scope} **{passed} of {count}** comparisons passed. **{count - passed}** failed.")

    if result.mean_delta is not None:
        mean = result.mean_delta.quantize(Decimal("0.001"))
        lines.append(("Средняя разность" if ru else "Mean difference") + f" Δ = **{mean:+f}**.")

    def priority(cell):
        if claim.op == "==":
            difference = -abs(cell.delta - claim.margin)
        else:
            difference = cell.delta if claim.op in (">", ">=") else -cell.delta

        return (cell.passed, difference) if claim.quantifier != "any" else (not cell.passed, -difference)

    decisive = sorted(cells, key=priority)
    if decisive:
        examples = []
        for cell in [c for c in decisive if c.passed == decisive[0].passed][:3]:
            source = reference(paper, cell.page, ru, cell.table)
            dimension = inline(cell.name) + (" · " + inline(cell.metric) if cell.metric != "score" else "")
            examples.append(f"- **{dimension}** · {cell.left} − {cell.right} = {cell.delta:+f} ({source})")

        lines.append("\n".join(examples))

    if result.gaps:
        lines.append(("Пробелы в данных. " if ru else "Missing evidence. ") + " ".join(map(inline, result.gaps[:3])))

    return "\n\n".join(lines)


def outline(paper: Paper, ru: bool) -> str:
    title = inline(paper.title)
    size = paper.summary()

    if ru:
        summary = f"Страниц — {size['pages']}. Распознано таблиц — {size['tables']}."
        instruction = "Откройте раздел или таблицу в панели Atlas. Можно задать вопрос по тексту или сравнить две строки."
    else:
        summary = f"{size['pages']} pages and {size['tables']} detected tables."
        instruction = "Open a section or table in the Atlas panel. Ask about the text or compare two rows."

    sections = [f"- {inline(s.title)} ({reference(paper, s.page, ru)})" for s in paper.sections if s.level == 1][:6]
    return "\n\n".join(part for part in (f"**{title}**", summary, "\n".join(sections), instruction) if part)


def search_report(results: SearchResults, ru: bool) -> str:
    if results.notice:
        return results.notice + f" [Open search]({results.link})"

    items = [f"{i}. [{inline(hit.title)}]({hit.url})" for i, hit in enumerate(results.hits, 1)]
    instruction = "Выберите статью в Atlas или напишите «Открой результат 1»." if ru else "Choose a paper in Atlas or say “Open result 1”."
    return "\n".join(items) + "\n\n" + instruction
