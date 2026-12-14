# Research Atlas

Research Atlas checks scientific claims against published papers.
It searches for studies, links quotations to their source pages and verifies numerical comparisons against the original table cells.

[Evaluation and saved answers](eval/README.md) · [DeepSeek Harness plugin](harness/)

**Does XLM-R match or beat mBERT in every language and metric in Tables 13–17 of the XTREME supplement?**

Research Atlas checks all 127 pairs. It finds 19 counterexamples. In [Table 14, page 7](https://proceedings.mlr.press/v119/hu20b/hu20b-supp.pdf#page=7), Korean exact match is 10.9 for XLM-R and 50.0 for mBERT. Click the row to inspect the two cells, open the original page or export the entire comparison to CSV.

![Research Atlas showing the question, counterexamples and paired scores](docs/reader.png)

## Start locally

Use [uv](https://docs.astral.sh/uv/) with Python 3.12. Run the commands from the repository root. The web client ships with the package.

```sh
git clone https://github.com/strangecreator/research-atlas.git
cd research-atlas
uv sync --locked
uv run playwright install chromium
```

For chat, create a private `.env` using [.env.example](.env.example). Set `DEEPSEEK_API_KEY` for `deepseek-v4-pro`. Alternatively, set `ATLAS_MODEL=z-ai/glm-5.3` and supply `OPENROUTER_API_KEY`. If a separate dotenv file holds the keys, point `ATLAS_ENV_FILE` at that file. Restart the server after changing configuration.

```sh
# Optional. Start local Langfuse before launching the server. Requires Docker Compose.
uv run python scripts/langfuse.py up

uv run atlas serve
```

Open [Research Atlas](http://127.0.0.1:8765). Start a new chat and ask “Does activation steering reliably change language model behavior?”
Atlas searches for papers, reads up to three PDFs and links each finding to a quotation on the original page.
Click a title in the answer to read the cited page. Expand the search results to see other candidates.

For a numerical example, choose **Check a claim · XTREME** and then ask “What if we only consider F1 in Table 13?” All 11 languages pass.
Russian questions work in the same conversation.

The paper reader, **Tables → Compare rows**, PDF viewer and structured CLI comparisons work without a model key. Chromium is used for search. The CLI and reader can also open local PDFs or supported publisher links directly.

## Conversation memory

Atlas saves the full chat in SQLite and restores it on reload. The model receives both sides of the conversation in order.
The dialogue budget is about 64,000 characters, including space for metadata. Longer chats keep the most recent complete exchanges in the prompt.
Search and comparison results are condensed. Scores are checked against the selected paper on each turn.
**New chat** starts a separate conversation with the same PDF library.
The terminal keeps context between calls using the same `--session` value. Harness uses a separate session for each conversation.

Try asking “Which tools do you have?” and then “Which of those work across two papers?”
For a comparison, ask “In Table 13, where does XLM-R beat mBERT by at least 5 F1 points?” and follow up with “What if the margin is 10?”
Atlas reuses the rows and metric for the same paper selection, then checks the new condition against the table.

## Work with papers

| Goal | How to try it |
|---|---|
| Investigate a claim | Ask “Does retrieval-augmented generation reduce hallucinations?” Atlas searches and compares studies. |
| Find literature | Ask “Find the BERT paper by Devlin et al. on arXiv.” Select a result or type “Open result 1.” |
| Check a quotation | Ask “What fraction of tokens did the BERT authors select for masking? Quote the paper.” Open the cited passage on [page 4](https://arxiv.org/pdf/1810.04805#page=4). |
| Find counterexamples | Select XTREME. Ask “In Tables 13–17, where is XLM-R strictly between mBERT and XLM?” Inspect the formula and click a score. |
| Compare papers | Select XLM-R, then **Add paper** and choose XTREME. Use the XNLI question below. |
| Inspect a trace | Open **Langfuse** beside a response. Select the model decision or the tool that produced the answer. |

**Saved on this device** lists PDFs you or Atlas opened, including uploads and downloaded samples.
**Try a sample** offers the remaining example downloads. Each sample moves into the saved list when opened.
The publisher label distinguishes different editions of the same paper.

The browser searches arXiv, Bing or DuckDuckGo in a fresh Playwright context. If a site presents a challenge, use **Open search in browser**, complete it there and paste the chosen paper link into Atlas. The [source resolver](src/atlas/sources.py) accepts arXiv IDs and selected academic HTTPS hosts. Upload a PDF for other publishers.

### DeepSeek Harness

Keep `atlas serve` running. In a second terminal at the repository root, run the launcher.

```sh
uv run python scripts/harness.py
```

The launcher uses `dsh` on the path or the macOS app bundle. Set `DSH_BIN` to the executable for another installation. The tested plugin targets [DeepSeek Harness v0.2.2-rc.1](https://github.com/deepseek-ai/deepseek-harness/tree/dsh-v0.2.2-rc.1). It starts an isolated profile in `.atlas/harness` on port 3086.

Select **Research Atlas** in the model menu. Send the question at the top of this page and click **Atlas** in the conversation header. The panel follows the active session and provides **Evidence**, **Outline**, **Tables** and **Source**. The chat adapter sends the current user text to the local service. Use the panel to upload PDFs.

### Terminal and MCP

```sh
uv run atlas add xtreme
uv run atlas list
uv run atlas verify 0fd30b1eaa95089ef33d '{"left":"XLM-R","right":"mBERT","op":">=","tables":["13","14","15","16","17"]}'

uv run atlas ask --session comparison --paper xlmr --reference xtreme \
  "For which XNLI languages are XLM-R (Cross-lingual Transfer, Table 1 in A) and XLMR (Table 8 in B) within 1.5 points of each other?"
```

The ID is the first 20 hexadecimal digits of the PDF's SHA-256 hash. If a publisher updates a PDF, use the ID printed by `atlas add`. The XNLI example aligns 15 columns by name and metric. Seven meet the condition.

For an MCP client, start `uv run atlas mcp` over stdio with the web server running. The [bridge](src/atlas/mcp.py) provides `search_papers`, `open_paper`, `list_papers`, `inspect_paper` and `verify_claim`.

## How a question becomes an answer

For a standalone scientific question, the [literature review](src/atlas/research.py) uses up to two queries.
The model ranks titles and available abstracts. Atlas tries up to five candidates to read up to three distinct PDFs.
It retrieves relevant passages, including the opening and conclusion when available.
The model selects evidence by study and excerpt ID. A separate model call sees only the selected evidence when composing the answer.
Atlas inserts the source text itself and checks numerical literals.
When the model classifies every finding as indirect evidence, Atlas leaves the question open.
This is a small sample of accessible papers. Inspect each passage to judge support for the interpretation.
If the evidence falls short, the chat shows the search results and explains what happened.

For questions about an open document, the workflow follows these steps.

1. **Read the article.** The [PDF reader](src/atlas/pdf.py) extracts text, section headings and labeled numeric tables. It keeps coordinates so each score can be highlighted on the original page. SQLite stores the local library and conversation history.
2. **Choose an action.** A [LangGraph workflow](src/atlas/agent.py) handles search, outline, passage retrieval, comparisons and clarifying questions. The planner uses the question, relevant dialogue history and a table inventory. The inventory includes labels and captions. The numerical arrays stay local.
3. **Run the check.** For a [two-row claim](src/atlas/verify.py), Atlas tests `(left − right) op margin`. A counterexample settles a universal claim. A witness settles an existential one. Unresolved evidence gaps yield an insufficient verdict. A mean requires a single table and metric.
4. **Handle compound questions.** A second model call binds variables to row IDs. The [expression interpreter](src/atlas/predicate.py) accepts decimal arithmetic, comparisons, absolute value and Boolean operations. The [alignment code](src/atlas/scan.py) joins columns across papers by label and metric, then evaluates the expression locally.
5. **Support text answers.** The [passage reader](src/atlas/reading.py) ranks excerpts by term relevance. It checks each quote against its passage and requires numerical literals to appear in the quotes. Readers can inspect the context to judge how well it supports the conclusion.

The reader handles text PDFs up to 30 MiB and 100 pages.
The table parser targets captioned rectangular results, including ruled tables with standalone numbers such as “TABLE II”.
For cells with a published ± value, the reader displays both numbers and the verifier compares the central estimates.
Scanned pages, plots and irregular layouts need a visual check.
When comparing publications, confirm that the task, evaluation settings and scales are comparable.

## Langfuse and data handling

The [Compose stack](compose.yaml) creates a local [Langfuse project](http://127.0.0.1:3106/project/research-atlas). Generated sign-in details are in `.atlas/langfuse.env` under `LANGFUSE_EMAIL` and `LANGFUSE_PASSWORD`. Keep this file with the persistent Docker volumes. Use `uv run python scripts/langfuse.py status` for container health and `uv run python scripts/langfuse.py down` to stop the stack. Set `ATLAS_TRACING=off` for sessions without tracing.

With local credentials configured, Atlas checks the Langfuse health endpoint before each turn.
If the service is offline, chat keeps working with local history. Tracing resumes for new turns when the service returns.

One trace covers one user turn. To export the CLI example above, wait for the observations to appear in Langfuse and run the following command.

```sh
uv run atlas export --session comparison --output .atlas/review
```

Open `.atlas/review/Langfuse.html` offline to inspect each step. The viewer includes the data from `Langfuse.json`. Repeat `--trace` with selected trace IDs or `--session` with session names to combine multiple conversations.

### Replay evidence without a model key

```sh
uv run atlas replay .atlas/review/Langfuse.json --fetch --output .atlas/recovered.json
```

Replay reads the original PDFs from the local library. The optional `--fetch` flag allows downloads of missing papers from supported publishers. The command checks each PDF's content ID, extracts the data again, executes the saved tool inputs and checks the result and final answer against the trace. The optional output file includes every recovered comparison and quotation. Use a new filename on each run.

This tests reproducibility given the recorded interpretation. Review the formula and research context to judge that interpretation.
Conversation replies, search rankings and requests for clarification remain recorded observations.

### What leaves the computer

- The local service binds to loopback. `ATLAS_HOME` defaults to `.atlas` and holds the library, sessions and local configuration.
- Chat sends the question, conversation history within the dialogue budget, document labels and, for text answers, retrieved excerpts to the configured model provider.
  A literature review also sends candidate titles and snippets to the model. Search sends queries to the chosen site.
- Langfuse records questions, answers, model decisions, tool summaries, timings and token counts. Review those contents before sharing an export.

## Evaluate and test

On [16 questions from three papers](eval/README.md), the original agent answered **14/16** exactly. Direct DeepSeek V4 Pro answered **5/16** and direct Claude Opus 5.5 answered **15/16**. Checking metric labels and relative changes brought Atlas to 16/16 in three runs on the same questions. Claude reached 16/16 in both repeats. The evaluation is separate from the application.

On [ten fresh questions about six other tables](eval/transfer/README.md), Atlas scored **9/10**, direct DeepSeek **3/10** and direct Claude **10/10**. The first-pass scores favor Claude. One correct Atlas verdict came from checking only one of two required bounds. The saved formulas made this visible. We added regression tests for the scope of each comparison.

```sh
uv run python eval/check.py              # Score stored predictions offline
uv run python eval/check.py --replay     # Download the papers and rerun saved formulas
uv run python eval/check.py --transfer   # Score the ten additional questions
uv run pytest -m "not live"              # Local tests, including Playwright
uv run pytest                            # Also request public pages and publisher PDFs
node --test harness/test.js              # Adapter checks with Node.js 22+
uv run ruff check src tests scripts eval/*.py
```

For a minimal environment, `uv run pytest -m "not live and not browser"` skips Chromium and live sites. The [evaluation guide](eval/README.md) covers fresh model runs and the scoring rules.
