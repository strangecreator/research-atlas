import json
import asyncio

import pytest
from fastapi.testclient import TestClient

from atlas.agent import Agent
from atlas.api import application
from atlas.model import Completion
from atlas.settings import Settings
from atlas.search import Hit, SearchResults
from atlas.planning import planning_input, table_range
from atlas.schema import Row, Paper, Table, Column, Section

QUESTION = "Does Alpha beat Beta in every language in Tables 1–2?"
CLAIM = {"left": "Alpha", "right": "Beta", "op": ">", "tables": ["1"]}
TEXT = "We mapped each sentence to a vector by averaging the representations of the last encoder layer."


class ScriptedModel:
    name = "test"

    def __init__(self):
        self.replies = []
        self.requests = []

    async def complete(self, instruction, payload):
        self.requests.append(payload)
        return Completion(self.replies.pop(0), {"input": 10, "output": 5})


class Search:
    async def search(self, query, engine):
        hits = [Hit(title="Embedding methods", detail="Author", url="https://arxiv.org/pdf/2001.12345")]
        return SearchResults(query=query, engine=engine, link="https://arxiv.org/", hits=hits)


@pytest.fixture
def paper():
    table = Table(
        id="p1",
        number="1",
        page=1,
        caption="A simple example",
        columns=[Column(name="fr"), Column(name="de")],
        rows=[Row(name="Alpha", values=["90.6", "78.5"]), Row(name="Beta", values=["87.1", "76.3"])],
    )

    return Paper(
        id="a" * 20,
        title="Embedding methods",
        source="https://arxiv.org/pdf/2001.12345",
        sections=[Section(title="Abstract", page=1)],
        pages=[TEXT],
        tables=[table],
    )


@pytest.fixture
def agent(tmp_path, paper):
    instance = Agent(Settings(tmp_path), model=ScriptedModel(), search=Search())
    lib = instance.library

    with lib.connect() as db:
        db.execute("INSERT INTO papers VALUES (?, ?, ?, ?)", (paper.id, json.dumps(paper.summary()), paper.model_dump_json(), b"%PDF-"))

    lib.select("first", paper.id)
    return instance


def test_planner_receives_labels_and_scope_without_scores(paper):
    data = planning_input(QUESTION, paper, [])
    assert data["requested_tables"] == ["1", "2"]
    assert table_range("проверь по таблицам 13-17") == ["13", "14", "15", "16", "17"]
    assert "90.6" not in json.dumps(data)
    assert data["tables"][0]["columns"] == ["fr", "de"]


async def test_user_range_overrides_truncated_scope(agent):
    agent.model.replies.extend([{"action": "verify", "claim": CLAIM}, {"action": "verify", "claim": CLAIM}])
    first = await agent.ask("first", QUESTION)

    assert first["result"]["verdict"] == "insufficient"
    assert first["usage"] == {"input": 10, "output": 5}
    assert [s["name"] for s in first["steps"]] == ["inspect-paper", "interpret-question", "verify-cells"]
    assert agent.library.turns("second") == []

    follow_up = await agent.ask("first", "And if we restrict to Table 1?")
    assert follow_up["result"]["verdict"] == "supported"
    assert agent.model.requests[1]["last_claim"]["tables"] == ["1", "2"]
    assert "2 of 2" in follow_up["answer"]


async def test_invalid_claims_retry_and_clarify(agent):
    agent.model.replies.extend(
        [
            {"action": "verify", "claim": {"left": "Alpha"}},
            {"action": "clarify", "question": "Which baseline?"},
        ]
    )

    answer = await agent.ask("first", "Is Alpha better?")
    assert answer["answer"] == "Which baseline?"
    assert answer["usage"]["input"] == 20
    assert "format_correction" in agent.model.requests[1]
    assert agent.running == {}


async def test_no_document_never_produces_a_verdict(agent):
    agent.model.replies.append({"action": "verify", "claim": CLAIM})

    answer = await agent.ask("empty", QUESTION)
    assert answer["action"] == "clarify"
    assert "result" not in answer


async def test_search_then_load_in_only_one_session(agent, paper):
    agent.model.replies.extend([{"action": "search", "query": "embedding"}, {"action": "outline"}])
    results = await agent.ask("new", "Find papers about embeddings.")
    answer = await agent.ask("new", "Open result 1")

    assert results["search"]["hits"][0]["title"] == paper.title
    assert answer["paper_id"] == paper.id
    assert "Abstract" in answer["answer"]
    assert agent.library.selected("new") == paper.id
    assert agent.library.selected("elsewhere") is None


@pytest.mark.parametrize("quote,accepted", [("averaging the representations", True), ("invented explanation", False)])
async def test_text_requires_verbatim_evidence(agent, quote, accepted):
    agent.model.replies.extend(
        [
            {"action": "read", "query": "sentence vector encoder"},
            {"answer": "The authors used averaging.", "quotes": [{"id": 1, "text": quote}]},
        ]
    )
    answer = await agent.ask("first", "How are vectors formed?")

    assert bool(answer["quotes"]) == accepted
    assert ("The authors used" in answer["answer"]) == accepted
    assert ("#page=1" in answer["answer"]) == accepted


async def test_concurrent_turns_are_separate(agent):
    class Concurrent:
        name = "test"

        async def complete(self, instruction, payload):
            await asyncio.sleep(0)
            return Completion({"action": "outline"}, {"input": 1, "output": 1})

    agent.model = Concurrent()
    responses = await asyncio.gather(agent.ask("first", "A"), agent.ask("other", "B"))
    assert [r["action"] for r in responses] == ["outline", "clarify"]

    overlap = await asyncio.gather(agent.ask("first", "A"), agent.ask("first", "B"), return_exceptions=True)
    assert sum(isinstance(item, RuntimeError) for item in overlap) == 1


def test_loopback_api_and_panel_polling(agent, tmp_path, paper):
    app = application(Settings(tmp_path), agent)
    agent.model.replies.append({"action": "verify", "claim": CLAIM})

    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        assert client.get("/api/status").json()["tracing"] is False
        assert client.get("/api/papers").json() == [paper.summary()]
        assert client.get("/api/papers/" + paper.id).json()["tables"][0]["rows"][0]["values"][1] == "78.5"
        assert client.get("/api/papers/missing").status_code == 404
        assert client.get(f"/api/papers/{paper.id}/page/2").status_code == 404

        status = client.get("/api/sessions/first").json()
        response = client.post("/api/chat", json={"session_id": "first", "message": QUESTION})
        assert response.status_code == 200

        current = client.get("/api/sessions/first", params={"since": status["revision"]}).json()
        assert current["turns"][0]["id"] == response.json()["id"]
        assert "turns" not in client.get("/api/sessions/first", params={"since": current["revision"]}).json()

        assert client.post("/api/chat", json={"session_id": "first", "message": " "}).status_code == 422
        assert client.post("/api/upload", files={"file": ("paper.pdf", b"html")}).status_code == 422
        assert client.get("/api/papers", headers={"Host": "example.org"}).status_code == 400
        assert client.post("/api/sessions/first", json={"paper_id": None}, headers={"Origin": "https://example.org"}).status_code == 403
        assert client.post(f"/api/papers/{paper.id}/verify", json=CLAIM).json()["verdict"] == "supported"
        assert client.post("/api/sessions/first", json={"paper_id": None}).json()["selected"] is None
