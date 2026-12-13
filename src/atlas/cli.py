"""Command-line entry point for Research Atlas."""

import os
import json
import asyncio
import argparse
from pathlib import Path

from .schema import Claim
from .verify import verify
from .library import Library
from .sources import SAMPLES, fetch_pdf


def data_dir() -> Path:
    return Path(os.getenv("ATLAS_HOME", ".atlas")).expanduser()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("list", help="List indexed papers")

    add = commands.add_parser("add", help="Index a PDF by path, supported URL, arXiv ID or example name")
    add.add_argument("source")

    check = commands.add_parser("verify", help="Run a structured comparison")
    check.add_argument("paper", help="Indexed paper ID")
    check.add_argument("claim", help="Claim in JSON format")
    args = parser.parse_args()
    library = Library(data_dir())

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
