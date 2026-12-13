import json

import httpx
import pytest
from playwright.async_api import expect, async_playwright

from atlas.library import Library
from atlas.export import save_traces
from atlas.settings import Settings

TRACE = "1" * 32
QUESTION = "Read the literal string </script><b>table</b>."


def trace(trace_id=TRACE):
    fields = {
        "traceId": trace_id,
        "startTime": "2026-01-02T03:04:05.001Z",
        "endTime": "2026-01-02T03:04:05.128Z",
        "usageDetails": {},
        "sessionId": "excluded-session",
        "projectId": "excluded-project",
        "userId": "excluded-person",
    }
    return [
        dict(fields, id="a", name="research-atlas", type="AGENT", input=QUESTION, parentObservationId=None, output='{"action":"verify"}'),
        dict(
            fields, id="b", name="verify-cells", type="TOOL", parentObservationId="a", input="{}", output='{"verdict":"refuted","failed":1}'
        ),
        dict(fields, id="c", name="unrelated", type="TOOL", parentObservationId="elsewhere"),
    ]


def export(tmp_path, steps=1):
    def respond(request):
        assert request.url.params["traceId"] == TRACE
        assert request.url.path == "/api/public/v2/observations"
        return httpx.Response(200, json={"data": trace() + trace("2" * 32)})

    config = Settings(tmp_path, public_key="example-public", secret_key="example-private")
    Library(tmp_path).save_turn("paper", {"trace_id": TRACE, "steps": [{}] * steps})
    return save_traces(config, tmp_path / "report", ["paper"], [TRACE], httpx.MockTransport(respond))


def test_export_scopes_queries_and_excludes_metadata(tmp_path):
    path = export(tmp_path)
    for artifact in (path, path.with_suffix(".json")):
        text = artifact.read_text()
        assert "excluded-" not in text
        assert "example-private" not in text
        assert "unrelated" not in text

    assert QUESTION not in path.read_text()
    report = json.loads(path.with_suffix(".json").read_text())

    assert len(report["traces"]) == 1
    root, tool = report["traces"][0]["observations"]
    assert root["input"] == QUESTION
    assert tool["output"]["verdict"] == "refuted"
    assert tool["parentObservationId"] == root["id"]


def test_incomplete_observations_require_another_fetch(tmp_path):
    with pytest.raises(ValueError, match="1 of 2"):
        export(tmp_path, steps=2)

    assert not (tmp_path / "report").exists()


@pytest.mark.browser
async def test_viewer_works_offline_and_displays_text_literally(tmp_path):
    path = export(tmp_path)

    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        page = await browser.new_page(offline=True, viewport={"width": 390, "height": 780})
        await page.goto(path.as_uri())
        await expect(page.locator("#question")).to_have_text(QUESTION)
        await expect(page.locator("#question b")).to_have_count(0)
        await expect(page.locator("#stats")).to_contain_text("refuted")
        await page.locator("#language").click()
        await expect(page.locator("#stats")).to_contain_text("опровергнуто")

        await page.locator("#spans button").first.click()
        await expect(page.locator("#in")).to_have_text(QUESTION)
        assert not await page.evaluate("document.documentElement.scrollWidth > innerWidth")
        await browser.close()
