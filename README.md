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

Run the offline suite with `uv run pytest -m "not live"`. The full suite also checks the published PDFs from [BERT](https://aclanthology.org/N19-1423/), [XLM-R](https://aclanthology.org/2020.acl-main.747/) and XTREME.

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
