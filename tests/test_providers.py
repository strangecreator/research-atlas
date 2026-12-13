import json

import httpx
import pytest

from atlas.settings import Settings
from atlas.model import Model, ModelError
from atlas.search import BrowserSearch, parse_results


def test_search_rejects_unrelated_origins_and_removes_duplicates():
    def item(href, title):
        return f'<li class="arxiv-result"><p class="list-title"><a href="{href}">Paper</a></p><p class="title">{title}</p></li>'

    html = item("/abs/1911.02116", "XLM-<strong>R</strong>") * 2 + item("https://example.org/p.pdf", "Other")
    results = parse_results(html, "XLM-R", "arxiv", "https://arxiv.org/search/")

    assert len(results.hits) == 1
    assert results.hits[0].title == "XLM-R"
    assert results.hits[0].url == "https://arxiv.org/pdf/1911.02116"


def test_challenge_returns_a_manual_link():
    link = "https://html.duckduckgo.com/html/?q=paper"
    results = parse_results("Complete the following challenge", "paper", "duckduckgo", link)

    assert results.hits == []
    assert "human verification" in results.notice
    assert results.link == link


@pytest.mark.live
@pytest.mark.browser
async def test_browser_search():
    results = await BrowserSearch().search("Unsupervised Cross-lingual Representation Learning at Scale")
    assert results.hits[0].url == "https://arxiv.org/pdf/1911.02116"


async def test_provider_retries_malformed_json(tmp_path):
    payloads = []

    def respond(request):
        payloads.append(json.loads(request.content))
        content = '{"action":"outline"}' if len(payloads) > 1 else "invalid"

        return httpx.Response(200, json={"choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 88}})

    model = Model(Settings(tmp_path, api_key="fixture"), transport=httpx.MockTransport(respond))
    reply = await model.complete("JSON", {"question": "Read"})

    assert reply.data == {"action": "outline"}
    assert reply.usage["input"] == 176
    assert len(payloads) == 2
    assert payloads[0]["thinking"] == {"type": "disabled"}


async def test_provider_errors_exclude_credentials(tmp_path):
    def respond(request):
        return httpx.Response(403, text=request.headers["Authorization"])

    config = Settings(tmp_path, api_key="test-key")
    model = Model(config, transport=httpx.MockTransport(respond))

    with pytest.raises(ModelError, match="403") as exc:
        await model.complete("JSON", {})

    assert config.api_key not in str(exc.value)
    assert config.api_key not in repr(config)
