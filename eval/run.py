"""Score one question per fresh session. The runner never supplies gold labels to any model."""

import os
import re
import json
import time
import asyncio
import hashlib
import argparse
from pathlib import Path
from statistics import median
from dataclasses import replace

import httpx

from atlas.agent import Agent
from atlas.sources import fetch_pdf
from atlas.settings import Settings

CASES = Path(__file__).with_name("cases.json")
DIRECT = """
You are a careful scientific table reader. Answer the single question using the attached source tables.
Return one JSON object {"status":"list","ids":["4:en:ACC"]}. A measurement ID is table:column:metric, exactly as printed.
For which/where/list questions, return status list and every matching ID, including an empty list if no rows match.
For yes/no claims return status supported or refuted. For refuted claims list ALL counterexample IDs. For supported claims use [].
If the requested measurement is missing or impossible to identify return status insufficient and [].
Check each individual column. Exclude averages and aggregate Score unless requested. Work in reported points. Null means missing.
Do not collapse different languages, tables or metrics. Translation settings and model sizes are distinct. Answer with JSON only.
""".strip()


def tables(paper, scope):
    selected = []

    for table in paper.tables:
        if table.number not in scope:
            continue

        selected.append(
            {
                "table": table.number,
                "page": table.page,
                "caption": table.caption,
                "columns": [c.name + ":" + c.metric for c in table.columns],
                "rows": [r.model_dump(mode="json", include={"name", "group", "values"}) for r in table.rows],
            }
        )

    if {t["table"] for t in selected} != set(scope):
        raise ValueError("Check extraction before comparing methods.")

    return selected


async def baseline(config: Settings, question, evidence, claude=False):
    if not config.api_key:
        raise ValueError("Provide the API key for the requested method.")

    url = "https://openrouter.ai/api/v1/chat/completions" if claude else "https://api.deepseek.com/chat/completions"
    user = json.dumps({"question": question, "tables": evidence}, ensure_ascii=False)
    prompt = [{"role": "system", "content": DIRECT}, {"role": "user", "content": user}]
    body = {"model": config.model, "messages": prompt, "max_tokens": 16000 if claude else 2500}

    if claude:
        body["reasoning"] = {"effort": "high"}
    else:
        body.update(thinking={"type": "disabled"}, response_format={"type": "json_object"}, temperature=0)

    headers = {"Authorization": "Bearer " + config.api_key}

    async with httpx.AsyncClient(timeout=360) as client:
        response = await client.post(url, json=body, headers=headers)
        response.raise_for_status()
        data = response.json()

    tokens = data["usage"]
    usage = {"input": tokens["prompt_tokens"], "output": tokens["completion_tokens"]}
    content = data["choices"][0]["message"].get("content") or ""

    try:
        cleaned = re.sub(r"^```(?:json)?\s*|```$", "", content.strip(), flags=re.I)
        parsed = json.loads(cleaned)
        ids = sorted(set(parsed["ids"]))

        if not isinstance(parsed["ids"], list) or not all(isinstance(item, str) for item in ids):
            raise ValueError("Invalid output type.")

        return {"status": parsed["status"], "ids": ids, "usage": usage}
    except (ValueError, KeyError, TypeError):
        return {"status": "invalid", "ids": [], "usage": usage}


def atlas_answer(turn: dict):
    status = "invalid"
    observations = []
    decision = {}

    if result := turn.get("result"):
        status = result["verdict"]
        decision = result["claim"]

        if status == "refuted":
            observations = [c for c in result["cells"] if not c["passed"]]
    elif result := turn.get("selection"):
        status = result["verdict"]
        decision = result["scan"]

        if status == "complete":
            status = "list"
            observations = [r for r in result["rows"] if r["matched"]]
        elif status == "refuted":
            observations = [r for r in result["rows"] if not r["matched"]]

    ids = {f"{c['table']}:{c['name']}:{c['metric']}" for c in observations}
    return {"status": status, "ids": sorted(ids), "usage": turn["usage"], "decision": decision}


async def run(method, jobs, folder, cases=CASES):
    model = "anthropic/claude-opus-5.5" if method == "claude" else "deepseek-v4-pro"
    os.environ["ATLAS_MODEL"] = model
    config = Settings.load()
    config = replace(config, home=config.home / "evaluation", public_key="", secret_key="")

    agent = Agent(config)
    dataset = json.loads(cases.read_text())
    papers = {}
    folder.mkdir(exist_ok=True, parents=True)
    file = folder / f"{method}.jsonl"

    if file.exists():
        raise FileExistsError(f"Choose a fresh output directory to preserve {file}.")

    for name, spec in dataset["sources"].items():
        paper = agent.library.get(spec["sha256"][:20])

        if paper is None:
            data, link = await fetch_pdf(spec["url"])

            if hashlib.sha256(data).hexdigest() != spec["sha256"]:
                raise RuntimeError(f"The publisher changed {name}. Review the reference labels first.")

            paper = await asyncio.to_thread(agent.library.add, data, link)

        papers[name] = paper

    slots = asyncio.Semaphore(jobs)
    run_id = time.time_ns()

    async def evaluate(case):
        async with slots:
            paper = papers[case["paper"]]
            evidence = tables(paper, case["tables"])
            session = f"evaluation-{run_id}-{case['id']}"
            agent.library.select(session, paper.id)
            start = time.perf_counter()

            try:
                if method == "atlas":
                    result = atlas_answer(await agent.ask(session, case["question"]))
                else:
                    result = await baseline(config, case["question"], evidence, claude=method == "claude")
            except (httpx.HTTPError, RuntimeError) as error:
                result = {"status": "error", "ids": [], "error": type(error).__name__}

            elapsed = round(time.perf_counter() - start, 3)
            exact = result["status"] == case["status"] and result["ids"] == sorted(case["ids"])
            record = {"case": case["id"], "method": method, "model": model, "exact": exact, "seconds": elapsed, **result}

            with file.open("a") as out:
                print(json.dumps(record, ensure_ascii=False), file=out)

            print(case["id"], result["status"], exact, elapsed, flush=True)
            return record

    try:
        records = await asyncio.gather(*(evaluate(case) for case in dataset["cases"]))
    finally:
        agent.close()

    correct = sum(row["exact"] for row in records)
    typical = median(row["seconds"] for row in records)
    print(f"{method} matched {correct}/{len(records)} questions. Median wall time {typical:.2f} s.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("method", choices=["atlas", "deepseek", "claude"])
    parser.add_argument("--jobs", type=int, default=2, choices=range(1, 5))
    parser.add_argument("--output", type=Path, default=Path(".atlas/results"))
    parser.add_argument("--transfer", action="store_true", help="Use the ten follow-up questions on six different tables.")
    args = parser.parse_args()
    cases = CASES.parent / "transfer" / CASES.name if args.transfer else CASES
    asyncio.run(run(args.method, args.jobs, args.output, cases))
