"""Exercise browser UI and panel synchronization on an isolated local database."""

import socket
import asyncio
from contextlib import asynccontextmanager

import pytest
import uvicorn
from playwright.async_api import expect, async_playwright

from atlas.api import application
from atlas.settings import Settings
from atlas.search import Hit, SearchResults

CLAIM = {"left": "Alpha", "right": "Beta", "op": ">", "tables": ["1"]}


@asynccontextmanager
async def web(app):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", ws="none"))
        task = asyncio.create_task(server.serve(sockets=[sock]))

        try:
            async with asyncio.timeout(6):
                while not server.started:
                    await asyncio.sleep(0.01)

            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            await task


@pytest.mark.browser
async def test_chat_to_source_table(tmp_path, agent):
    app = application(Settings(tmp_path), agent)
    agent.model.replies.append({"action": "verify", "claim": CLAIM})
    errors = []

    async with web(app) as url, async_playwright() as pw:
        browser = await pw.chromium.launch()
        desk = await browser.new_page(viewport={"width": 1350, "height": 840})
        panel = await browser.new_page(viewport={"width": 380, "height": 810})

        for page in [desk, panel]:
            page.on("pageerror", lambda error: errors.append(str(error)))

        await desk.goto(url + "/?session=first")
        await panel.goto(url + "/?panel=1&session=first")
        await expect(panel.locator("#chat")).to_be_hidden()
        await expect(desk.locator("#document h2")).to_have_text("Embedding methods")
        await desk.locator("#question").fill("Does Alpha beat Beta in every language in Table 1?")
        await desk.locator("#question").press("Enter")
        await expect(desk.locator(".verdict")).to_have_text("Supported")
        await expect(panel.locator(".comparisons tbody tr")).to_have_count(2)
        await panel.locator(".jump").first.click()
        await expect(panel.locator("td.mark")).to_have_count(2)
        assert not await panel.evaluate("document.documentElement.scrollWidth > innerWidth")

        await desk.select_option("#filter", "fail")
        await expect(desk.locator(".comparisons tbody tr")).to_have_count(0)
        async with desk.expect_download() as downloaded:
            await desk.locator('[data-action="download"]').click()

        path = await (await downloaded.value).path()
        assert len(path.read_text().splitlines()) == 3

        await panel.locator('[data-action="compare"]').click()
        await panel.locator("#compare button").click()
        await expect(panel.locator(".verdict")).to_have_text("Supported")
        await desk.locator('[data-action="new"]').click()
        await expect(desk.locator("#welcome")).to_be_visible()
        assert not errors

        await browser.close()


@pytest.mark.browser
async def test_stacked_headers_and_spreads(tmp_path, agent, paper):
    table = paper.tables[0]
    table.number = "II"
    table.columns[0].name = table.columns[1].name = "Short"
    table.columns[0].metric, table.columns[1].metric = "Score", "EM"
    table.rows[0].spreads = ["0.08", None]

    with agent.library.connect() as db:
        db.execute("UPDATE papers SET content=? WHERE id=?", (paper.model_dump_json(), paper.id))

    async with web(application(Settings(tmp_path), agent)) as url, async_playwright() as pw:
        browser = await pw.chromium.launch()
        page = await browser.new_page()
        await page.goto(url + "/?session=first")
        await page.locator('#tabs [data-id="tables"]').click()
        await expect(page.locator(".sheet h3")).to_have_text("Table II")
        await expect(page.locator('.cells [scope="colgroup"]')).to_have_text("Short")
        await expect(page.locator(".cells thead tr:last-child th")).to_have_text(["Score", "EM"])
        await expect(page.locator(".cells tbody tr:first-child td")).to_have_text(["90.6 ± 0.08", "78.5"])
        await browser.close()


@pytest.mark.browser
async def test_search_opens_at_the_first_result_and_selection_closes_panel(tmp_path, agent, paper):
    class ManyResults:
        async def search(self, query, engine):
            hits = [Hit(title=f"Paper {i}", url=paper.source, detail="A. Author") for i in range(1, 9)]
            return SearchResults(query=query, engine=engine, link="https://arxiv.org/", hits=hits)

    agent.search = ManyResults()
    agent.model.replies.append({"action": "search", "query": "embeddings"})

    async with web(application(Settings(tmp_path), agent)) as url, async_playwright() as pw:
        browser = await pw.chromium.launch()
        desk = await browser.new_page(viewport={"width": 1280, "height": 640})
        panel = await browser.new_page(viewport={"width": 585, "height": 740})
        await desk.goto(url + "/?session=find")
        await panel.goto(url + "/?panel=1&session=find")
        await desk.locator("#question").fill("Find papers about embeddings.")
        await desk.locator("#question").press("Enter")

        await expect(desk.locator("#thread .hit").first).to_be_in_viewport(ratio=0.95)
        await panel.locator("#library .hit").first.click()
        await expect(panel.locator("#document h2")).to_have_text(paper.title)
        await expect(panel.locator("#library")).to_be_hidden()

        await browser.close()


