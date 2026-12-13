from decimal import Decimal

import pytest

from atlas.schema import Row
from atlas.scan import Scan, Series, select
from atlas.predicate import InvalidCondition, compile_condition
from atlas.planning import Plan, check_units, filter_input, check_boundary, resolve_filter


@pytest.mark.parametrize(
    "condition", ["a + b", "a.real < b", "round(a) > b", 'a == "b"', "a**b < 3", "True or a > b", "a < c", "abs(a) == 1"]
)
def test_predicate_language_rejects_non_numeric_expressions_and_unused_variables(condition):
    with pytest.raises(InvalidCondition):
        compile_condition(condition, {"a", "b"})


def test_decimal_predicates_and_strict_bounds():
    predicate = compile_condition("abs(a-b) <= 0.1 and (a < c < b or b < c < a)", {"a", "b", "c"})
    values = {"a": Decimal("12.1"), "b": Decimal("12.2"), "c": Decimal("12.15")}

    assert predicate(values)
    assert not predicate(dict(values, c=Decimal("12.1")))
    assert not predicate(dict(values, a=Decimal("12.09999")))


def test_missing_values_and_division_by_zero_are_explicit(paper):
    paper.tables[0].rows[1].values[1] = Decimal(0)
    scan = Scan(variables={"a": Series(row="Alpha"), "b": Series(row="Beta")}, condition="a / b > 1", tables=["1"])
    selection = select(paper, scan)

    assert selection.verdict == "partial"
    assert [r.name for r in selection.rows if r.matched] == ["fr"]
    assert "undefined" in selection.gaps[0]

    for quantifier, verdict in [("all", "insufficient"), ("any", "supported")]:
        result = select(paper, scan.model_copy(update={"quantifier": quantifier}))
        assert result.verdict == verdict


def test_cross_paper_alignment_uses_labels_and_keeps_source_indices(paper):
    second = paper.model_copy(deep=True)
    second.id = "b" * 20
    table = second.tables[0]
    table.number = "4"
    table.columns.reverse()
    table.rows = [Row(name="Gamma", values=["79.5", "88.1"])]

    scan = Scan(
        variables={"a": Series(row="Alpha"), "b": Series(row="Gamma", source="reference")},
        condition="a - b >= 2.5",
        tables=["1"],
        reference_table="4",
    )

    result = select(paper, scan, second)
    assert result.verdict == "complete"
    assert [r.name for r in result.rows if r.matched] == ["fr"]
    assert result.rows[0].values["a"].column_index == 0
    assert result.rows[0].values["b"].column_index == 1
    assert result.rows[0].values["b"].paper_id == second.id

    table.columns[1].metric = "F1"
    result = select(paper, scan, second)
    assert result.verdict == "partial"
    assert [r.name for r in result.rows] == ["de"]
    assert select(paper, scan).verdict == "insufficient"


def test_repeated_settings_are_ambiguous(paper):
    table = paper.tables[0]
    table.rows.append(table.rows[0])
    scan = Scan(variables={"a": Series(row="Alpha")}, condition="a > 85", tables=["1"])

    assert select(paper, scan).verdict == "insufficient"


def test_duplicate_row_id_preserves_semantics(paper):
    plan = Plan(action="scan", tables=["1"])
    _, choices = filter_input("Does the size of the gain shrink?", plan, paper, None)
    data = {"condition": "a - b >= 2 * (c - d)", "variables": {"a": "A1", "b": "A2", "c": "A3", "d": "A1"}}

    with pytest.raises(ValueError):
        resolve_filter(data, choices, plan)

    choices["A3"] = Series(row="Gamma")
    result = resolve_filter(data, choices, plan)
    assert result.condition == "a - b >= 2 * (c - a)"
    assert len(result.variables) == 3


