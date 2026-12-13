"""Align measurements by label and metric across rows and optionally a second paper."""

from typing import Literal
from decimal import Decimal, DecimalException

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .verify import row_matches
from .schema import key, Paper, Table
from .predicate import compile_condition


class Series(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    row: str = Field(min_length=1, max_length=160)
    group: str = ""
    source: Literal["paper", "reference"] = "paper"


class Scan(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    variables: dict[str, Series] = Field(min_length=1, max_length=6)
    condition: str = Field(min_length=3, max_length=400)
    tables: list[str] = Field(min_length=1, max_length=80)
    reference_table: str = ""
    metric: str = ""
    columns: list[str] = Field(default_factory=list, max_length=200)
    quantifier: Literal["list", "all", "any"] = "list"

    @model_validator(mode="after")
    def check_request(self):
        names = set(self.variables)

        if not names.issubset(set("abcdef")):
            raise ValueError("Use lowercase letters a to f for row identifiers.")

        compile_condition(self.condition, names)
        sources = {v.source for v in self.variables.values()}

        if "paper" not in sources or ("reference" in sources) != bool(self.reference_table):
            raise ValueError("The reference needs its own table number and at least one row from each paper.")

        if self.reference_table and len(self.tables) != 1:
            raise ValueError("Compare one table per paper at a time.")

        return self


class Location(BaseModel):
    paper_id: str
    table_id: str
    page: int
    table: str
    row_index: int
    column_index: int
    value: Decimal


class Observation(BaseModel):
    name: str
    metric: str
    table: str
    values: dict[str, Location]
    matched: bool


class Selection(BaseModel):
    scan: Scan
    rows: list[Observation]
    gaps: list[str]
    verdict: Literal["supported", "refuted", "insufficient", "complete", "partial"]


def aligned_columns(paper: Paper, number: str, series: dict[str, Series], scan: Scan):
    """Exclude any ambiguous observations, including repeated columns in a split table."""
    labels = {key(name) for name in scan.columns}
    tables = [t for t in paper.tables if key(t.number) == key(number)]
    found = {}
    ambiguous = set()
    gaps = []

    for table in tables:
        candidates = [
            (i, col)
            for i, col in enumerate(table.columns)
            if (not scan.metric or key(col.metric) == key(scan.metric)) and (key(col.name) in labels if labels else not col.aggregate)
        ]

        if not candidates:
            continue

        rows = locate_rows(table, series, gaps)

        if rows is None:
            continue

        for i, col in candidates:
            label = (key(col.name), key(col.metric))
            if label in found:
                ambiguous.add(label)
                continue

            measurements = {}
            for name, row_index in rows.items():
                value = table.rows[row_index].values[i]
                if value is None:
                    gaps.append(f"Table {number} · {col.name} ({col.metric}) has a missing value.")
                    break

                measurements[name] = Location(
                    paper_id=paper.id,
                    table_id=table.id,
                    page=table.page,
                    table=number,
                    row_index=row_index,
                    column_index=i,
                    value=value,
                )
            else:
                found[label] = (col, measurements)

    for label in sorted(ambiguous):
        found.pop(label)
        gaps.append(f"Table {number} repeats {label[0]} ({label[1]}).")

    if not found and not gaps:
        gaps.append(f"Table {number} has no matching measurements.")

    for name in scan.columns:
        if not any(label[0] == key(name) for label in found):
            gaps.append(f"Table {number} is missing {name}.")

    return found, gaps


def locate_rows(table: Table, series: dict[str, Series], gaps: list[str]) -> dict[str, int] | None:
    result = {}

    for name, ref in series.items():
        matches = [i for i, row in enumerate(table.rows) if row_matches(row, ref.row, ref.group)]

        if len(matches) != 1:
            gaps.append(f"Table {table.number} needs one distinct row for {ref.row} ({ref.group or 'all settings'}).")
            return None

        result[name] = matches[0]

    groups = {key(table.rows[i].group) for i in result.values()}

    if len(groups) > 1 and not all(s.group for s in series.values()):
        gaps.append(f"Specify the evaluation setting for each row in Table {table.number}.")
        return None

    if len(set(result.values())) < len(result):
        gaps.append(f"Two row identifiers in Table {table.number} resolve to the same score.")
        return None

    return result


def select(paper: Paper, scan: Scan, reference: Paper | None = None) -> Selection:
    test = compile_condition(scan.condition, set(scan.variables))
    primary = {k: v for k, v in scan.variables.items() if v.source == "paper"}
    secondary = {k: v for k, v in scan.variables.items() if v.source == "reference"}
    gaps, rows, other = [], [], {}

    if secondary:
        if reference is None or reference.id == paper.id:
            return Selection(scan=scan, rows=[], gaps=["Choose a second paper in the reader."], verdict="insufficient")

        other, gaps = aligned_columns(reference, scan.reference_table, secondary, scan)

    for number in dict.fromkeys(scan.tables):
        observations, missing = aligned_columns(paper, number, primary, scan)
        gaps.extend(missing)

        if secondary:
            for name, metric in sorted(observations.keys() ^ other.keys()):
                gaps.append(f"Only one of the selected papers reports {name} ({metric}).")

        for label, (col, values) in observations.items():
            if secondary:
                if label not in other:
                    continue

                values.update(other[label][1])

            try:
                match = test({name: entry.value for name, entry in values.items()})
            except DecimalException:
                gaps.append(f"Table {number} · {col.name} ({col.metric}) has an undefined result.")
                continue

            rows.append(Observation(name=col.name, metric=col.metric, table=number, values=values, matched=match))

    verdict = "insufficient"

    if rows:
        if scan.quantifier == "list":
            verdict = "partial" if gaps else "complete"
        elif scan.quantifier == "all" and not all(item.matched for item in rows):
            verdict = "refuted"
        elif scan.quantifier == "any" and any(item.matched for item in rows):
            verdict = "supported"
        elif not gaps:
            verdict = "supported" if scan.quantifier == "all" else "refuted"

    return Selection(scan=scan, rows=rows, gaps=list(dict.fromkeys(gaps)), verdict=verdict)
