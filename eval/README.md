# Can an agent check a table more reliably than a direct prompt?

The [16 questions](cases.json) ask for complete sets of results, counterexamples or a verdict when a measurement is missing. Ten tables come from three papers. Each case has a fixed expected status and a set of `table:column:metric` IDs. A prediction earns one point only if **both** the status and the entire set match. Order and duplicate IDs have no effect.

| Method | First run | Repeat 2 | Repeat 3 | First median time per question |
|---|---:|---:|---:|---:|
| DeepSeek V4 Pro, single prompt | 5/16 | 5/16 | 5/16 | 1.99 s |
| Research Atlas with DeepSeek V4 Pro, original | 14/16 | — | — | 2.91 s |
| Claude Opus 5.5, single prompt | 15/16 | 16/16 | 16/16 | 3.92 s |
| Research Atlas after checking units and metrics | 16/16 | 16/16 | 16/16 | 3.31 s |

The agent improved exact match over a single prompt to the same DeepSeek model by nine questions on the first run. Claude reached the same score as the revised agent on both repeats. The useful difference for a reader is that Atlas also provides the formula, the cells behind every comparison and links to the original pages.

We also tested [ten additional questions on six other tables](transfer/README.md). Atlas answered 9/10, direct DeepSeek 3/10 and direct Claude 10/10. After reviewing those errors, one more [regression run](results/scope-retest/atlas.json) on the original questions scored 16/16.

## What the comparison measures

- The [original code and questions](https://github.com/strangecreator/research-atlas/tree/d5c2b4a) were committed before the first run. The parser had already been checked on these layouts. The questions include 11 filters and five claims, two with unavailable evidence. The reference sets use a separate PDFium text extraction and decimal calculations, with individual checks for the verdicts.
- Direct methods receive one request per question with the relevant tables already selected, including row labels, settings and values. The shared prompt asks for JSON. DeepSeek uses temperature zero, thinking disabled and a 2,500-token output limit. Claude uses high reasoning effort via OpenRouter and a 16,000-token output limit. Neither direct method calls tools.
- Atlas starts each question in a fresh session with the paper selected. DeepSeek receives a table inventory with labels. For compound conditions it also receives candidate row IDs in a second request. The program resolves the rows and computes each comparison. Invalid decisions can trigger a correction request.
- All methods use cached papers. Timings include model latency and exclude download and PDF indexing. The methods have different inference budgets. The table measures the full answer process with preloaded documents. It leaves discovery, PDF coverage and passage quality for separate tests.
- A repeat reuses the same 16 questions. The sample is small and several questions share tables. The repeats show variability on this set.

## What went wrong

1. C05 put F1 in the language filter. C08 treated a relative reduction in error as a difference in points. The [tested revision](https://github.com/strangecreator/research-atlas/tree/8d2116d) distinguishes column labels from metrics and checks the units. For accuracy `a` and baseline `b` out of 100, a relative error reduction of at least 10% means `100 - a <= 0.9 * (100 - b)`.
2. The first Claude response to C01 failed the output contract. Its score counts that as a miss. The records contain parsed outputs only.
3. On C11, all three revised decisions used `abs(c - b) < 3` for “within 3 points.” The reference includes equality. Both expressions select the same IDs in this paper. The current code checks this boundary separately. A follow-up run of C11 produced the inclusive condition. A regression test uses a difference exactly on the threshold.

## Reproduce the scores

From the repository root, `uv run python eval/check.py` recomputes exact match from the [recorded outputs](results) offline. Use `uv run python eval/check.py --replay` to download the three PDFs, verify the SHA-256 hashes and execute every saved Atlas decision again. Replay uses local arithmetic and makes zero model calls.

A fresh model run uses the current implementation and consumes API credits. Configure `DEEPSEEK_API_KEY` for `atlas` and `deepseek` and `OPENROUTER_API_KEY` for `claude`. Use a fresh output directory for each repetition.

```sh
uv run python eval/run.py atlas --output .atlas/new-evaluation
uv run python eval/run.py deepseek --output .atlas/new-evaluation
uv run python eval/run.py claude --output .atlas/new-evaluation
```

The runner writes one JSON line per question as it finishes. The committed records are JSON arrays sorted by case. They contain model IDs, parsed answers, elapsed time, token counts when available and the Atlas decisions. The application never reads the benchmark.
