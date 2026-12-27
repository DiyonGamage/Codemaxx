# Comparison plan

Recorded before the live exercise runs. The experimental question is whether a focused repair loop can solve these tasks under the same time allowance as an interactive coding client.

* Use every exercise rated at least 7 at [exercism/python 21db81a](https://github.com/exercism/python/tree/21db81a6072fafbf9986f10a8abd6c64613cbff8), in upstream configuration order. There are seven exercises. Remove every third test method in source order from the working copy. Confirm the starters fail and upstream examples pass both splits.
* Give each client the same issue, source and public tests. The new harness can receive file contents directly. The official CLI can use its tools to read, edit and test. Allow 420 seconds per task including provider delays. The clients control their own request patterns. This is a wall-clock comparison, with unequal token counts possible.
* Use the hosted label `claude-fable-5.2` for both clients. The provider offers Anthropic Messages and OpenAI Chat Completions. Endpoint labels are unverified. The comparison measures the clients as served here, including the protocol difference. It cannot identify the actual weights behind either route.
* Use the official standalone Claude Code 2.1.358 binary in print mode with an empty home and no project configuration. Restrict its tools to repository work and the test command. Supply the new harness the same workspace and verifier. Each attempt starts fresh. Run the CLI baseline first. Use separate suites to develop the harness. Keep the CLI's answer files out of model prompts.
* After each attempt, copy only the requested file to a fresh, isolated directory with the original tests. A scored success requires completion within the limit plus all tests passing. Record visible and full scores separately. Preserve diagnostics for timeouts and failed requests. Report all scheduled tasks, then pairs excluding infrastructure failures. No retries of a completed answer to improve its score.
* Publish summary rows including durations, requests and hashes of candidate files. Never publish provider credentials or HTTP bodies. One trial per arm per task cannot support a claim of general superiority. The source exercises are public and may be in training data.

## Sensitivity check planned after the first baseline

The primary client run recorded seven denied tool calls across five successful jobs. The count is unknown on the two timeouts. To check the effect of the tool restrictions, repeat all seven Claude Code tasks once in reverse order with Bash allowed in the disposable offline namespace. This is a separate, secondary run. Keep the same model, client version, deadline and grading. The original results remain the primary comparison. Other than ordinary variation, the timing of provider congestion can affect either run. Record the count of tool permission denials on completed jobs. No candidate from the second run will be substituted into the first.

## Natural combinations, scheduled before generating the donor answers

The exhaustive merger test uses deliberately complementary changes. To estimate whether live model proposals also complement each other, run seven groups of three real historical defects. The groups are overlapping consecutive triples in a fixed cycle (seek, chunk, range, bucket, slice, exception, count). This is a development set. It was used to refine retrieval and is not an independent estimate of the locator's generalization.

For each group request two independent complete solutions against the same broken snapshot. Use the hosted Gemini and GLM labels, alternating which answers first. Reverse the order of the three requirements for the second answer. Request 640 output tokens and allow 18,000 input characters. Neither response sees the other. Compare two selectors on **the same replies**. The first accepts only complete proposals. The second can also try up to ten combinations or subsets. Each selector stops at its first candidate twice passing the three public checks. The external grader runs all 105 original tests. Report visible success and grader success independently, including unavailable replies and extra local checks. Do not substitute the controlled merger score for this result.

## Alternating second suite

A new seven-exercise suite at difficulty 6 uses deterministic Python exercises in upstream configuration order, excluding the stochastic birthday simulation and the cipher exercise. It has 103 tests including 31 withheld. Use the same task preparation and 420-second limit as before. Start with Claude Code for the first task, then alternate which client runs first on each task. Run clients sequentially. Both use the same `claude-fable-5.2` label over the same provider's Messages API. Use the original restricted command set for the official CLI. PatchFinch uses a single text request per attempt and the same cap as in the primary run. The client implementations still differ in streaming and tool calling. Report these trials separately because the suite and protocol changed. Count all scheduled tasks and explicitly distinguish infrastructure failures. Do not resample to replace failed tasks.

## Output-budget allocation

The first live combination study had zero opportunities for a successful recombination. The next question is whether a constrained model gets further if allowed to work on one priority per turn. Use the seven underlying more-itertools faults with a different grouping, selecting offsets 0, 1 and 3 around the same seven-element cycle. Each pair of bugs occurs together once. This is another development experiment on the same defects.

Compare one response of up to 1,536 requested tokens with up to three responses of 512 requested tokens each. The latter adds a different priority on each turn. Supply the same full task, public tests, 18,000-character context limit, six extra probe budget and 420-second wall allowance per arm. Alternate which goes first. Use the hosted DeepSeek Flash 1017 label throughout. Retries and prompts can increase total provider work in the three-turn arm. The gateway may not strictly enforce output token limits. Report the visible and 105-test outcomes for every case, with infrastructure failures identified. Keep each first recorded arm.

## Two-file Node tasks

Six original JavaScript tasks each require two interdependent modules. Use one public test per module and one integration example, with a separate six-case acceptance suite outside the repair workspace. Confirm that the starter and both single-module reference implementations fail the public checks. Confirm that both completed modules together pass both suites. The repair loop receives only the task, starter modules, three public cases and their diagnostics.

Compare a single joint answer with a 640-token requested cap against two successive 320-token answers, one editable file per turn. The second turn sees its sibling file as a reference and the current failure evidence. Give each arm up to four extra local probes and 300 seconds, including verification. Alternate the first arm. Use a single hosted label selected by availability before starting. Count all scheduled tasks. Report provider outages, public passes, external passes and whether a combined or isolated patch was selected. The two arms can consume different amounts of input and provider time. The designed tasks favor changes that divide cleanly between files.

## Local file suggestions

Freeze the local file ranker before testing it on three independent repositories. Take the newest 50 eligible non-merge commits among the top 800 commits by Git log order at the pinned tips of Click, Flask and pytest, or all eligible commits if fewer. A subject must contain an inflection of fix, avoid, handle, ensure, prevent, correct, restore or support. Require one modified existing Python file under src and no other Python changes there. Changes to documentation and tests outside src are allowed. Keep terse and ambiguous titles.

Use only the subject as the query, and only Python files under src at the parent commit as the corpus. Include dunder and utility modules. Score whether the modified filename appears first or among the first three suggestions. A missing suggestion is a miss. Compare against ranking by raw counts of matching identifiers with the same tokenization and filename tie-break. Report the number of files. The modified file is a proxy for relevance. This is a narrowed search inside known source trees and a test of textual retrieval only.

The Node runs use `gemini-4-neon`. Of four additional labels checked with a short JavaScript request, this was the only one to return usable code within one minute. The other two HTTP 503s and one timeout do not measure code quality. The Python experiment stays on the previously registered label.

## Coupled migrations with identical responses

The earlier natural donor study had no opportunities for composition. Create three deliberately coupled Python tasks that change the representation exchanged by a writer and a reader. The starting pair round-trips but fails a new wire-format assertion. A writer-only reference fixes that assertion and breaks the round trip. Both reference modules together must pass all checks. Use three different operations, covering run-length packing, timestamp deltas and UTF-8 byte lengths.

Use two file-scoped turns, writer first, 512 requested output tokens per turn, 12,000 input characters and 300 seconds of live search per task. Start on the hosted Gemini Neon label and permit explicit GLM and Claude Fable fallbacks on the same endpoint within three retries. The harness records requested labels. Issue no replacement calls for a failed task. Keep the gate tests outside the workspace. Use a search control that skips only combination while retaining the same isolation probes and ranking. Feed the control the same responses from memory and check the prompt strings byte for byte. If prompts diverge or a response is missing, do not report that pair as matched.

Success requires two public passes and two gate passes. Report all scheduled and matched tasks, failures, actual patch sources and probe counts. This is a targeted integration test. It deliberately gives the model separate files, so it cannot measure superiority to a model free to edit both in one answer. These results cannot estimate the frequency of beneficial combination on ordinary tasks.

### Joint-edit reference

Before collecting the migration replies, add a separate reference with ordinary simultaneous access to both modules and one answer of up to 1,024 requested tokens. Use the same provider labels, retries, issue, checks, external gate and 300-second deadline. Run all three joint requests after the two-turn study. Each joint run gets a fresh reply. Sequential order, congestion, different input budgets and provider routing may all affect this comparison. The joint arm is context for the stress test. Only the replay control uses the same answers.

## Installed CLI on Click regressions

Run five hand-selected fixes from pallets/click. These cover colored terminal output, short help, stable option order, sentinel copying and environment-variable hints. They were chosen for tests that can run without third-party dependencies. Source trees come from each fix's parent. Use the known source **file**, without disclosing the solution or passing a manual function focus. Show the issue and one new public test. Keep a separate three-method gate out of the project. Validate the public test on both the original and the fixed source, and the gate on the fixed source. These are independently written tests based on the upstream changes. They cover only part of the Click suite.

Use the installed CLI with its default context size, at most two proposal turns, a 1,200-token requested cap, four probes, 90 seconds per request and a 230-second overall repair allowance. Use Gemini Neon with GLM and Claude Fable as explicit fallbacks. Each verified result must be reapplied by offline replay and match the tested bytes. Do not resample. Report all scheduled results and separate external rejections from infrastructure failures. This is a smoke test, not a client ranking.

### Follow-up on a syntax failure

The original installed test scored four of five on Click. Both replies on the environment-variable hint case failed Python parsing. Keep that record and score. After adding the rejecting Python version, column and a bounded line excerpt to subsequent prompts, repeat only this case once in a diagnostic directory with the same Python 3.11 CLI environment and budget. A different response or fallback label can change the outcome. The result cannot isolate the effect of the feedback. If the first answer parses, the new feedback is never exercised.
