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

## Should the host keep signatures and docstrings?

I compared two prompts with the same relevant definitions from the seven historical defects. In one arm, the model reproduced the entire function. In the other, the host retained the signature and docstring and asked for executable statements. This is an editing study with known function locations. The model did not see the upstream fix or any test source.

| Output required | Cases passing 105 tests and preserving the API and docstrings | Total reply characters |
|---|---:|---:|
| Whole functions | 12/14 | 19,858 |
| Executable bodies | 13/14 | 11,523 |

The body-only replies were 42.0% shorter in aggregate. That result did not hold on every task. For example, on the numeric range fix the Gemini label produced 1,638 characters for bodies and 1,078 for whole functions. All three observed failures involved custom exceptions in two functions. This small experiment gives stronger evidence about reply length than pass rates.

Both arms had six unavailable cells among fourteen initial requests. All twelve missing responses arrived on a separate transport-only retry. The two sweeps may have experienced different serving conditions.

[Gemini rows](../results/regions.jsonl) · [GLM rows](../results/regions_glm.jsonl) · [Gemini retries](../results/regions_retry.jsonl) · [GLM retries](../results/regions_glm_retry.jsonl) · [Protocol](../studies/regions.py)

## When can two incorrect patches make a correct one?

Start with all seven historical defects present. Each subset of the upstream fixes gives a potential patch. Remove the single complete solution, leaving 127 donors, including the unchanged source. Every donor still fails at least one test. Pass every unordered pair of distinct donors to the same line-change extraction, merge and materialization functions used by PatchFinch. The merger sees the bytes of the common ancestor and each proposed file. It receives no bug labels or expected output.

| Pair category | Pairs | Passed |
|---|---:|---:|
| Combined changes cover all seven fixes | 966 | 966 |
| At least one fix is missing from both | 7,035 | 0 |

All 8,001 merges produced the exact bytes expected for the union of those fixes. The runner grouped identical outputs by SHA-256 and executed the 105 tests once for each of the 127 distinct resulting files. That is 13,335 unit test executions. A repeated output reuses the same result. These are highly correlated cases from one module and include only compatible edits. They measure implementation correctness on this fixture. They do not estimate the likelihood of success on an arbitrary pair of model answers.

PatchFinch rejects two distinct changes that compete for the same source span. Even with disjoint spans, two changes can break each other. The [interaction tests](../tests/test_search.py) exercise both directions, including two individually helpful edits that fail when combined. The harness checks the combined code before selecting it.

[Summary](../results/combine/summary.json) · [Per-output checks](../results/combine/verification.jsonl) · [Exhaustive driver](../studies/combine.py)

## What happens when the function location is unknown?

The [long-file study](../studies/repair.py) restored each historical bug in turn. PatchFinch received one short new test, the task and permission to edit `more_itertools/more.py`. It had to choose among definitions in a 173 KiB file with a 12,000-character context limit. The rest of the 105-test upstream suite stayed outside the repair workspace. The hosted label was `deepseek-v4.1-flash-1017`. The cap was 900 requested output tokens per turn, up to three turns and six local probes.

| Defect | Initial ranking | With public call sites and Python operation hints |
|---|---|---|
| Falsey validator | Pass | Pass |
| Chunk size | Pass | Pass |
| Batch limit | Pass | Pass |
| Falsey exceptions | Public only | Public only |
| Huge range | HTTP 503 | HTTP 503 |
| Relative seeking | Pass | Pass |
| Reverse slicing | Public only | Pass |
| **Upstream passes** | **4/7** | **5/7** |

The [initial version](../results/repair-v1.json) selected eight of the nine affected definitions. The [revised version](../results/repair-v2.json) selected all nine. The improvement in selection was the addition of `numeric_range.__hash__`. Neither range request returned code. The improvement in passes was on **a different task**, slicing. Each version asked the service for a new solution, so the ranking change alone cannot explain that improvement. Every available response passed the public test on its first attempt.

These are development results. The new ranking rules were informed by this same set of cases. The range issue is a reminder that a useful prompt can still lead to no usable response. The two public-only exception repairs show why small, focused tests need broader regression coverage.

## Did live answers complement each other?

The [paired proposal study](../studies/donors.py) asked two hosted models to fix each of seven triples of defects. The two selection methods saw identical replies. One could test complete replies only. The other could also try individual changes or combine compatible changes.

* Seven of fourteen requests yielded usable replies. Both replies arrived for three triples, one reply for one triple, neither reply for three triples.
* Both selectors passed the public checks for **4/7** triples and the full suite for **2/7**. For the four triples with any response, the first usable proposal always passed the public checks.
* The search used **zero extra probes**. It had no occasion to combine partial answers. The two hidden failures exposed cases that the public examples did not distinguish.

This study found no measurable advantage for recombination. The 966 controlled passes above demonstrate that the implementation can merge independent edits when suitable inputs exist. They cannot predict how often two generated patches supply those inputs.

[All trials, both selectors and provider failures](../results/donors.json)