@pytest.mark.browser
async def test_mobile_library_and_search(tmp_path, agent):
    app = application(Settings(tmp_path), agent)
    async with web(app) as url, async_playwright() as pw:
        browser = await pw.chromium.launch()
        page = await browser.new_page(viewport={"width": 375, "height": 805})
        await page.goto(url)
        await page.locator('#switch [data-action="paper"]').click()
        await page.locator(".find-input input").fill("Embedding methods")
        await page.locator(".find button").click()
        await page.locator(".hit").click()
        await expect(page.locator("#document h2")).to_have_text("Embedding methods")
        await page.locator('[data-id="tables"]').click()
        await expect(page.locator(".cells tbody tr")).to_have_count(2)
        assert not await page.evaluate("document.documentElement.scrollWidth > innerWidth")

        await browser.close()


@pytest.mark.browser
async def test_question_finds_study_and_opens_cited_page(tmp_path, agent, paper):
    agent.model.replies.extend(
        [
            {"action": "research", "query": "sentence embeddings"},
            {"ids": [1]},
            {"citations": [{"study": 1, "excerpt": 1}]},
            {"answer": "They averaged representations.", "findings": [{"study": 1, "finding": "They used averaging.", "excerpt": 1}]},
        ]
    )

    async with web(application(Settings(tmp_path), agent)) as url, async_playwright() as pw:
        browser = await pw.chromium.launch()
        page = await browser.new_page(viewport={"width": 1180, "height": 720})
        await page.goto(url + "/?session=research")
        await expect(page.locator(".collection h3")).to_have_text(["Saved on this device1", "Try a sample3"])
        await expect(page.locator(".collection").first).to_contain_text("arXiv")
        await page.locator("#question").fill("Does averaging work for sentence vectors?")
        await page.locator("#question").press("Enter")
        await expect(page.locator(".reply")).to_have_text("They averaged representations.")
        await expect(page.locator(".study q")).to_have_text(paper.pages[0])
        await page.locator(".all-papers summary").click()
        await expect(page.locator(".all-papers .hit")).to_have_count(1)
        await page.route("**/api/papers/*/page/*", lambda route: route.fulfill(status=200, content_type="image/png", body=b""))
        await page.locator(".study button").click()
        await expect(page.locator("#page")).to_have_value("1")
        await expect(page.locator("#document h2")).to_have_text(paper.title)

        await browser.close()


@pytest.mark.browser
async def test_saved_sample_moves_out_of_suggestions(tmp_path, agent, paper):
    import json

    from atlas.sources import SAMPLES

    paper.source = SAMPLES["bert"]
    with agent.library.connect() as db:
        db.execute("UPDATE papers SET summary=?, content=?", (json.dumps(paper.summary()), paper.model_dump_json()))

    async with web(application(Settings(tmp_path), agent)) as url, async_playwright() as pw:
        browser = await pw.chromium.launch()
        page = await browser.new_page()
        await page.goto(url + "/?session=empty")
        await expect(page.locator(".collection").first).to_contain_text("BERT")
        await expect(page.locator(".collection").first).to_contain_text("ACL Anthology")
        await expect(page.locator(".collection").last.locator(".catalog-row")).to_have_count(2)
        await expect(page.locator(".collection").last).not_to_contain_text("BERT")

        await browser.close()


@pytest.mark.browser
async def test_chat_context_survives_reload_and_resets_on_new_chat(tmp_path, agent):
    agent.model.replies.extend(
        [
            {"action": "clarify", "question": "Do you mean my capabilities?"},
            {"action": "chat", "answer": "I can use search_papers to find a paper."},
            {"action": "chat", "answer": "This chat is new."},
        ]
    )

    async with web(application(Settings(tmp_path), agent)) as url, async_playwright() as pw:
        browser = await pw.chromium.launch()
        page = await browser.new_page()
        await page.goto(url + "/?session=tools")
        await expect(page.locator("#welcome")).to_be_visible()

        async def send(message, expected):
            await page.locator("#question").fill(message)
            await page.locator("#question").press("Enter")
            await expect(page.locator(".reply").last).to_have_text(expected)

        await send("Which tools do you have?", "Do you mean my capabilities?")
        await page.reload()
        await expect(page.locator(".reply")).to_have_count(1)
        await send("Yes, capabilities", "I can use search_papers to find a paper.")
        assert agent.model.requests[-1]["dialogue"][0]["assistant"] == "Do you mean my capabilities?"
        await expect(page.locator("article").last.locator("summary")).to_contain_text("1 step ·")

        await page.locator('[data-action="new"]').click()
        await expect(page.locator("#welcome")).to_be_visible()
        await send("What did we discuss?", "This chat is new.")
        assert "dialogue" not in agent.model.requests[-1]
        await browser.close()
