<h1 align="center">
  <img src="src/atlas/web/mark.svg" width="64" alt=""><br>
  Research Atlas
</h1>

<p align="center">
  Search scientific papers, check numerical claims, and inspect the evidence in the original PDFs.
</p>

<p align="center">
  <a href="#quickstart">Quickstart</a> ·
  <a href="#usage">Usage</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#integrations">Integrations</a> ·
  <a href="#evaluation">Evaluation</a> ·
  <a href="#testing">Testing</a>
</p>

![Research Atlas showing 19 counterexamples across 127 comparisons in the XTREME supplement](pictures/reader.png)

**Does XLM-R match or beat mBERT in every language and metric in Tables 13–17 of XTREME?**

Atlas checks 127 pairs and finds **19 counterexamples**.
In [Table 14 on page 7](https://proceedings.mlr.press/v119/hu20b/hu20b-supp.pdf#page=7), Korean exact match is 10.9 for XLM-R and 50.0 for mBERT.
Select a comparison in the reader to highlight both cells in the PDF.

## Quickstart

Install [uv](https://docs.astral.sh/uv/) to manage Python 3.12 and the project dependencies. The web interface ships with Atlas.

```sh
git clone https://github.com/strangecreator/research-atlas.git
cd research-atlas
uv sync --locked
uv run playwright install chromium
uv run atlas serve
```

Open [Research Atlas](http://127.0.0.1:8765) and select **Library → XTREME → Tables → Compare rows**.
The reader and table comparisons work without an API key. Only browser search requires Chromium.

### Chat configuration

Copy [`.env.example`](.env.example) to `.env` and configure one provider.

- **DeepSeek** uses `deepseek-v4-pro` by default. Set `DEEPSEEK_API_KEY`.
- **OpenRouter** requires `OPENROUTER_API_KEY` and a model ID such as `ATLAS_MODEL=z-ai/glm-5.3`.

If your keys are already in a separate dotenv file, point `ATLAS_ENV_FILE` to it.
Restart the server with `uv run atlas serve`, then select **New chat → Check a claim · XTREME** to reproduce the example.

## Usage

Ask questions in English or Russian. Start with a research question or open a paper from the library.

| Task | Example |
| --- | --- |
| Literature review | “Does activation steering reliably change language model behavior?” |
| Paper search | “Find the BERT paper by Devlin et al.” Then ask “Open result 1.” |
| Quotation | “What fraction of tokens did BERT’s authors select for masking? Quote the paper.” |
| Table analysis | “In XTREME Table 13, where does XLM-R beat mBERT by at least 5 F1 points?” |
| Follow-up | “What if the margin is 10 points?” |

**Evidence** shows the passages or calculations behind an answer. Select a citation to open the source page, or export the comparisons as CSV.
Use **Add paper** to compare results across two papers.

**Library** accepts PDF uploads, arXiv IDs, and [supported publisher links](src/atlas/sources.py).
Browser search uses arXiv, Bing, or DuckDuckGo. If a site asks for verification, select **Open search in browser** and paste the paper link back into Atlas.

<details>
<summary><strong>Command-line examples</strong></summary>

Index the XTREME supplement and check whether XLM-R matches or beats mBERT across Tables 13–17.

```sh
uv run atlas add xtreme
uv run atlas list
uv run atlas verify 0fd30b1eaa95089ef33d \
  '{"left":"XLM-R","right":"mBERT","op":">=","tables":["13","14","15","16","17"]}'
```

Paper IDs come from the PDF’s SHA-256 hash. If the file changes, use the ID printed by `atlas add`.

With chat configured, compare two papers in a named session. Reuse `--session comparison` for follow-up questions.

```sh
uv run atlas ask --session comparison --paper xlmr --reference xtreme \
  "For which XNLI languages are XLM-R (Cross-lingual Transfer, Table 1 in A) and XLMR (Table 8 in B) within 1.5 points of each other?"
```

Seven of the 15 languages meet the condition.

</details>

## Architecture

```mermaid
flowchart TD
    Web[Web reader] --> API[FastAPI service]
    Harness[DeepSeek Harness] --> API
    MCP[MCP server] --> API
    API -->|Chat| Agent[LangGraph agent]
    API -->|Paper access| Library[SQLite library]
    CLI[Atlas CLI] --> Agent
    Agent --> Plan[Query planner]
    Agent --> Library
    Library --> PDF[PDF parser]
    Agent <-->|Chat completions| Model[Model provider]
    Agent --> Trace[Langfuse traces]
    Trace --> Replay[Export and replay]
    Plan --> Review[Literature review]
    Plan --> Read[Passage retrieval]
    Plan --> Verify[Table verifier]
    Review --> Search[Playwright search]
    Review --> Quotes[Citation checks]
    Read --> Quotes
    Verify --> Formula[Formula evaluation]
```

The [LangGraph workflow](src/atlas/agent.py) routes each question using the chat history and selected papers.
For numerical claims, the model chooses the rows, metrics, and comparison. Python computes the result locally from the PDF cells.

- **[Literature review](src/atlas/research.py)** ranks search results and reads up to three papers.
  Atlas cites each finding and leaves the question open if all findings are indirect.
- **[Passage retrieval](src/atlas/reading.py)** ranks excerpts, verifies each quotation against the PDF text, and checks that numbers in the answer appear in the quotations.
- **[Table verification](src/atlas/verify.py)** compares pairs of cells and returns **Supported**, **Refuted**, or **Insufficient evidence**.
  For compound conditions, Atlas [aligns columns](src/atlas/scan.py) by label and metric, then [evaluates the formula](src/atlas/predicate.py).

The [PDF reader](src/atlas/pdf.py) supports text PDFs up to 30 MiB and 100 pages.
It extracts captioned numerical tables and retains cell coordinates for highlighting.
For values reported with ±, Atlas displays both numbers and compares the central estimates.
Check scans, plots, and irregular tables against the original page.

### Storage and privacy

Atlas binds to `127.0.0.1` and stores PDFs, indexes, and chats in SQLite under `ATLAS_HOME` (default `.atlas`).
**New chat** starts a separate conversation and keeps the shared paper library.

Search sites receive the query. The model provider receives the question, paper and table labels, and conversation context.
For reviews and text answers, Atlas also sends candidate titles, snippets, or selected passages.
The dialogue budget is about 64,000 characters. For longer chats, Atlas keeps the latest exchanges in the prompt and the full history on disk.

## Integrations

<details>
<summary><strong>Langfuse · Trace, export, and replay a session</strong></summary>

Start the [local stack](compose.yaml) with Docker Compose before launching Atlas.

```sh
uv run python scripts/langfuse.py up
```

Open the [Langfuse project](http://127.0.0.1:3106/project/research-atlas) using `LANGFUSE_EMAIL` and `LANGFUSE_PASSWORD` from `.atlas/langfuse.env`.
Keep this file with the Docker volumes. Replace `up` with `status` to check the stack or `down` to stop it.
Set `ATLAS_TRACING=off` to disable tracing.

Each traced turn records the question, answer, model decisions, tool summaries, timings, and token counts.
Select **Langfuse** beside a response to inspect its trace. Review the contents before sharing an export.

After running the two-paper CLI example with tracing enabled, export the session and replay its evidence.

```sh
uv run atlas export --session comparison --output .atlas/review
uv run atlas replay .atlas/review/Langfuse.json --fetch --output .atlas/recovered.json
```

Open `.atlas/review/Langfuse.html` to inspect the trace offline.
Replay verifies the PDF IDs and reruns the recorded comparisons and quotation checks without a model key.
`--fetch` downloads missing PDFs. Use a new output filename for each replay.
Search rankings and conversational replies remain part of the recording.

</details>

<details>
<summary><strong>DeepSeek Harness · Chat with a synchronized reader</strong></summary>

With `atlas serve` running, launch the [plugin](harness/) from a second terminal in the repository root.

```sh
uv run python scripts/harness.py
```

The launcher uses `dsh` from your path or the macOS app bundle. Set `DSH_BIN` for a custom installation.
It creates a separate profile in `.atlas/harness` on port 3086.
The plugin was tested with [DeepSeek Harness v0.2.2-rc.1](https://github.com/deepseek-ai/deepseek-harness/tree/dsh-v0.2.2-rc.1).

Select **Research Atlas** in the model menu, then open **Atlas** in the conversation header.
The panel follows the active chat and supports PDF uploads.

</details>

<details>
<summary><strong>Model Context Protocol (MCP) · Connect another client</strong></summary>

Keep `uv run atlas serve` running. Configure your MCP client to launch `uv run atlas mcp` over stdio from the repository root.

The [MCP server](src/atlas/mcp.py) exposes `search_papers`, `open_paper`, `list_papers`, `inspect_paper`, and `verify_claim`.

</details>

## Evaluation

The benchmark covers tables from BERT, XLM-R, and XTREME. An answer earns one point when its verdict and the complete set of matching measurements agree with the reference.

| Method | [Original set](eval/README.md) | [Transfer set](eval/transfer/README.md) |
| --- | ---: | ---: |
| **Research Atlas** with DeepSeek V4 Pro | 14/16 | 9/10 |
| DeepSeek V4 Pro, single prompt | 5/16 | 3/10 |
| Claude Opus 5.5, single prompt | 15/16 | 10/10 |

<sub>(Evaluation conducted by Codex)</sub>

The table shows the **first run on each set**. The original set covers 10 tables. The transfer set covers 6 other tables from the same papers.
The single-prompt models received the relevant tables and values. Atlas selected rows and columns and ran the calculations locally.

In [one transfer case](eval/transfer/README.md#what-inspecting-the-formulas-revealed), Atlas reached the correct verdict after checking only one of two required bounds.
Reviewing the saved formula exposed the error. After fixes, Atlas scored 16/16 and 10/10 in regression runs on the same questions.

### Reproduction

| Dataset | Score saved answers offline |
| --- | --- |
| Original | `uv run python eval/check.py` |
| Transfer | `uv run python eval/check.py --transfer` |

Append `--replay` to either command to download the source PDFs, verify their SHA-256 hashes, and rerun the saved calculations without model keys.
See the [evaluation guide](eval/README.md#reproduce-the-scores) for fresh model runs and API requirements.

## Testing

Run these commands from the repository root after `uv sync --locked`.

| Check | Command |
| --- | --- |
| Core tests, offline | `uv run pytest -m "not live and not browser"` |
| Local suite including Chromium | `uv run pytest -m "not live"` |
| Full suite with live search and PDF downloads | `uv run pytest` |
| Harness adapter (Node.js 22+) | `node --test harness/test.js` |
| Lint | `uv run ruff check` |
| Formatting | `uv run ruff format --check` |
