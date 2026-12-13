from decimal import Decimal

import pytest

from atlas.verify import verify
from atlas.schema import Row, Paper, Table, Column, Claim


@pytest.fixture
def paper():
    table = Table(
        id="p4-1",
        number="2",
        page=4,
        caption="NER results (F1)",
        columns=[Column(name=code, metric="F1") for code in ("en", "ru", "tr", "Avg")],
        rows=[Row(name="XLM-R", values=["76.1", "83.7", "71.2", "77"]), Row(name="B", values=["76.1", "83.4", "71.5", "77"])],
    )

    return Paper(id="example", title="Example", pages=[""] * 4, tables=[table])


def test_strict_improvement_counts_ties_as_exceptions(paper):
    result = verify(paper, Claim(left="XLMR", right="B", op=">"))

    assert result.verdict == "refuted"
    assert [item.name for item in result.cells if not item.passed] == ["en", "tr"]
    assert result.cells[1].delta == Decimal("0.3")
    assert result.cells[1].page == 4
    assert len(result.cells) == 3


def test_language_metric_and_exact_threshold(paper):
    claim = Claim(left="XLM-R", right="B", columns=["ru"], metric="F1", op=">=", margin="0.3")

    assert verify(paper, claim).verdict == "supported"
    assert verify(paper, claim.model_copy(update={"metric": "EM"})).verdict == "insufficient"


def test_incomplete_scope_cannot_prove_universal_claim(paper):
    claim = Claim(left="XLM-R", right="B", columns=["ru", "fr"], op=">=")
    assert verify(paper, claim).verdict == "insufficient"

    claim = claim.model_copy(update={"tables": ["2", "3"], "columns": ["tr"]})
    assert verify(paper, claim).verdict == "refuted"


def test_missing_values_are_distinct_from_zero(paper):
    paper.tables[0].rows[1].values[1] = None
    claim = Claim(left="XLM-R", right="B", columns=["en", "ru"], op=">=")

    assert verify(paper, claim).verdict == "insufficient"

    claim = claim.model_copy(update={"quantifier": "any"})
    assert verify(paper, claim).verdict == "supported"


def test_requested_columns_cover_each_table_and_may_span_multiple_parts(paper):
    part = paper.tables[0].model_copy(deep=True)
    part.id = "p4-2"
    part.number = "3"
    part.columns[1].name = "fr"
    paper.tables.append(part)
    claim = Claim(left="XLM-R", right="B", columns=["en", "ru"], tables=["2", "3"], op=">=")

    result = verify(paper, claim)
    assert result.verdict == "insufficient"
    assert result.gaps == ["Table 3: missing column ru."]

    part = part.model_copy(deep=True)
    part.id = "p4-3"
    part.columns[0].name = "ru"
    paper.tables.append(part)
    assert verify(paper, claim).verdict == "supported"


def test_settings_are_explicit(paper):
    table = paper.tables[0]
    table.rows[0].group = "transfer"
    table.rows += [Row(name="XLM-R", group="multilingual", values=["79", "84", "74", "79"])]

    assert verify(paper, Claim(left="XLM-R", right="B")).verdict == "insufficient"

    comparison = Claim(left="XLM-R", right="XLM-R", left_group="multilingual", right_group="transfer", op=">")
    assert verify(paper, comparison).verdict == "supported"


def test_average_requires_comparable_measurements(paper):
    claim = Claim(left="XLM-R", right="B", quantifier="mean", op="==")
    assert verify(paper, claim).verdict == "supported"

    paper.tables[0].columns[0].metric = "EM"
    assert verify(paper, claim).verdict == "insufficient"
