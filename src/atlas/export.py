"""Portable, offline reports from the Langfuse observations of explicitly selected Atlas turns."""

import re
import json
from pathlib import Path

import httpx

from .library import Library
from .settings import Settings

PACKAGE = Path(__file__).parent
FIELDS = ("id", "traceId", "parentObservationId", "name", "type", "startTime", "endTime", "model", "usageDetails", "input", "output")


def observations(client: httpx.Client, trace_id: str) -> list[dict]:
    params = {"traceId": trace_id, "fields": "core,basic,usage,io,model"}

    try:
        response = client.get("/api/public/v2/observations", params=params)
        response.raise_for_status()
        spans = [s for s in response.json()["data"] if s["traceId"] == trace_id]
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as error:
        raise ValueError("Check the Langfuse connection, project keys and access to the v2 observations API.") from error

    roots = [s for s in spans if s["type"] == "AGENT" and s["name"] == "research-atlas"]
    if len(roots) != 1:
        raise ValueError(f"Trace {trace_id} needs one indexed Research Atlas turn. Allow a few seconds for ingestion.")

    root = roots[0]
    children = [s for s in spans if s["parentObservationId"] == root["id"] and s["type"] in {"TOOL", "GENERATION"}]
    if not children or not root.get("endTime") or not root.get("output"):
        raise ValueError(f"Trace {trace_id} is incomplete. Check the turn in Langfuse.")

    result = []
    for span in [root, *sorted(children, key=lambda s: s["startTime"])]:
        item = {key: span.get(key) for key in FIELDS}

        for key in ("input", "output"):
            value = item[key]
            if isinstance(value, str) and value.startswith(("{", "[")) and (span is not root or key != "input"):
                try:
                    item[key] = json.loads(value)
                except json.JSONDecodeError:
                    pass

        result.append(item)

    return result


def viewer(payload: dict) -> str:
    directory = PACKAGE / "viewer"
    template = (directory / "index.html").read_text(encoding="utf-8")
    page = template.replace("{{style}}", (directory / "style.css").read_text(encoding="utf-8"))
    page = page.replace("{{mark}}", (PACKAGE / "web/mark.svg").read_text(encoding="utf-8"))
    page = page.replace("{{script}}", (directory / "viewer.js").read_text(encoding="utf-8"))

    # Users and papers supply free text. Keep it inside the inert JSON element.
    data = json.dumps(payload, ensure_ascii=False).replace("<", r"\u003c")
    return page.replace("{{traces}}", data)


def save_traces(config: Settings, output: Path, sessions: list[str], traces: list[str], transport=None) -> Path:
    if not config.public_key or not config.secret_key:
        raise ValueError("Enable Langfuse tracing and configure your project keys.")

    requested = dict.fromkeys(traces)

    if sessions:
        library = Library(config.home)

        for session in sessions:
            turns = [t for t in library.turns(session, limit=-1) if t.get("trace_id")]
            if not turns:
                raise ValueError(f"No recorded trace IDs for session {session}.")

            for turn in turns:
                requested[turn["trace_id"]] = len(turn["steps"])

    if not requested or any(not re.fullmatch(r"[a-f0-9]{32}", trace) for trace in requested):
        raise ValueError("Specify --trace with a 32-digit hexadecimal ID or --session with the Atlas session name.")

    report = {"source": "Langfuse /api/public/v2/observations", "traces": []}
    auth = (config.public_key, config.secret_key)

    with httpx.Client(base_url=config.trace_host, auth=auth, timeout=20, transport=transport, trust_env=False) as client:
        for trace_id, expected in requested.items():
            spans = observations(client, trace_id)
            if expected is not None and len(spans) != expected + 1:
                raise ValueError(f"Langfuse has indexed {len(spans) - 1} of {expected} steps for {trace_id}. Retry after ingestion.")

            report["traces"].append({"traceId": trace_id, "observations": spans})

    page = viewer(report)
    output.mkdir(exist_ok=True, parents=True, mode=0o700)
    path = output / "Langfuse.html"
    path.with_suffix(".json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    path.write_text(page, encoding="utf-8")

    return path
