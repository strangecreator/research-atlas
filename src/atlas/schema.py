"""Data exchanged between the PDF reader, agent, verifier and clients."""

import re
from typing import Literal
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator


def key(text: str) -> str:
    """Ignore typographic variants such as XLM-R and XLMR, while keeping model sizes distinct."""
    return re.sub(r"[^\w+]|_", "", text.casefold())


class Column(BaseModel):
    name: str
    metric: str = "score"

    @property
    def aggregate(self) -> bool:
        return key(self.name) in {"avg", "average", "mean", "total", "overall", "all", "score"}


class Row(BaseModel):
    name: str
    group: str = ""
    values: list[Decimal | None]
    spreads: list[str | None] = []
    top: float | None = None
    boxes: list[tuple[float, float, float, float]] = []


class Table(BaseModel):
    id: str
    number: str
    page: int
    caption: str
    columns: list[Column]
    rows: list[Row]
    box: tuple[float, float, float, float] | None = None

    @model_validator(mode="after")
    def check_width(self):
        if any(len(row.values) != len(self.columns) for row in self.rows):
            raise ValueError("A score must have exactly one column.")

        if any(row.spreads and len(row.spreads) != len(self.columns) for row in self.rows):
            raise ValueError("Uncertainties must align with the columns.")

        if any(row.boxes and len(row.boxes) != len(self.columns) for row in self.rows):
            raise ValueError("Cell coordinates must align with the columns.")

        return self


class Section(BaseModel):
    title: str
    page: int
    level: int = 1


class Paper(BaseModel):
    id: str
    title: str
    source: str = ""
    pages: list[str]
    sections: list[Section] = []
    tables: list[Table] = []

    def summary(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "source": self.source,
            "pages": len(self.pages),
            "tables": len({table.number for table in self.tables}),
        }


class Claim(BaseModel):
    """Test (left minus right) op margin over matching observations in the requested scope."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    left: str = Field(min_length=1, max_length=160)
    right: str = Field(min_length=1, max_length=160)
    left_group: str = ""
    right_group: str = ""
    tables: list[str] = Field(default_factory=list, max_length=80)
    columns: list[str] = Field(default_factory=list, max_length=200)
    metric: str = ""
    op: Literal[">", ">=", "<", "<=", "=="] = ">"
    margin: Decimal = Field(default=Decimal(0), max_digits=16, decimal_places=8)
    quantifier: Literal["all", "any", "mean"] = "all"


class Comparison(BaseModel):
    table_id: str
    table: str
    page: int
    name: str
    metric: str
    left: Decimal
    right: Decimal
    delta: Decimal
    passed: bool
    left_index: int
    right_index: int
    column_index: int


class Result(BaseModel):
    claim: Claim
    verdict: Literal["supported", "refuted", "insufficient"]
    cells: list[Comparison]
    gaps: list[str]
    mean_delta: Decimal | None = None