async def test_two_stage_scan_keeps_scores_out_of_both_model_inputs(agent):
    agent.model.replies.extend(
        [
            {"action": "scan", "tables": ["1"]},
            {"variables": {"a": "A1", "b": "A2"}, "condition": "abs(a - b) <= 3"},
        ]
    )
    result = await agent.ask("first", "Where are Alpha and Beta within three points?")

    assert result["selection"]["verdict"] == "complete"
    assert [r["name"] for r in result["selection"]["rows"] if r["matched"]] == ["de"]
    assert result["usage"]["input"] == 20
    assert "90.6" not in repr(agent.model.requests)
    assert [s["name"] for s in result["steps"]] == ["inspect-paper", "interpret-question", "translate-condition", "align-and-filter"]


@pytest.mark.parametrize(
    ("question", "wrong", "fixed"),
    [
        (
            "Which languages gain at least 8% relative to baseline?",
            {"condition": "a - b >= 8"},
            {"condition": "a >= b * 1.08"},
        ),
        (
            "Which F1 measurements improved?",
            {"columns": ["F1"], "metric": "Tables 1–2"},
            {"metric": "F1"},
        ),
        (
            "Which results are strictly higher and within 3.5 points?",
            {"condition": "a > b and abs(a - b) < 3.5"},
            {"condition": "a > b and abs(a - b) <= 3.5"},
        ),
    ],
)
async def test_filter_checks_units_and_metric_bindings(agent, question, wrong, fixed):
    variables = {"variables": {"a": "A1", "b": "A2"}, "condition": "a > b"}
    paper = agent.library.get(agent.library.selected("first"))
    for column in paper.tables[0].columns:
        column.metric = "F1"

    with agent.library.connect() as db:
        db.execute("UPDATE papers SET content=?", (paper.model_dump_json(),))

    agent.model.replies.extend([{"action": "scan", "tables": ["1"]}, variables | wrong, variables | fixed])
    answer = await agent.ask("first", question)

    assert "format_correction" in agent.model.requests[2]
    assert answer["selection"]["verdict"] == "complete"
    assert answer["selection"]["scan"]["condition"] == fixed.get("condition", "a > b")

    if "within" in question:
        assert [row["name"] for row in answer["selection"]["rows"] if row["matched"]] == ["fr", "de"]


def test_absolute_tolerance_only_applies_to_the_requested_limit():
    check_boundary("Strictly within 3 points", "abs(a - b) < 3")
    check_boundary("Within 3 points, but less than 2 apart from C", "abs(a - b) <= 3 and abs(a - c) < 2")
    with pytest.raises(ValueError, match="includes equality"):
        check_boundary("Различаются не более чем на 1,5 пункта", "1.5 > abs(a-b)")


@pytest.mark.parametrize(
    "question,expect_avg",
    [
        ("Which languages are above the threshold?", False),
        ("Для каких языков выполнено условие?", False),
        ("Compare all languages excluding the average", False),
        ("For each language and the overall average", True),
    ],
)
def test_published_average_is_separate_from_individual_languages(paper, question, expect_avg):
    paper.tables[0].columns[1].name = "Avg"
    plan = Plan(action="scan", tables=["1"])
    payload, _ = filter_input(question, plan, paper, None)

    assert ("Avg" in payload["available_columns"]) == expect_avg

    scan = Scan(variables={"a": Series(row="Alpha")}, condition="a > 75", tables=["1"], columns=["fr", "Avg"])
    checked = check_units(scan, payload)

    assert len(select(paper, checked).rows) == (2 if expect_avg else 1)


def test_training_language_also_counts_as_an_evaluation_language():
    variables = {"a": Series(row="Alpha", group="en")}
    scan = Scan(variables=variables, condition="a > 75", tables=["1"], columns=["fr", "de"])
    payload = {"available_columns": ["en", "fr", "de"], "available_metrics": ["ACC"]}

    with pytest.raises(ValueError, match="training language"):
        check_units(scan, dict(payload, question="Для каких языков точность выше 75?"))

    for question in ("Which languages except English score above 75?", "Check only the languages fr and de."):
        assert check_units(scan, dict(payload, question=question)).columns == ["fr", "de"]
