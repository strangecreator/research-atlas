from decimal import Decimal

import httpx
import pytest

from atlas.schema import Claim
from atlas.verify import verify
from atlas.library import Library
from atlas.sources import SAMPLES, pdf_url, fetch_pdf
from atlas.pdf import Line, PDFError, parse_pdf, render_page, detect_tables


def test_split_metrics_and_missing_cells():
    text = [
        "Table 2. Results (F1 / EM) on a parallel corpus.",
        "Model fr es Avg",
        "Alpha 84.2 / 71.4 79.0 / 65.2 81.6 / 68.3",
        "Beta 84.2 / 72.3 - 84.2 / 72.3",
    ]
    lines = [Line(t, 30, y, 550, y + 9) for t, y in zip(text, range(50, 90, 10), strict=True)]
    (table,) = detect_tables(lines, 2, 600, 800)

    assert [(c.name, c.metric) for c in table.columns[:2]] == [("fr", "F1"), ("fr", "EM")]
    assert table.columns[-1].aggregate
    assert table.rows[1].values[2:4] == [None, None]


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("arXiv:2004.05150v2", "https://arxiv.org/pdf/2004.05150v2"),
        ("https://aclanthology.org/N19-1423/", SAMPLES["bert"]),
        ("https://proceedings.mlr.press/v119/hu20b.html", "https://proceedings.mlr.press/v119/hu20b/hu20b.pdf"),
        ("https://openreview.net/forum?id=Example", "https://openreview.net/pdf?id=Example"),
    ],
)
def test_article_resolution(url, expected):
    assert pdf_url(url) == expected


async def test_redirect_must_stay_on_supported_hosts():
    calls = []

    def redirect(request):
        calls.append(request)
        return httpx.Response(302, headers={"location": "https://example.org/doc.pdf"})

    with pytest.raises(PDFError):
        await fetch_pdf(SAMPLES["bert"], transport=httpx.MockTransport(redirect))

    assert len(calls) == 1


def test_unreadable_pdf():
    with pytest.raises(PDFError):
        parse_pdf(b"<html>Link expired</html>")


def test_separate_conversations(tmp_path):
    library = Library(tmp_path)
    library.save_turn("a", {"message": "A1"})
    library.save_turn("b", {"message": "B1"})
    library.save_turn("a", {"message": "A2"})

    assert library.turns("b") == [{"message": "B1"}]
    assert library.turns("a", 1) == [{"message": "A2"}]


@pytest.mark.live
async def test_xtreme_from_publisher(tmp_path):
    data, url = await fetch_pdf(SAMPLES["xtreme"])
    library = Library(tmp_path)
    paper = library.add(data, source=url)

    assert library.add(data).id == paper.id
    assert len(library.summaries()) == 1
    assert render_page(library.pdf(paper.id), 7).startswith(b"\x89PNG")
    assert {t.number for t in paper.tables if t.page == 6} == {"8", "9", "10", "11", "12"}

    for number in ("8", "11", "13", "14", "15"):
        table = next(t for t in paper.tables if t.number == number)
        multi = next(row for row in table.rows if row.name == "Translate-train (multi-task)")
        single = next(row for row in table.rows if row.name == "Translate-train")
        assert multi.values != single.values
        assert len(multi.boxes) == len(table.columns)

    claim = Claim(left="XLM-R", right="mBERT", tables=["13", "14", "15", "16", "17"], op=">=")
    result = verify(library.get(paper.id), claim)
    failures = [cell for cell in result.cells if not cell.passed]

    assert result.verdict == "refuted"
    assert len(result.cells) == 127
    assert len(failures) == 19
    assert not result.gaps

    largest = min(failures, key=lambda cell: cell.delta)
    assert (largest.table, largest.name, largest.metric, largest.page) == ("14", "ko", "EM", 7)
    table = next(t for t in paper.tables if t.id == largest.table_id)
    row = table.rows[largest.left_index]
    box = row.boxes[largest.column_index]
    assert 0.56 < box[0] < box[2] < 0.62
    assert row.boxes[largest.column_index - 1][2] < box[0]

    assert (largest.left, largest.right, largest.delta) == (Decimal("10.9"), Decimal("50.0"), Decimal("-39.1"))


@pytest.mark.live
async def test_bert_held_out_table():
    data, url = await fetch_pdf(SAMPLES["bert"])
    paper = parse_pdf(data, source=url)
    result = verify(paper, Claim(left="BERT-Large", right="BERT-Base", tables=["1"], op=">"))

    assert {t.number for t in paper.tables} >= {"1", "2", "3", "4", "5"}
    assert result.verdict == "supported"
    assert len(result.cells) == 9
    assert [(c.name, c.metric) for c in result.cells[:2]] == [("MNLI", "m"), ("MNLI", "mm")]
    assert result.cells[0].delta == Decimal("2.1")


@pytest.mark.live
async def test_setting_comparison():
    data, url = await fetch_pdf(SAMPLES["xlmr"])
    paper = parse_pdf(data, source=url)
    claim = Claim(left="XLM-R", right="XLM-R", left_group="translate train all", right_group="cross-lingual transfer", tables=["1"])
    result = verify(paper, claim)

    assert result.verdict == "refuted"
    assert {t.number for t in paper.tables} == {"1", "2", "3", "4"}
    assert len(result.cells) == 15
    assert [cell.name for cell in result.cells if not cell.passed] == ["en"]
