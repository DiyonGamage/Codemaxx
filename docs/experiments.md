# What did the edit format change?

The first question was how much text a model needs to reproduce to fix one Python function. I used four [LFRX tasks](https://github.com/DiyonGamage/LFRX/tree/d162d0724943b45367e8408f336f6f712a14fb60/benchmarks/paired) and two hosted labels, `glm-5.4` and `gemini-4-neon`. Each task has two public tests and eight withheld checks. I added unrelated helpers around the target and required them to stay unchanged. The model saw the same source and issue in every format. Each request asked for at most 768 output tokens. The model never received test feedback.

### Comparison on matched tasks

| Format | Passed checks and preserved surrounding code | Total reply characters | Median characters |
|---|---:|---:|---:|
| Whole file | 6/7 | 8,011 | 1,025 |
| Exact search and replacement | 7/7 | 5,498 | 765 |
| Target function only | 7/7 | 4,370 | 525 |

This table includes only the seven task/model pairs where all formats produced a response, after one retry of missing responses. The function-only prompt reduced the total reply length by **45.5%** relative to the whole-file prompt in those pairs. The one observed difference in passes is too small to establish a quality advantage. Character counts do not measure billed tokens or latency.

[First pass](../results/formats.jsonl) · [Transport-only retries](../results/formats_retry.jsonl) · [Study implementation](../studies/formats.py)

The first pass had 19 responses from 24 scheduled cells. Only four pairs had responses for all formats. All three formats passed in those four pairs. The function-only replies used 3,256 characters to the whole-file replies’ 5,353. The retry produced four more replies. GLM on the inventory task still had no function-only response. On that unmatched task the GLM whole-file answer passed, and its search answer failed to parse. The matched table therefore omits a real search-format failure. Across all received responses, whole-file and search each passed 7/8 and function-only passed 7/7. Counting the missing reply as a failure would give 7/8 for all three formats.

## Can tests distinguish independent changes?

I took [more-itertools at dee080e](https://github.com/more-itertools/more-itertools/tree/dee080e17b6f9130c3e381f49578caa258e08a36) and reversed seven real fixes to its 173 KiB `more.py` module in every possible combination. Each fixture kept the current tests. The [fixture generator](../studies/iterators.py) lists the seven source commits, covering seeking, large ranges, chunk sizes, reverse slices, validators, exception handling and batch limits.

Across **128 source variants and 13,440 test executions**, the set of failing test methods always equaled the union of the sets observed for the individual regressions in that variant. There were 13 distinct failing methods across the seven single reversions. A subtest can report the same method more than once. [All diagnostic rows](../results/isolation.jsonl) retain these repetitions.

This result makes these particular fixtures useful for measuring whether a harness can combine independent partial repairs. They are deliberately separate defects within one library. Real changes can interact. A harness must run the combined candidate through the verifier even if every part helped on its own.

## Limits of the evidence

These are small, public exercises or known regressions. Training exposure is possible. The host supplied function locations in the format studies. Neither study measures end-to-end repository navigation. The hosted model names are labels returned by a third party. No local model was used. The experiments do not establish results for any particular parameter count.

See [reproduction instructions](../studies/README.md) and [the research notes](research.md).
