import json
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest

from atlas.schema import Claim
from atlas.verify import verify
from atlas.library import Library
from atlas.ruled import ruled_tables
from atlas.sources import SAMPLES, pdf_url, fetch_pdf
from atlas.pdf import Line, PDFError, parse_pdf, render_page, detect_tables


def test_ruled_table_with_a_multiline_caption_and_uncertainty():
    lines = [
        Line("TABLE IX", 130, 12, 170, 20),
        Line("Results with", 120, 23, 180, 31),
        Line("fixed inputs.", 120, 33, 180, 41),
    ]
    edges = [dict(orientation="h", x0=50, x1=250, width=200, top=y) for y in (45, 80, 120)]
    page = SimpleNamespace(page_number=2, width=300, height=400, edges=edges, chars=[])

    def word(x, y, text):
        half = len(text) * 2
        page.chars.append(dict(text=text, x0=x - half, x1=x + half, top=y, bottom=y + 8, doctop=y, height=8, upright=True))

    word(191, 48, "Short")
    for y, row in [(63, ["Method", "Frames", "EM", "F1"]), (84, ["A", "8", "17.0", "–"]), (100, ["B", "16", "20 ± 1", "25.6"])]:
        for x, text in zip((68, 120, 165, 217), row, strict=True):
            word(x, y, text)

    (table,) = ruled_tables(page, lines)
    assert (table.number, table.caption) == ("IX", "Results with fixed inputs.")
    assert [(col.name, col.metric) for col in table.columns] == [("Short", "EM"), ("Short", "F1")]
    assert table.rows[0].values == [17, None]
    assert table.rows[1].name == "B · 16 frames"
    assert table.rows[1].spreads == ["1", None]
    assert table.rows[1].values == [20, Decimal("25.6")]
    assert table.rows[1].boxes[0][0] < 165 / page.width < table.rows[1].boxes[0][2]


def test_upgrade_refreshes_empty_index_once_and_keeps_chat(tmp_path, paper, monkeypatch):
    lib = Library(tmp_path)
    old = paper.model_copy(update={"pages": ["TABLE I\nOriginal caption"], "tables": []})
    with lib.connect() as db:
        db.execute("PRAGMA user_version=0")
        db.execute("INSERT INTO papers VALUES (?, ?, ?, ?)", (old.id, json.dumps(old.summary()), old.model_dump_json(), b"cached"))

    lib.select("chat", paper.id)
    lib.save_turn("chat", {"message": "Read this."})
    calls = []

    def parse(data, source, title):
        calls.append((data, source, title))
        return paper

    monkeypatch.setattr("atlas.library.parse_pdf", parse)
    upgraded = Library(tmp_path)
    assert upgraded.summaries() == [paper.summary()]
    assert upgraded.get(upgraded.selected("chat")) == paper
    assert upgraded.turns("chat") == [{"message": "Read this."}]
    assert Library(tmp_path).pdf(old.id) == b"cached"
    assert calls == [(b"cached", old.source, old.title)]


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


@pytest.mark.live
async def test_focusgraph_tables_and_counterexample():
    data, url = await fetch_pdf("arXiv:2603.04349v2")
    paper = parse_pdf(data, source=url)

    assert [(t.number, t.page, len(t.rows), len(t.columns)) for t in paper.tables] == [
        ("I", 5, 12, 8),
        ("II", 5, 11, 5),
        ("III", 5, 12, 1),
        ("IV", 6, 11, 6),
        ("V", 6, 3, 4),
        ("VI", 6, 7, 6),
        ("VII", 7, 2, 6),
    ]
    first, hour, latency, _, _, selectors, demo = paper.tables
    assert [(c.name, c.metric) for c in first.columns[:2]] == [("All tasks", "full val."), ("All tasks", "dev.")]
    assert first.rows[0].values[:2] == [None, Decimal("26.42")]
    assert first.rows[5].name.endswith("7 frames")
    assert hour.rows[-1].spreads[0] == "0.08"
    assert hour.rows[-1].values[0] == Decimal("35.19")
    assert latency.rows[-2].values == [Decimal("1.33")]
    assert latency.rows[-2].spreads == ["0.01"]
    assert selectors.columns[2].metric == "F√2"
    assert demo.caption.endswith("EXACT MATCH (%).")

    for table in paper.tables:
        for row in table.rows:
            assert len(row.boxes) == len(table.columns)
            assert all(table.box[0] - 0.001 <= box[0] < box[2] <= table.box[2] + 0.001 for box in row.boxes)

    result = verify(paper, Claim(left="FocusGraph", right="Uniform", tables=["VII"], metric="EM"))
    assert result.verdict == "refuted"
    assert [(cell.name, cell.delta) for cell in result.cells if not cell.passed] == [("Long", Decimal("-1.5"))]
