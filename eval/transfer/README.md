# Ten additional questions

The first evaluation reused its 16 questions while the agent was being improved. To check transfer, we [fixed another ten questions and their expected answers](https://github.com/strangecreator/research-atlas/tree/3536101/eval/transfer) before making any model calls on them. Each method ran once. The [same scoring rule](../README.md) requires an exact status and measurement set.

The six tables are distinct from the original evaluation tables. The paper layouts were familiar from development. We checked [XTREME Tables 9, 11 and 12](https://proceedings.mlr.press/v119/hu20b/hu20b-supp.pdf#page=6), [XLM-R Table 3](https://aclanthology.org/2020.acl-main.747.pdf#page=8) and [BERT Tables 3 and 4](https://aclanthology.org/N19-1423.pdf#page=7). Reference measurements come from a separate PDFium text extraction, decimal comparisons and direct inspection of the missing score and two human baselines.

| Method | Exact matches | Median seconds |
|---|---:|---:|
| DeepSeek V4 Pro, single prompt | 3/10 | 2.01 |
| Research Atlas with DeepSeek V4 Pro | 9/10 | 3.22 |
| Claude Opus 5.5, single prompt | 10/10 | 3.57 |

Atlas improved on direct DeepSeek by six answers. Claude scored highest. Each direct model received the relevant tables with scores. Atlas had access to the full paper inventory and its local tools. The [original outputs](results/first) retain the first predictions, including the failures.

## What inspecting the formulas revealed

- T03 included the published average among languages. This added one extra ID and cost a point. The same issue in T07 left the answer set unchanged because the average fell outside the requested interval.
- T09 correctly returned insufficient evidence. The decision put F1 in the column field. The relevant column was Dev, and the score was missing there.
- T10 returned the expected verdict but checked only the lower of two bounds. The BERT-LARGE Test score of 86.3 falls between 85.0 and 88.0. Checking both comparisons matters even when one happens to produce the same verdict.

These examples show what the exact-match metric misses. It measures the returned IDs and status. Only Atlas exposes the formula used internally, so the recorded decisions also allow a separate review of the interpretation.

## Follow-up after inspecting the errors

The planner now separates individual results from aggregate columns, checks metric and split labels before a two-row comparison, and routes questions with three named rows through the expression interpreter. In [one rerun](results/scope-retest/atlas.json) it returned 10/10 exact answers. This is a regression test on familiar questions. The saved T07 decision omitted the English training column from the evaluation scope, which left the answer set unchanged. For T09 it selected Dev F1 and for T10 it checked both human baselines.

We subsequently added a check for dropping the training language from a general evaluation question. A targeted T07 run evaluated all seven languages and returned the expected three results, including the two differences exactly equal to 0.3.

Run `uv run python eval/check.py --transfer --replay` to download the papers and replay the recorded decisions. For a fresh model run use `uv run python eval/run.py atlas --transfer --output .atlas/transfer`. The other methods accept the same flag.
