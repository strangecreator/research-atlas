import json

import pytest

from atlas.agent import Agent
from atlas.model import Completion
from atlas.settings import Settings
from atlas.search import Hit, SearchResults
from atlas.schema import Row, Paper, Table, Column, Section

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
