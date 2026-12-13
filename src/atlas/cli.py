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
    ask = commands.add_parser("ask", help="Discuss a paper or search the literature")
    ask.add_argument("message")
    ask.add_argument("--session", default="terminal")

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
    if args.action == "ask":
        from .agent import Agent

        agent = Agent(config)
        try:
            result = asyncio.run(agent.ask(args.session, args.message))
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
