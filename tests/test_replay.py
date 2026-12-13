import json
import hashlib

import pytest

from atlas.schema import Claim
from atlas.verify import verify
from atlas import replay, report
from atlas.library import Library
from atlas.scan import Scan, Series, select
from atlas.reading import Reading, citations, passages


def steps_for(paper):
    claim = Claim(left="Alpha", right="Beta", op=">", tables=["1"])
    result = verify(paper, claim)
    answer = report.verification(result, paper, False)

    return {
        "research-atlas": {"input": "Is Alpha higher than Beta?", "output": {"answer": answer, "action": "verify"}},
        "inspect-paper": {"output": paper.summary()},
        "verify-cells": {"input": claim.model_dump(mode="json"), "output": report.comparison_summary(result)},
    }


def test_comparison_recomputes_summary_and_answer(paper):
    steps = steps_for(paper)
    status, evidence = replay.compute(steps, paper)
    assert status == "supported, 2 pairs"
    assert evidence["cells"][0]["delta"] == "3.5"

    steps["research-atlas"]["output"]["answer"] = "Changed."
    with pytest.raises(ValueError, match="Final answer"):
        replay.compute(steps, paper)

    steps["verify-cells"]["output"]["passed"] = 1
    with pytest.raises(ValueError, match="Comparison"):
        replay.compute(steps, paper)


def test_scan_replays_measurements_and_rejects_an_edited_condition(paper):
    scan = Scan(variables={"a": Series(row="Alpha"), "b": Series(row="Beta")}, condition="a - b >= 3.5", tables=["1"])
    selection = select(paper, scan)
    answer = report.selection_report(selection, paper, None, False)
    steps = {
        "research-atlas": {"input": "Which scores increased by at least 3.5?", "output": {"action": "scan", "answer": answer}},
        "align-and-filter": {"input": scan.model_dump(mode="json"), "output": report.selection_summary(selection)},
    }

    assert replay.compute(steps, paper)[0] == "1 of 2 match"
    steps["align-and-filter"]["input"]["condition"] = "a - b > 3.5"
    with pytest.raises(ValueError, match="Selection"):
        replay.compute(steps, paper)


def test_quote_is_checked_against_the_recovered_passage(paper):
    query = "sentence vector encoder"
    snippet = "averaging the representations of the last encoder layer"
    reading = Reading(answer="They used averaging.", quotes=[{"id": 1, "text": snippet}])
    quotes = citations(reading, passages(paper, query))
    response = report.supported_text(reading.answer, quotes, paper, False)
    steps = {
        "research-atlas": {"input": query, "output": {"action": "read", "answer": response["answer"]}},
        "retrieve-passages": {"input": {"query": query}, "output": {"pages": [1]}},
        "answer-from-passages": {"output": reading.model_dump()},
        "check-quotations": {"input": {"count": 1}, "output": {"pages": [1], "matches": 1}},
    }

    assert replay.compute(steps, paper)[1]["quotes"] == quotes

    steps["answer-from-passages"]["output"]["quotes"][0]["text"] = "summing the representations"
    with pytest.raises(ValueError, match="Citations"):
        replay.compute(steps, paper)


async def test_replay_needs_explicit_download_permission_and_matching_content(tmp_path, paper, monkeypatch):
    data = b"example document"
    paper.id = hashlib.sha256(data).hexdigest()[:20]
    library = Library(tmp_path)
    report_file = tmp_path / "Langfuse.json"
    output = tmp_path / "recovered.json"
    trace_id = "1" * 32
    spans = [
        dict(span, name=name, id=str(i), parentObservationId="0" if i else None, traceId=trace_id)
        for i, (name, span) in enumerate(steps_for(paper).items())
    ]
    report_file.write_text(json.dumps({"traces": [{"traceId": trace_id, "observations": spans}]}))
    calls = []

    async def download(url):
        calls.append(url)
        return b"another document" if len(calls) == 1 else data, url

    monkeypatch.setattr(replay, "fetch_pdf", download)
    monkeypatch.setattr(replay, "parse_pdf", lambda content, source: paper)

    with pytest.raises(ValueError, match="--fetch"):
        await replay.replay_file(library, report_file)

    assert not calls

    with pytest.raises(ValueError, match="content has changed"):
        await replay.replay_file(library, report_file, fetch=True)

    await replay.replay_file(library, report_file, fetch=True, output=output)
    assert len(json.loads(output.read_text())[0]["evidence"]["cells"]) == 2

    with pytest.raises(FileExistsError):
        await replay.replay_file(library, report_file, fetch=True, output=output)
