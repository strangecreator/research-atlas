"""Loopback HTTP interface shared by the reader and the DeepSeek Harness plugin."""

import asyncio
from pathlib import Path
from typing import Annotated
from contextlib import asynccontextmanager

import httpx
from pydantic import BaseModel, ConfigDict, Field

from fastapi import FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .agent import Agent
from .schema import Claim
from .verify import verify
from .search import Engine
from .model import ModelError
from .settings import Settings
from .pdf import MAX_BYTES, PDFError, render_page

WEB = Path(__file__).parent / "web"
Session = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_.:-]{1,140}$")]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Question(Input):
    message: str = Field(min_length=1, max_length=4000)
    session_id: Session


class Address(Input):
    source: str = Field(min_length=1, max_length=1200)


class Select(Input):
    paper_id: str | None
    reference_id: str | None = None


class Query(Input):
    query: str = Field(min_length=2, max_length=320)
    engine: Engine = "arxiv"


def application(config: Settings | None = None, agent: Agent | None = None) -> FastAPI:
    config = config or Settings.load()
    agent = agent or Agent(config)
    library = agent.library

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            await asyncio.to_thread(agent.close)

    app = FastAPI(title="Research Atlas", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def local_requests(request: Request, call_next):
        origin = request.headers.get("origin")

        if request.method != "GET" and origin and origin != str(request.base_url).rstrip("/"):
            return JSONResponse({"detail": "Open the reader on the local server."}, status_code=403)

        if request.method == "POST":
            length = request.headers.get("content-length", "")
            if not length.isdecimal() or int(length) > MAX_BYTES + 65536:
                return JSONResponse({"detail": "Choose a PDF up to 30 MiB."}, status_code=413)

        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; "
            "frame-ancestors 'self' http://127.0.0.1:3086 http://localhost:3086; base-uri 'none'; form-action 'self'"
        )
        return response

    @app.exception_handler(PDFError)
    @app.exception_handler(ModelError)
    async def readable_error(request, error):
        return JSONResponse({"detail": str(error)}, status_code=422 if isinstance(error, PDFError) else 502)

    @app.exception_handler(httpx.HTTPError)
    async def publisher_error(request, error):
        message = "Could not fetch the paper from the publisher. Try a different link or upload the PDF."
        return JSONResponse({"detail": message}, status_code=502)

    def paper_or_error(paper_id: str):
        paper = library.get(paper_id)

        if not paper:
            raise HTTPException(404, "Choose an indexed paper.")

        return paper

    @app.get("/")
    async def index():
        return FileResponse(WEB / "index.html")

    @app.get("/api/status")
    async def status():
        return {"model": agent.model.name, "configured": bool(config.api_key), "tracing": bool(agent.client)}

    @app.get("/api/papers")
    def papers():
        return library.summaries()

    @app.post("/api/papers")
    async def add(address: Address):
        return (await agent.index(address.source)).summary()

    @app.post("/api/upload")
    async def upload(file: UploadFile):
        content = await file.read(MAX_BYTES + 1)
        paper = await asyncio.to_thread(library.add, content)
        return paper.summary()

    @app.get("/api/papers/{paper_id}")
    def details(paper_id: str):
        paper = paper_or_error(paper_id)
        return {**paper.summary(), "sections": paper.sections, "tables": paper.tables}

    @app.get("/api/papers/{paper_id}/pdf")
    def pdf(paper_id: str):
        data = library.pdf(paper_id)

        if data is None:
            raise HTTPException(404, "PDF unavailable.")

        return Response(data, media_type="application/pdf", headers={"Content-Disposition": 'inline; filename="paper.pdf"'})

    @app.get("/api/papers/{paper_id}/page/{page}")
    def page_image(paper_id: str, page: int):
        paper = paper_or_error(paper_id)

        if not 1 <= page <= len(paper.pages):
            raise HTTPException(404, "Page out of range.")

        data = render_page(library.pdf(paper_id), page)
        return Response(data, media_type="image/png")

    @app.post("/api/papers/{paper_id}/verify")
    def compare(paper_id: str, claim: Claim):
        return verify(paper_or_error(paper_id), claim)

    @app.post("/api/search")
    async def search(query: Query):
        return await agent.search.search(query.query, query.engine)

    @app.post("/api/chat")
    async def chat(question: Question):
        if question.session_id in agent.running:
            raise HTTPException(409, "Wait for the current response to finish.")

        return await agent.ask(question.session_id, question.message)

    @app.get("/api/sessions/{session_id}")
    async def session(session_id: Session, since: str = ""):
        trace = agent.running.get(session_id)
        selected, reference, revision = library.state(session_id)
        state = {"selected": selected, "reference": reference, "revision": revision, "running": trace.steps if trace else None}

        if revision != since:
            state["turns"] = library.turns(session_id)

        return state

    @app.post("/api/sessions/{session_id}")
    async def select(session_id: Session, request: Select):
        if session_id in agent.running:
            raise HTTPException(409, "Finish the current request before changing papers.")

        if request.paper_id is not None:
            paper_or_error(request.paper_id)

        if request.reference_id:
            paper_or_error(request.reference_id)
            if not request.paper_id or request.paper_id == request.reference_id:
                raise HTTPException(422, "Choose two distinct papers.")

        library.select(session_id, request.paper_id, request.reference_id)
        return {"selected": request.paper_id, "reference": request.reference_id}

    app.mount("/assets", StaticFiles(directory=WEB), name="assets")
    return app
