"""Recompute the evidence in a Langfuse export using the document bytes and saved tool inputs."""

import re
import json
import hashlib
from pathlib import Path

import httpx

from . import report, research
from .pdf import parse_pdf
from .verify import verify
from .library import Library
from .scan import Scan, select
from .sources import fetch_pdf
from .schema import Claim, Paper
from .reading import Reading, passages, citations


async def original(info: dict, library: Library, fetch: bool) -> Paper:
    paper_id = info["id"]
    source = info["source"]
    if not re.fullmatch(r"[a-f0-9]{20}", paper_id):
        raise ValueError("Invalid paper ID in the trace.")

    data = library.pdf(paper_id)
    if data is None and fetch and source:
        try:
            data, _ = await fetch_pdf(source)
        except httpx.HTTPError as error:
            raise ValueError(f"Could not download the original paper for {paper_id}.") from error

    if data is None:
        raise ValueError(f"Index PDF {paper_id} with 'atlas add' first, or allow public downloads with --fetch.")

    if hashlib.sha256(data).hexdigest()[:20] != paper_id:
        raise ValueError(f"The PDF content has changed for {paper_id}. Use the original file.")

    return parse_pdf(data, source=source)


def check(name: str, current, expected):
    if current != expected:
        raise ValueError(f"{name} differs from the saved trace.")


def compute(steps: dict, paper: Paper, other: Paper | None = None) -> tuple[str, dict]:
    root = steps["research-atlas"]
    ru = report.russian(root["input"])
    action = root["output"]["action"]

    if "verify-cells" in steps:
        check("Action", action, "verify")
        task = steps["verify-cells"]
        result = verify(paper, Claim.model_validate(task["input"]))
        check("Comparison", report.comparison_summary(result), task["output"])
        answer = report.verification(result, paper, ru)
        evidence = result.model_dump(mode="json")
        status = f"{result.verdict}, {len(result.cells)} pairs"

    elif "align-and-filter" in steps:
        check("Action", action, "scan")
        task = steps["align-and-filter"]
        scan = Scan.model_validate(task["input"])
        selection = select(paper, scan, other)
        stats = report.selection_summary(selection)
        check("Selection", stats, task["output"])
        answer = report.selection_report(selection, paper, other, ru)
        evidence = selection.model_dump(mode="json")
        status = f"{stats['matched']} of {stats['aligned']} match"

    elif "check-quotations" in steps:
        check("Action", action, "read")
        retrieval = steps["retrieve-passages"]
        snippets = passages(paper, retrieval["input"]["query"])
        check("Retrieved pages", [s["page"] for s in snippets], retrieval["output"]["pages"])

        reading = Reading.model_validate(steps["answer-from-passages"]["output"])
        quotes = citations(reading, snippets)
        check("Quotation count", len(reading.quotes), steps["check-quotations"]["input"]["count"])
        check("Citations", {"matches": len(quotes), "pages": [q["page"] for q in quotes]}, steps["check-quotations"]["output"])

        evidence = report.supported_text(reading.answer, quotes, paper, ru)
        answer = evidence["answer"]
        status = f"{len(evidence['quotes'])} matching quotation(s)"

    elif "list-sections" in steps:
        check("Action", action, "outline")
        counts = {"sections": len(paper.sections), "tables": paper.summary()["tables"]}
        check("Outline", counts, steps["list-sections"]["output"])
        answer = report.outline(paper, ru)
        evidence = {"sections": [section.model_dump() for section in paper.sections]}
        status = f"{len(paper.sections)} sections"

    else:
        raise ValueError("The trace has no supported evidence step.")

    check("Final answer", answer, root["output"]["answer"])
    return status, evidence


def replay_review(steps: dict, papers: list[Paper]) -> dict:
    root = steps["research-atlas"]
    samples = research.excerpts(papers, steps["read-studies"]["input"]["query"])
    selected = research.validate_evidence(steps["select-excerpts"]["output"], samples)
    sources = research.cited_passages(selected, samples)
    review = research.validate_review(steps["review-evidence"]["output"], sources)
    evidence = research.reviewed_answer(review, papers, samples, report.russian(root["input"]))
    sources = [{"id": s["paper_id"], "page": s["page"]} for s in evidence["studies"]]

    check("Study count", len(sources), steps["cite-studies"]["input"]["count"])
    check("Study pages", sources, steps["cite-studies"]["output"]["sources"])
    check("Final answer", evidence["answer"], root["output"]["answer"])
    return evidence


async def replay_file(library: Library, path: Path, fetch: bool = False, output: Path | None = None):
    records, papers = [], {}
    payload = json.loads(path.read_text(encoding="utf-8"))

    if not isinstance(payload, dict) or not isinstance(payload.get("traces"), list) or not payload["traces"]:
        raise ValueError("Expected an Atlas export with at least one trace.")

    async def resolve(info):
        if info["id"] not in papers:
            papers[info["id"]] = await original(info, library, fetch)

        return papers[info["id"]]

    for index, trace in enumerate(payload["traces"], 1):
        try:
            trace_id = trace["traceId"]
            items = trace["observations"]
            steps = {item["name"]: item for item in items}

            if len(steps) != len(items) or any(item["traceId"] != trace_id for item in items):
                raise ValueError("Duplicate or misattributed observations in the trace.")

            root = steps["research-atlas"]
            if any(item.get("parentObservationId") != root["id"] for item in items if item is not root):
                raise ValueError("An observation belongs to another turn.")

            action = root["output"]["action"]
            clarification = steps.get("translate-condition", {}).get("output", {}).get("clarify")
            if action == "research" and "cite-studies" in steps:
                studies = [await resolve(info) for info in steps["read-studies"]["output"]["papers"]]
                evidence = replay_review(steps, studies)
                records.append({"traceId": trace_id, "action": action, "replayed": True, "evidence": evidence})
                print(f"{index:02}  Reproduced · research · {len(evidence['studies'])} cited studies")
                continue

            if action in {"search", "clarify", "research", "chat"} or (action == "scan" and clarification):
                print(f"{index:02}  Recorded only · {action}")
                records.append({"traceId": trace_id, "action": action, "replayed": False})
                continue

            primary = "open-paper" if "open-paper" in steps else "inspect-paper"
            second = "inspect-reference"
            if action == "scan" and steps["interpret-question"]["output"].get("source") == "reference":
                primary = second

            paper = await resolve(steps[primary]["output"])
            needs_other = steps.get("align-and-filter", {}).get("input", {}).get("reference_table")
            other = await resolve(steps[second]["output"]) if needs_other else None
            status, evidence = compute(steps, paper, other)
            records.append({"traceId": trace_id, "action": action, "replayed": True, "evidence": evidence})

        except (KeyError, AttributeError, IndexError, TypeError) as error:
            raise ValueError(f"Malformed observations in trace {index}.") from error

        print(f"{index:02}  Reproduced · {action} · {status}")

    if output:
        with output.open("x", encoding="utf-8") as file:
            json.dump(records, file, ensure_ascii=False, indent=2)
            file.write("\n")

    return records
