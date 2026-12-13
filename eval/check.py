"""Re-score the recorded decisions locally and optionally replay the arithmetic on the original PDFs."""

import json
import asyncio
import hashlib
import argparse
from statistics import median

from atlas.schema import Claim
from atlas.pdf import parse_pdf
from atlas.verify import verify
from atlas.scan import Scan, select
from atlas.sources import fetch_pdf

from run import CASES, atlas_answer


async def originals(sources):
    papers = {}
    for name, spec in sources.items():
        data, link = await fetch_pdf(spec["url"])

        if hashlib.sha256(data).hexdigest() != spec["sha256"]:
            raise ValueError(f"{name} has a different PDF hash.")

        papers[name] = parse_pdf(data, source=link)

    return papers


def replay(record, paper):
    decision = record["decision"]
    if "condition" in decision:
        output = {"selection": select(paper, Scan.model_validate(decision)).model_dump(mode="json")}
    else:
        output = {"result": verify(paper, Claim.model_validate(decision)).model_dump(mode="json")}

    result = atlas_answer({**output, "usage": record["usage"]})
    if result["ids"] != record["ids"] or result["status"] != record["status"]:
        raise ValueError(f"{record['case']} changed during replay.")


def check(root, questions, papers=None):
    reports = sorted((root / "results").glob("*/*.json"))
    if not reports:
        raise ValueError(f"No recorded runs in {root}.")

    for report in reports:
        rows = json.loads(report.read_text())
        if len(rows) != len(questions) or {row["case"] for row in rows} != questions.keys():
            raise ValueError(f"Incomplete run in {report}.")

        exact = 0

        for row in rows:
            expected = questions[row["case"]]
            match = row["status"] == expected["status"] and row["ids"] == sorted(expected["ids"])

            if match != row["exact"]:
                raise ValueError(f"Incorrect score for {row['case']} in {report}.")

            exact += match
            if papers and row["method"] == "atlas" and row.get("decision"):
                replay(row, papers[expected["paper"]])

        typical = median(row["seconds"] for row in rows)
        print(f"{report.parent.name:<10} {report.stem:<10} {exact:>2}/{len(rows)}  {typical:.2f} s")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", action="store_true", help="Download and parse the papers. Recompute each saved Atlas answer.")
    parser.add_argument("--transfer", action="store_true", help="Check the follow-up set.")
    args = parser.parse_args()
    root = CASES.parent / "transfer" if args.transfer else CASES.parent
    dataset = json.loads((root / CASES.name).read_text())
    questions = {row["id"]: row for row in dataset["cases"]}
    check(root, questions, asyncio.run(originals(dataset["sources"])) if args.replay else None)