## Can a short title locate a likely file?

I froze the [file ranker](../patchfinch/locate.py) at `d2b4e79` and used [the prespecified selection](../studies/plan.md#local-file-suggestions) to find single-file changes in three repositories. Only Python files under `src` were eligible. For each change the input was a short commit title and the *parent* tree. No diff or post-change source was used for retrieval. The reference method sorts by the number of identifier matches. PatchFinch weights uncommon words with BM25 and gives extra weight to declarations and filenames.

| Project | Files per search | Queries | Raw first | PatchFinch first | Raw top 3 | PatchFinch top 3 |
|---|---:|---:|---:|---:|---:|---:|
| [Click](https://github.com/pallets/click/tree/fb0a8e1a6283e5267478120a6cc0a01909fff3b0) | 16–17 | 50 | 24 | 31 | 38 | 41 |
| [Flask](https://github.com/pallets/flask/tree/49943b5a94413a530761350f04e896f76e8d620e) | 22–24 | 36 | 10 | 14 | 16 | 20 |
| [pytest](https://github.com/pytest-dev/pytest/tree/b252dc21da10c669486b2ace7b052a6b049b7e4b) | 80–81 | 50 | 20 | 33 | 31 | 40 |
| **Total** | | **136** | **54** | **78** | **85** | **101** |

PatchFinch placed the changed file first in **57.4%** of queries, compared with **39.7%** for raw counts. It gained 37 first-place matches and lost 13. Both methods missed the top spot for 45 queries. Asking for three suggestions raised PatchFinch coverage to **74.3%**. No model requests were needed.

These are related commits in just three projects. A commit title can name the function more precisely than an issue description. Filtering to implementation modules in a known source directory makes this easier than searching the whole checkout. The file actually changed is a useful proxy, and other suggestions may also be relevant. This measures file selection, without measuring code generation. The local command leaves the choice of what to share to the user.

[All 136 ranks](../results/history.jsonl) · [Selection and scoring](../studies/history.py)

## Should a fixed output allowance be split across turns?

The [seven triples](../studies/budgets.py) each combine three historical defects in the same Python module. The [plan](../studies/plan.md#output-budget-allocation) compared one request for up to 1,536 output tokens with up to three requests for 512 each, prioritizing a different defect per turn. Both used the hosted `deepseek-v4.1-flash-1017` label at PatchFinch revision `2ff57c2`. These are requested caps. There was no independent measurement of generated tokens.

| Arm | Scheduled | Public pass | All 105 tests | Timed out | Other provider failure |
|---|---:|---:|---:|---:|---:|
| One longer turn | 7 | 1 | 0 | 5 | 1 |
| Three priority turns | 7 | 1 | 0 | 5 | 1 |

The two public passes were on different triples and both included the custom exception task. Both programs failed upstream tests. In the three-turn arm, two other runs retained partial changes before a later request failed. The runner graded only installed outputs. The unchanged starters in failed runs count against completion.

Across both arms, the endpoint returned five HTTP 200 responses, twenty HTTP 503 responses and ten requests with no completed response before the limit. **No pair completed on both sides.** This study cannot tell us which strategy works better. It did expose a practical need for [resuming partial work](guide.md#4-review-resume-and-install) and explicit opt-in fallback. Neither feature was used in these measurements.

[All fourteen outcomes and request histories](../results/budgets.json)

## Should the model edit one file at a time?

Six [original JavaScript tasks](../studies/pipelines.py) each require two CommonJS modules. The host supplies three public tests, then stages six separate edge cases only after confirming the public result. Both arms must pass each suite twice on fresh copies. One arm can edit both modules with a 640-token output request. The other has two 320-token requests, one editable file per turn. The order alternates. Both have 300 seconds per task and the same hosted `gemini-4-neon` label. See [the plan](../studies/plan.md#two-file-node-tasks) and [driver](../studies/node_pairs.py) at revision `2bdb6f7`.

| Task | Joint | One file per turn |
|---|---|---|
| Interval coverage | Pass | Pass |
| Escaped keys | Pass | Timeout |
| Credits and settlement | Unavailable | Pass |
| Alias resolution | Pass | Pass |
| Counter rollover | Unavailable | Unavailable |
| Unicode run-length slices | Pass | Pass |
| **All scheduled** | **4/6** | **4/6** |

Both arms passed all three cases where both finished. On those cases the joint arm used 3,617 reply characters, and the split arm used 3,676. File-scoped turns can keep each request small, but here they gave no reduction in total output. The joint arm encountered thirteen HTTP 503 responses. The split arm encountered fifteen plus one interrupted request. In the timeout case the first turn reduced the public failure count from three to two. The second turn did not finish.

Every public pass survived the independent gate in this small study. All eight successful runs selected a direct model proposal. The default stays joint editing. Use `--by-file` when a single file fits and several together would exceed the reply budget, or when a model repeatedly rewrites unrelated files.

[All twelve outcomes, checkpoints and request sizes](../results/node.json)

## Can real replies repair a coupled writer and reader?

Consider a timestamp stream. The writer used to return `[10, 13, 12]`. The new format requires `[10, 3, -1]`. The writer must now encode differences, and the reader must accumulate them. The original writer and reader round-trip correctly. Replacing either one in isolation breaks that round trip.

I designed [three migration tasks](../studies/migrations.py) like this. Each has two public checks and twelve external tests. One turn can edit the writer, the second the reader. The control uses the same ranking and probes but skips combination. It replays exactly the same hosted responses from memory, checking prompt equality before each replay. A separate joint arm can return both files in one fresh answer. The two-turn arm requests up to 512 tokens per answer and the joint arm up to 1,024. Both allow provider fallback. See [the plan](../studies/plan.md#coupled-migrations-with-identical-responses).

| Representation | Two turns, combination enabled | Identical replies, combination disabled | Fresh joint answer |
|---|---|---|---|
| Run-length pairs | Pass, combined | Budget exhausted | Pass |
| Timestamp deltas | Pass, combined | Budget exhausted | Pass |
| UTF-8 length prefixes | Provider unavailable | No replies to replay | Pass |

In both matched pairs the first proposal failed one public check and the second failed two. The host kept both as possible sources. One additional combination probe produced a candidate that passed both checks and all twelve external tests twice. Without combination the same replies produced no verified change. The timestamps case used a writer from the GLM label and a reader from the Claude Fable label. Both run-length replies used the Gemini label.

This shows why retaining a regressing partial answer can be useful. It does **not** show that forcing a split improves performance. These cases were designed to make partial edits interact. The ordinary joint arm solved all three, used fresh replies and ran later under different gateway conditions. Use a joint edit when it fits. The earlier unforced [live study](#did-live-answers-complement-each-other) had no extra solves from combination.

[Matched replay and response hashes](../results/migrations.json) · [Independent joint arms](../results/migrations-joint.json) · [Reproduction](../studies/README.md#coupled-migration-stress-test)

## Can the installed command repair a larger library and replay it?

I installed the wheel in a clean Python 3.11 environment and tested five [hand-selected Click regressions](../studies/click_cases.py). Each task started from the parent of the upstream fix. The harness knew which file to edit. It selected the regions itself. One public example and three external test methods covered a narrow slice of behavior. I checked that the original failed the public example and the upstream fix passed both suites. The full Click test suite was outside the scope of this smoke test.

| Upstream change | Label returning the candidate | Result after offline replay |
|---|---|---|
| [Indexed terminal colors](https://github.com/pallets/click/commit/07c909f23f0f83b5ca137c167b9a134d66201f67) | GLM | Verified and reproduced |
| [Abbreviations in help](https://github.com/pallets/click/commit/f67c2bb6c2f055c1c7a57cd46c3697fc26a7742e) | Claude Fable | Verified and reproduced |
| [Help option order](https://github.com/pallets/click/commit/047adef258fc25566163ffc3efd14effc0ef7352) | Gemini Neon | Verified and reproduced |
| [Sentinel identity](https://github.com/pallets/click/commit/f58ca3e81424a35626c8a475eb59ab95589008ce) | Gemini Neon | Verified and reproduced |
| [Environment variable error hint](https://github.com/pallets/click/commit/c53d3732b98c764932e146c007146ad402acb229) | GLM | Two syntax failures, no installation |

**Four of five** repairs passed both suites twice and installed byte for byte on independent replay. The first two used fallback labels following gateway errors. The failure on the error hint occurred despite ranking the intended method first. The harness caught both invalid proposals before executing them. The runs used the installed package from `132bf51`, the [recorded limits](../studies/plan.md#installed-cli-on-click-regressions) and bearer-authenticated Chat Completions.

The new syntax diagnostic in `5d519f7` includes the Python version, line, column and a bounded excerpt when available. The separate follow-up on the failed case passed immediately using Gemini Neon. Because the first reply parsed, the new diagnostic was never used. This follow-up does not change the original 4/5 or demonstrate a benefit from the diagnostic.

[Original five records](../results/click.json) · [Single follow-up](../results/click-followup.json)

## Does a rejected combination ever reach the working tree?

I started each run with all seven more-itertools bugs present and built one candidate for each nonempty subset of the seven original fixes. The only public example covered relative seeking. The external gate ran all 105 tests from the eight affected upstream classes. Each replay was allowed to install its patch in a fresh disposable checkout.

| Outcome | Candidates |
|---|---:|
| Failed the public example | 63 |
| Passed the example, rejected by the gate | 63 |
| Passed both suites twice and installed | 1 |

All **126 rejected candidates** left the target bytes unchanged. The one complete repair installed the exact expected bytes. The distribution follows directly from the fixture design. Half of the subsets include the fix for the public example and only one subset contains all fixes. This checks the installation boundary. It does not estimate a real-world false-positive rate.

[Every candidate and decision](../results/install-matrix.jsonl) · [Replay driver](../studies/install_matrix.py)
