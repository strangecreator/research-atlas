"""Re-score the recorded decisions locally and optionally replay the arithmetic on the original PDFs."""

import json
import asyncio
import hashlib
import argparse
from pathlib import Path
from statistics import median

from atlas.schema import Claim
from atlas.pdf import parse_pdf
from atlas.verify import verify
from atlas.scan import Scan, select
from atlas.sources import fetch_pdf

from run import CASES, atlas_answer

ROOT = Path(__file__).parent
DATA = json.loads(CASES.read_text())
QUESTIONS = {row["id"]: row for row in DATA["cases"]}


async def originals():
    papers = {}
    for name, spec in DATA["sources"].items():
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


def check(papers=None):
    reports = sorted((ROOT / "results").glob("*/*.json"))

    for report in reports:
        rows = json.loads(report.read_text())
        if len(rows) != len(QUESTIONS) or {row["case"] for row in rows} != QUESTIONS.keys():
            raise ValueError(f"Incomplete run in {report}.")

        exact = 0

        for row in rows:
            expected = QUESTIONS[row["case"]]
            match = row["status"] == expected["status"] and row["ids"] == sorted(expected["ids"])

            if match != row["exact"]:
                raise ValueError(f"Incorrect score for {row['case']} in {report}.")

            exact += match
            if papers and row["method"] == "atlas":
                replay(row, papers[expected["paper"]])

        typical = median(row["seconds"] for row in rows)
        print(f"{report.parent.name:<10} {report.stem:<10} {exact:>2}/{len(rows)}  {typical:.2f} s")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", action="store_true", help="Download and parse the papers. Recompute each saved Atlas answer.")
    args = parser.parse_args()
    check(asyncio.run(originals()) if args.replay else None)
