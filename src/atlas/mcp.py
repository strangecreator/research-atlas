"""Expose the running local library to other clients over stdio."""

import re

import httpx
from mcp.server.fastmcp import FastMCP

from .schema import Claim
from .search import Engine

server = FastMCP("Research Atlas")


async def request(path: str, body: dict | None = None):
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8765/api/", timeout=180, trust_env=False) as client:
        response = await client.get(path) if body is None else await client.post(path, json=body)
        response.raise_for_status()
        return response.json()


def path_for(paper_id: str) -> str:
    if not re.fullmatch(r"[a-f0-9]{20}", paper_id):
        raise ValueError("Choose a paper ID from list_papers.")

    return "papers/" + paper_id


@server.tool()
async def list_papers() -> list[dict]:
    """List title, source and identifier of each local research paper."""
    return await request("papers")


@server.tool()
async def search_papers(query: str, engine: Engine = "arxiv") -> dict:
    """Search public browser pages and return links to supported papers."""
    return await request("search", {"query": query, "engine": engine})


@server.tool()
async def open_paper(source: str) -> dict:
    """Index a public scientific PDF by supported HTTPS link, arXiv identifier or example name."""
    return await request("papers", {"source": source})


@server.tool()
async def inspect_paper(paper_id: str) -> dict:
    """Read the outline and recognized tables of an indexed paper."""
    return await request(path_for(paper_id))


@server.tool()
async def verify_claim(paper_id: str, claim: Claim) -> dict:
    """Compare two rows locally using (left minus right) op margin. Return verdict and cell coordinates."""
    return await request(path_for(paper_id) + "/verify", claim.model_dump(mode="json"))
