# Research Atlas

Research Atlas checks numerical claims against research papers. It identifies the result tables, aligns models and evaluation settings, and returns a verdict with the source cells that support it.

For example, “Does XLM-R match or beat mBERT in every language and metric in Tables 13–17 of the XTREME supplement?” covers 127 pairs. A single loss suffices to refute the claim. An average would answer a different question.

## Design

- A local library stores PDFs, section headings and numerical tables. Each document is identified by its content hash.
- A language model maps a question to a comparison or a request for passages. The comparison engine computes differences in decimal arithmetic. It keeps missing observations and ambiguous matches visible.
- The chat adapter and evidence reader share the same session in DeepSeek Harness. A standalone web client uses the same FastAPI service.
- LangGraph coordinates the tools. Langfuse records their inputs, results, model usage and timing. Evaluation remains separate from the application.

The initial scope is text-based PDFs with labeled, rectangular result tables. Each answer identifies the tables it used. Scans, figures and irregular tables require a visual check.

## Run the comparison engine

Use Python 3.12 and [uv](https://docs.astral.sh/uv/). The example downloads the [XTREME supplement](https://proceedings.mlr.press/v119/hu20b/hu20b-supp.pdf). The CLI also accepts local PDFs.

```sh
uv sync --locked
uv run atlas add xtreme
uv run atlas list
uv run atlas verify 0fd30b1eaa95089ef33d '{"left":"XLM-R","right":"mBERT","op":">=","tables":["13","14","15","16","17"]}'
```

The example ID is the first 20 hexadecimal digits of the downloaded PDF's SHA-256 hash. If the publisher changes the PDF, use the ID printed by `atlas add`.

Run unit tests with `uv run pytest -m "not live and not browser"`. The full suite also checks the published PDFs from [BERT](https://aclanthology.org/N19-1423/), [XLM-R](https://aclanthology.org/2020.acl-main.747/) and XTREME.

## Ask a question

Copy `.env.example` to `.env` and set `DEEPSEEK_API_KEY` or point `ATLAS_ENV_FILE` at a private dotenv file. To use GLM, set `ATLAS_MODEL=z-ai/glm-5.3` and provide `OPENROUTER_API_KEY`.

```sh
uv run playwright install chromium
uv run python scripts/langfuse.py up
uv run atlas ask "In the XTREME supplement, does XLM-R match or beat mBERT in every language and metric in Tables 13–17?"
uv run atlas ask "What about Korean exact match in Table 14 alone?"
```

Local tracing is optional. The Docker Compose stack creates a project at [Langfuse](http://127.0.0.1:3106/project/research-atlas). The generated email and password are in `.atlas/langfuse.env`. Use `uv run python scripts/langfuse.py down` to stop it and retain the data. Use `ATLAS_TRACING=off` when working without the stack.

The FastAPI service starts with `uv run atlas serve` on 127.0.0.1:8765. The optional stdio bridge `uv run atlas mcp` exposes the running library, browser search, paper import, inspection and numerical verification to an MCP client.

## Use the reader

Run `uv run atlas serve` and open [Research Atlas](http://127.0.0.1:8765). Choose a sample, paste a link, upload a text PDF, or search for an article. Search uses Playwright to visit arXiv, Bing or DuckDuckGo. If the site shows a challenge, open the search in your browser and paste the resulting article link.

Select an evidence row to inspect the paired cells. The page button opens the original PDF with markers drawn at the extracted glyph positions. The CSV button exports all pairs from the comparison. With only the local reader enabled, open **Tables** and choose **Compare rows**.

### DeepSeek Harness

With the server running, open a second terminal and run `uv run python scripts/harness.py`. The launcher uses the installed `dsh` binary or the macOS app bundle. Set `DSH_BIN` to an absolute path for other installations. The plugin targets [DeepSeek Harness v0.2.2-rc.1](https://github.com/deepseek-ai/deepseek-harness/tree/dsh-v0.2.2-rc.1).

Start a conversation using the **Research Atlas** model. Try “Open the XTREME supplement” and click **Atlas** in the conversation header. The sidebar follows the active session. Use **Outline**, **Tables**, **Evidence** and **Source** to inspect the answer. The launcher writes its profile under `.atlas/harness`. The provider forwards the current user text to the local agent. Upload PDFs through the Atlas panel.

Run `uv run pytest` for the Python and browser checks, including requests to public publishers. Use `node --test harness/test.js` with Node.js 22+ for the adapter checks.

## Compare multiple models or papers

Ask for a condition such as “In Tables 13–17, where is XLM-R strictly between mBERT and XLM?” The reader shows the selected rows, the condition and each matching score. Click an individual value to inspect the exact PDF location.

To compare two papers, open the XLM-R paper and choose **Add paper** in the reader to add XTREME. Atlas aligns column labels and metrics. The question should identify a shared task and the evaluation setting.

```sh
uv run atlas ask --paper xlmr --reference xtreme \
  "For which XNLI languages are XLM-R (Cross-lingual Transfer, Table 1 in A) and XLMR (Table 8 in B) within 1.5 points of each other?"
```

The planner identifies tables. For a compound comparison a second call binds a formula to the available row IDs. The evaluator supports arithmetic, comparisons, absolute value and Boolean conditions. It ignores aggregate columns by default and reports missing measurements. The printed condition lets you check how the agent interpreted the question.
