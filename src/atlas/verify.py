"""Compare reported values locally. The model chooses a question, never a score or verdict."""

import operator
from decimal import Decimal

from .schema import key, Row, Claim, Paper, Table, Result, Comparison

OPS = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le, "==": operator.eq}


def row_matches(row: Row, name: str, group: str) -> bool:
    return key(row.name) == key(name) and (not group or key(row.group) == key(group))


def resolve(table: Table, claim: Claim) -> tuple[int, int] | None:
    sides = [(claim.left, claim.left_group), (claim.right, claim.right_group)]
    matches = [[i for i, row in enumerate(table.rows) if row_matches(row, name, group)] for name, group in sides]

    if any(len(indices) != 1 for indices in matches):
        return None

    left, right = (indices[0] for indices in matches)

    if left == right:
        return None

    return left, right


def verify(paper: Paper, claim: Claim) -> Result:
    compare = OPS[claim.op]
    wanted = {key(name) for name in claim.columns}
    numbers = {key(n) for n in claim.tables}
    metric = key(claim.metric)
    seen: dict[str, set[str]] = {}
    cells: list[Comparison] = []
    gaps: list[str] = []

    for table in paper.tables:
        if numbers and key(table.number) not in numbers:
            continue

        candidates = [
            i
            for i, col in enumerate(table.columns)
            if (key(col.name) in wanted if wanted else not col.aggregate) and (not metric or key(col.metric) == metric)
        ]

        if not candidates:
            continue

        pair = resolve(table, claim)
        if pair is None:
            present = {key(row.name) for row in table.rows}
            if numbers or {key(claim.left), key(claim.right)} <= present:
                gaps.append(f"Table {table.number}: select two unambiguous rows and their settings.")
            continue

        left, right = pair
        lrow, rrow = table.rows[left], table.rows[right]

        if key(lrow.group) != key(rrow.group) and not (claim.left_group and claim.right_group):
            gaps.append(f"Table {table.number}: specify both evaluation settings.")
            continue

        observed = seen.setdefault(key(table.number), set())

        for index in candidates:
            col = table.columns[index]
            observed.add(key(col.name))
            a, b = lrow.values[index], rrow.values[index]

            if a is None or b is None:
                gaps.append(f"Table {table.number}: missing value for {col.name} ({col.metric}).")
                continue

            cells.append(
                Comparison(
                    table_id=table.id,
                    table=table.number,
                    page=table.page,
                    name=col.name,
                    metric=col.metric,
                    left=a,
                    right=b,
                    delta=a - b,
                    passed=compare(a - b, claim.margin),
                    left_index=left,
                    right_index=right,
                    column_index=index,
                )
            )

    for number in claim.tables:
        observed = seen.get(key(number))
        if not observed:
            gaps.append(f"Table {number}: no matching comparison.")
            continue

        for name in claim.columns:
            if key(name) not in observed:
                gaps.append(f"Table {number}: missing column {name}.")

    if not numbers:
        available = set().union(*seen.values())
        for name in claim.columns:
            if key(name) not in available:
                gaps.append(f"Column {name}: unavailable in the selected results.")

    if not cells and not gaps:
        gaps.append("No aligned observations were found. Check row names, settings and metric.")

    verdict = "insufficient"
    mean = None

    if cells and claim.quantifier == "mean":
        units = {(cell.table, key(cell.metric)) for cell in cells}

        if len(units) != 1:
            gaps.append("Choose one table and one metric for an unweighted mean.")
        elif not gaps:
            total = sum((cell.delta for cell in cells), Decimal(0))
            mean = total / len(cells)
            verdict = "supported" if compare(total, claim.margin * len(cells)) else "refuted"
    elif cells:
        # A witness settles an existential claim. A counterexample settles a universal one.
        if claim.quantifier == "any":
            if any(cell.passed for cell in cells):
                verdict = "supported"
            elif not gaps:
                verdict = "refuted"
        elif any(not cell.passed for cell in cells):
            verdict = "refuted"
        elif not gaps:
            verdict = "supported"

    return Result(claim=claim, verdict=verdict, cells=cells, gaps=list(dict.fromkeys(gaps)), mean_delta=mean)
