"""Command-line entry point for Research Atlas."""

import json
import asyncio
import argparse
from pathlib import Path

from .schema import Claim
from .verify import verify
from .library import Library
from .settings import Settings
from .sources import SAMPLES, fetch_pdf


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("list", help="List indexed papers")

    commands.add_parser("serve", help="Run the local chat and paper reader")
    commands.add_parser("mcp", help="Expose the running reader to an MCP client over stdio")
    export = commands.add_parser("export", help="Save selected Langfuse traces as a standalone HTML viewer and JSON")
    export.add_argument("--session", action="append", default=[], help="Export all traced questions in this Atlas session")
    export.add_argument("--trace", action="append", default=[], help="Export this Langfuse trace ID")
    export.add_argument("--output", type=Path, default=Path(".atlas/export"))

    replay = commands.add_parser("replay", help="Check a Langfuse export against the original PDFs without calling a model")
    replay.add_argument("report", type=Path, help="Path to Langfuse.json from atlas export")
    replay.add_argument("--fetch", action="store_true", help="Download missing papers from supported publishers")
    replay.add_argument("--output", type=Path, help="Write all recovered comparisons and quotations to a new JSON file")

    ask = commands.add_parser("ask", help="Discuss a paper or search the literature")
    ask.add_argument("message")
    ask.add_argument("--session", default="terminal")
    ask.add_argument("--paper", help="Primary paper by ID, example name or publisher link")
    ask.add_argument("--reference", help="A second paper for a numerical comparison")

    add = commands.add_parser("add", help="Index a PDF by path, supported URL, arXiv ID or example name")
    add.add_argument("source")

    check = commands.add_parser("verify", help="Run a structured comparison")
    check.add_argument("paper", help="Indexed paper ID")
    check.add_argument("claim", help="Claim in JSON format")
    args = parser.parse_args()
    if args.action == "mcp":
        from .mcp import server

        server.run()
        return

    if args.action == "serve":
        import uvicorn

        uvicorn.run("atlas.api:application", factory=True, host="127.0.0.1", port=8765, access_log=False)
        return

    config = Settings.load()
    if args.action == "replay":
        from .replay import replay_file

        try:
            asyncio.run(replay_file(Library(config.home), args.report, args.fetch, args.output))
        except (ValueError, OSError) as error:
            parser.error(str(error))

        return

    if args.action == "export":
        from .export import save_traces

        try:
            print(save_traces(config, args.output, args.session, args.trace))
        except ValueError as error:
            parser.error(str(error))

        return

    if args.action == "ask":
        from .agent import Agent

        agent = Agent(config)

        async def run():
            if args.paper or args.reference:
                paper = (
                    library.get(args.paper) or await agent.index(args.paper) if args.paper else library.get(library.selected(args.session))
                )

                if not paper:
                    parser.error("Choose the primary paper with --paper.")

                other = library.get(args.reference) or await agent.index(args.reference) if args.reference else None
                library.select(args.session, paper.id, other.id if other else None)

            return await agent.ask(args.session, args.message)

        library = agent.library
        try:
            result = asyncio.run(run())
            print(result["answer"])

            if result["trace_url"]:
                print(result["trace_url"])
        finally:
            agent.close()

        return

    library = Library(config.home)

    if args.action == "list":
        print(json.dumps(library.summaries(), ensure_ascii=False, indent=2))
    elif args.action == "add":
        if Path(args.source).is_file():
            paper = library.add(Path(args.source).read_bytes())
        else:
            data, url = asyncio.run(fetch_pdf(SAMPLES.get(args.source, args.source)))
            paper = library.add(data, source=url)

        print(json.dumps(paper.summary(), ensure_ascii=False))
    elif args.action == "verify":
        paper = library.get(args.paper)

        if not paper:
            parser.error("Choose an existing paper ID with 'atlas list'.")

        result = verify(paper, Claim.model_validate_json(args.claim))
        print(result.model_dump_json(indent=2))
