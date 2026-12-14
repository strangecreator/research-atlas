import pytest

from atlas import research
from atlas.pdf import PDFError
from atlas.replay import replay_review
from atlas.search import Hit, SearchResults

QUESTION = "Does averaging work for sentence embeddings?"
PLAN = {"action": "research", "query": "sentence embeddings averaging"}
PICKS = {"citations": [{"study": 1, "excerpt": 1}]}
REVIEW = {
    "answer": "The authors used averaging to produce sentence vectors.",
    "findings": [{"study": 1, "finding": "They averaged representations.", "excerpt": 1}],
}


async def test_question_finds_and_reads_pdf_without_prior_selection(agent, paper):
    agent.model.replies.extend([PLAN, {"ids": [1]}, PICKS, REVIEW, {"action": "outline"}])
    turn = await agent.ask("new", QUESTION)

    assert turn["action"] == "research"
    assert turn["paper_id"] is None
    assert turn["studies"][0]["text"] == paper.pages[0]
    assert turn["studies"][0]["paper_id"] == paper.id
    assert turn["read_count"] == 1
    assert paper.source + "#page=1" in turn["answer"]
    assert agent.model.requests[1]["candidates"][0]["title"] == paper.title
    assert agent.model.requests[2]["studies"][0]["excerpts"][0]["text"] == paper.pages[0]
    assert "studies" not in agent.model.requests[3]
    assert agent.model.requests[3]["sources"] == [{"study": 1, "excerpt": 1, "title": paper.title, "text": paper.pages[0]}]
    assert "abstract" not in turn["search"]["hits"][0]
    assert agent.library.turns("new") == [turn]

    opened = await agent.ask("new", "Open result 1")
    assert opened["paper_id"] == paper.id
    assert agent.model.requests[-1]["last_search"]["question"] == QUESTION


async def test_alternate_terms_and_failed_pdf_preserve_other_evidence(agent, paper, monkeypatch):
    queries = []
    failed = "https://arxiv.org/pdf/2501.12345"

    class Search:
        async def search(self, query, engine):
            queries.append(query)
            hits = [Hit(title="Unavailable", detail="Author", url=failed)]

            if query == "sentence vectors":
                hits.append(Hit(title=paper.title, detail="", url=paper.source))

            return SearchResults(query=query, engine=engine, link="https://arxiv.org/", hits=hits)

    async def unavailable(url):
        assert url == failed
        raise PDFError("publisher unavailable")

    monkeypatch.setattr("atlas.agent.fetch_pdf", unavailable)
    agent.search = Search()
    agent.model.replies.extend([dict(PLAN, alternative="sentence vectors"), {"ids": [1, 2]}, PICKS, REVIEW])
    turn = await agent.ask("new", QUESTION)

    assert queries == [PLAN["query"], "sentence vectors"]
    assert [item["url"] for item in turn["search"]["hits"]] == [paper.source, failed]
    assert turn["studies"][0]["paper_id"] == paper.id


async def test_challenge_stops_search_and_keeps_browser_link(agent):
    class Search:
        async def search(self, query, engine):
            assert query == PLAN["query"]
            return SearchResults(query=query, engine=engine, link="https://arxiv.org/search/", notice="Human verification", blocked=True)

    agent.search = Search()
    agent.model.replies.append(dict(PLAN, alternative="sentence vectors"))
    result = await agent.ask("empty", QUESTION)

    assert result["studies"] == []
    assert result["search"]["hits"] == []
    assert "Human verification" in result["answer"]
    assert result["search"]["link"] in result["answer"]


@pytest.mark.parametrize("finding", [{"study": 2}, {"excerpt": 99}, {"finding": "Accuracy increased by 32%."}])
async def test_unsupported_claims_fall_back_to_links(agent, finding):
    bad = dict(REVIEW, findings=[dict(REVIEW["findings"][0], **finding)])
    agent.model.replies.extend([PLAN, {"ids": [1]}, PICKS, bad, bad])
    turn = await agent.ask("new", QUESTION)

    assert turn["studies"] == []
    assert turn["search"]["hits"]
    assert REVIEW["answer"] not in turn["answer"]
    assert "format_correction" in agent.model.requests[-1]


async def test_document_limit_and_timeout(paper):
    calls = []

    async def read(url):
        calls.append(url)

        if url.endswith("/0"):
            raise TimeoutError

        return paper.model_copy(update={"id": url[-1], "source": url})

    hits = [Hit(title="Paper", detail="", url=f"https://arxiv.org/pdf/{i}") for i in range(5)]
    docs, failed = await research.read_papers(hits, read)
    assert [doc.id for doc in docs] == ["1", "2", "3"]
    assert calls == [h.url for h in hits[:4]]
    assert failed == [hits[0].url]


def test_replay_checks_each_source_and_the_answer(paper):
    second = paper.model_copy(
        update={
            "id": "b" * 20,
            "pages": ["Title", "A sufficiently long sentence on the second page describes how the authors constructed sentence vectors."],
        }
    )
    papers = [paper, second]
    samples = research.excerpts(papers, PLAN["query"])
    decision = dict(REVIEW, findings=[*REVIEW["findings"], {"study": 2, "finding": "Different sentence.", "excerpt": 1}])
    selected = {"citations": [{"study": 1, "excerpt": 1}, {"study": 2, "excerpt": 1}]}
    citations = research.validate_evidence(selected, samples)
    review = research.validate_review(decision, research.cited_passages(citations, samples))
    answer = research.reviewed_answer(review, papers, samples, False)
    steps = {
        "research-atlas": {"input": QUESTION, "output": {"answer": answer["answer"]}},
        "select-excerpts": {"output": selected},
        "review-evidence": {"output": decision},
        "read-studies": {"input": {"query": PLAN["query"]}},
        "cite-studies": {"input": {"count": 2}, "output": {"sources": [{"id": paper.id, "page": 1}, {"id": second.id, "page": 2}]}},
    }
    assert replay_review(steps, papers) == answer

    steps["cite-studies"]["output"]["sources"][1]["page"] = 1
    with pytest.raises(ValueError, match="Study pages"):
        replay_review(steps, papers)


def test_review_only_uses_selected_excerpts_and_preserves_numbers(paper):
    paper.pages[0] += " Accuracy increased by 32% on a validation set."
    samples = research.excerpts([paper], PLAN["query"])
    selected = research.validate_evidence(PICKS, samples)
    sources = research.cited_passages(selected, samples)
    assert "32%" not in sources[0]["text"]

    with pytest.raises(ValueError, match="numbers"):
        research.validate_review(dict(REVIEW, answer="Accuracy increased by 32%."), sources)

    with pytest.raises(ValueError, match="pair"):
        research.validate_review(dict(REVIEW, findings=[dict(REVIEW["findings"][0], excerpt=2)]), sources)

    with pytest.raises(ValueError, match="at most once"):
        research.validate_evidence({"citations": PICKS["citations"] * 2}, samples)


def test_indirect_results_do_not_settle_the_question(paper):
    samples = research.excerpts([paper], PLAN["query"])
    selected = research.validate_evidence(PICKS, samples)
    sources = research.cited_passages(selected, samples)
    data = {"answer": "It always works.", "findings": [dict(REVIEW["findings"][0], relevance="indirect")]}
    review = research.validate_review(data, sources)
    result = research.reviewed_answer(review, [paper], samples, False)

    assert "only indirect evidence" in result["summary"]
    assert data["answer"] not in result["answer"]
    assert result["studies"][0]["text"] == paper.pages[0]
