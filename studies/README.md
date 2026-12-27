# Reproduce the studies

Run `python3 studies/audit.py` to recompute the main totals from the public records without credentials, downloads or inference. It checks pairing, retries, test counts, timeouts, controlled combinations and retrieval ranks. This is a consistency check. Re-running the experiments themselves requires the upstream checkouts and runtimes below.

Use Linux, Python 3.11+, Git and bubblewrap with user namespaces enabled. The recorded runs used Debian 13 with `/usr/bin/python3` 3.13 for isolated checks. Run from the root of this repository. Put data and generated code in a separate scratch directory.

```sh
mkdir -p ../study
git clone https://github.com/DiyonGamage/LFRX.git ../study/lfrx
git -C ../study/lfrx checkout --detach d162d0724943b45367e8408f336f6f712a14fb60
git clone https://github.com/exercism/python.git ../study/exercises
git -C ../study/exercises checkout --detach 21db81a6072fafbf9986f10a8abd6c64613cbff8
git clone https://github.com/more-itertools/more-itertools.git ../study/iters
python3 studies/exercises.py ../study/exercises
python3 studies/iterators.py ../study/iters ../study/isolation.jsonl
```

The first Python command checks the visible and full suites against the reference implementations and the unfinished starters. The second prepares every combination of seven upstream fixes in more-itertools at `dee080e`. It reverses only the implementation changes, then runs 105 tests from the eight affected unittest classes. Each JSON row includes failing test names, with repetitions for subtests. A matching row means each toggled defect caused at least one failure in its corresponding test class and no other class failed. This is a controlled diagnostic of independent errors. No model is involved. You may see Git warnings about executable bits in the temporary fixture.

## Live studies

These commands spend provider quota. Set `OPENAI_BASE_URL` to a trusted HTTPS API ending in `/v1`. Provide `OPENAI_API_KEY` through a private environment variable. The models in the examples are provider labels used during the study. Substituting another model produces a different experiment. Use fresh output directories when rerunning. Outputs already present are skipped.

```sh
python3 studies/formats.py ../study/lfrx ../study/formats.jsonl glm-5.4 gemini-4-neon
python3 studies/regions.py ../study/iters ../study/regions.jsonl gemini-4-neon
```

The format study embeds each LFRX exercise between unrelated helpers. Each model has one answer per format with a 768-token requested output cap. Each edited file is checked against two public and eight withheld tests. Success also requires preserving the supplied surrounding text. The model gets the issue and source. The runner executes the tests. The exact search format is a simplified prompt experiment, with none of Aider’s matching heuristics or retry machinery.

The region study supplies the same known affected functions to each arm. One prompt requests full functions. The other requests only executable bodies and lets the host retain signatures and docstrings. It measures editing after perfect localization. Both arms use the same 105 checks. The preservation check compares parsed arguments and docstrings. Transport failures are recorded separately. Outputs are measured in characters because provider token accounting can include undisclosed context.

## Claude Code arm

Read the [comparison plan](plan.md). Set `CLAUDE_BIN` to the path of the standalone Claude Code 2.1.358 Linux executable. The same provider must expose Anthropic Messages with bearer authentication. The runner uses an offline namespace with an isolated home. A host-side relay forwards only Messages requests for the specified model. Only the relay sees the credential. The benchmark directory is disposable. Run untrusted code on a dedicated worker.

```sh
python3 studies/exercises.py ../study/exercises --arm claude \
  --model claude-fable-5.2 --output ../study/claude
```

The relay sets a user agent, supplies authentication, enforces a request ceiling and forwards the client’s native payload. It does not translate or answer model requests. Local output includes candidate source and may need review before sharing. Results only apply to these tasks and the endpoint at the time of the trial.

## Provider interruptions

The original format study includes all 24 scheduled cells. The diagnostic retry below repeats only rows which never returned a usable transport response. It uses the same model order and prompt as the original run. No parsed failure gets another attempt in that study.

```sh
python3 studies/recover.py ../study/formats.jsonl ../study/formats_retry.jsonl \
  formats ../study/lfrx glm-5.4 gemini-4-neon
python3 studies/regions.py ../study/iters ../study/regions_glm.jsonl glm-5.4
```

A response can stop early or fail to parse. That counts as a task failure. `unavailable` is reserved for transport or provider protocol errors. HTTP 503 means that the service reported an outage or queue limit. Status 0 marks a transport failure or an incomplete in-flight request.

The `claude-shell` arm runs the same seven fixtures in reverse order with Bash generally enabled inside the isolated namespace. For this sensitivity check, use a separate output directory. The main arm only allows the supplied test command through Bash. On timeouts the CLI did not return a final permissions report, so the number of denials is unknown.

```sh
python3 studies/exercises.py ../study/exercises --arm claude-shell \
  --model claude-fable-5.2 --output ../study/claude-shell
```

The region experiments also have separate files for provider-only retries.

```sh
python3 studies/recover.py ../study/regions.jsonl ../study/regions_retry.jsonl \
  regions ../study/iters gemini-4-neon
python3 studies/recover.py ../study/regions_glm.jsonl ../study/regions_glm_retry.jsonl \
  regions ../study/iters glm-5.4
```

## Composition and retrieval

Install PatchFinch in a virtual environment with `python3 -m pip install -e .` or set `PYTHONPATH=.` from the checkout. The offline composition study builds all 8,001 pairs, tests each distinct outcome and writes the full pair index locally.

```sh
PYTHONPATH=. python3 studies/combine.py ../study/iters ../study/combine
PYTHONPATH=. python3 studies/repair.py ../study/iters --preflight
```

The repair study generates independent, short public tests, confirms each bug fails its check and makes only that check and the source package visible to the harness. The entire original test module remains outside the task repository. The authorized edit target is a 173 KiB file. The host must choose regions without being given target line numbers. The runner grades the installed result on the same 105 upstream tests.

```sh
PYTHONPATH=. python3 studies/repair.py ../study/iters \
  --model deepseek-v4.1-flash-1017 --output ../study/repair
python3 studies/exercises.py ../study/exercises --arm finch \
  --model claude-fable-5.2 --output ../study/finch
```

The primary client run used PatchFinch revision `24a8f92` for the seven exercises. It uses 4 model steps, at most 8 additional probes, a 4,096-token output request, a 32,000-character input budget and the same 420-second task limit as Claude Code. The long-file runs use the repair driver introduced in `0b0e429`, comparing the harness from `24a8f92` with `cda5641`. Run that driver by absolute path from each harness checkout with `PYTHONPATH=.` and a different output directory each time. Both versions receive the same brief, files and limits.

## Second, alternating suite

The second suite uses both clients through the same Messages endpoint. It requires the same environment variables as the Claude Code arm. Read the [plan](plan.md) before running. Inspect the case list and preflight the grader before spending quota.

```sh
python3 studies/crossover.py ../study/exercises ../study/paired --model claude-fable-5.2 --preflight
python3 studies/crossover.py ../study/exercises ../study/paired --model claude-fable-5.2
```

## Identical-reply comparison

The following driver uses the same two hosted answers per triple for both selectors. It sends seven pairs of prompts, with transport retries. Each model receives all three requirements. The order of the issues is reversed for the second answer. The first selector tests the complete replies. The second can also test subsets and compatible changes from both. Both selectors require two public passes and the same external grader.

```sh
PYTHONPATH=. python3 studies/donors.py ../study/iters ../study/donors --preflight
PYTHONPATH=. python3 studies/donors.py ../study/iters ../study/donors
```

## Requested output budgets

The two budget studies require the environment variables from the live studies. A preflight runs without an API call. The first study uses seven triples of Python defects and the second uses six original pairs of JavaScript modules. The latter requires Node with the built-in test runner and TAP reporter. We used Node 24.22.3. The [comparison plan](plan.md) specifies the allocation and order.

```sh
PYTHONPATH=. python3 studies/budgets.py ../study/iters ../study/budgets \
  --model deepseek-v4.1-flash-1017 --preflight
PYTHONPATH=. python3 studies/node_pairs.py --preflight
```

Remove `--preflight` to run the Python study at revision `2ff57c2`. For the Node study, replace `--preflight` with `--model "$OPENAI_MODEL" --output ../study/node`. The reference programs only run during preflight.

## Local retrieval from Git history

No provider access is required. The driver reads Git objects and never executes source from the three projects. Each clone needs the 800 most recent commits at the given tip and their parents. Use complete histories when the tips have moved.

```sh
git clone --no-checkout https://github.com/pallets/click.git ../study/lookup-click
git clone --no-checkout https://github.com/pallets/flask.git ../study/lookup-flask
git clone --no-checkout https://github.com/pytest-dev/pytest.git ../study/lookup-pytest
PYTHONPATH=. python3 studies/history.py ../study ../study/ranks.jsonl
```

[The pinned tips](history.py) and [selection rules](plan.md#local-file-suggestions) define the cases. The runner considers eligible Python sources under `src`, tokenizes the parent versions and stores the target file and ranks. It writes no source or commit messages to the output.

## Patch reconstruction stress test

Run `PYTHONPATH=. python3 studies/roundtrip.py` with Git available. The seeded test generates 10,000 pairs of changes to independent files and checks that applying extracted line edits recovers the intended bytes of the UTF-8 text in either merge order. It then exercises 144 saved patch reconstructions, including new files, spaces and Unicode in paths, missing final newlines, BOMs and CRLF. All cases passed in the development environment. These checks exercise data handling without testing a model.

## Coupled migration stress test

Three Python writer/reader pairs have a working round trip and an outdated serialized representation. The preflight checks each starter, a deliberately incomplete writer-only solution and the complete reference. The live run makes at most two proposal turns per task. It removes variable unittest timing lines from the feedback before prompting in both arms. A control can reuse each exact reply only when its input strings match. Model text stays in memory. The records include hashes and request histories.

```sh
PYTHONPATH=. python3 studies/migrations.py --preflight
PYTHONPATH=. python3 studies/migrations.py --output ../study/migrations
```

The second command uses the three model labels listed in [the experiment plan](plan.md#coupled-migrations-with-identical-responses) and your configured provider. The control replays available replies without additional calls. Its elapsed time excludes inference, so the timings are incomparable.

For the separate one-turn joint reference, run `PYTHONPATH=. python3 studies/migrations.py --joint --output ../study/migrations-joint`. This sends new requests. It does not use the replay control.

## Replay original answer files

Keep both original output directories from the primary client benchmark. Run `PYTHONPATH=. python3 studies/gate_replay.py ../study/exercises ../study/finch ../study/claude ../study/gate-replay.json` on those directories. The runner checks each saved source file against its hash, splits out the originally withheld test methods and tries both public-only and gated installations in fresh workspaces. The public [results](../results/gate-replay.json) include the hashes and outcomes. Raw generated sources are excluded. New provider calls will produce different answers.

## Installed CLI and Click

Use the Click clone from the history study. Install the wheel into a fresh virtual environment and activate it. Run the preflight before spending provider quota.

```sh
python3 studies/click_cases.py ../study/lookup-click --preflight
python3 studies/click_cases.py ../study/lookup-click --output ../study/click
```

The second command invokes the installed `patchfinch` executable, checks that `fix` leaves source alone and invokes `replay --apply` on verified results. The [plan](plan.md#installed-cli-on-click-regressions) lists the hosted labels, limits and scope. Each exercise uses a parent source tree, one public method and a separate three-method suite. Only the preflight uses upstream fixed bytes.

The original installed runs used the wheel from `132bf51` with the driver in `233118a`. For the separately labeled diagnostic run, use `5d519f7` and add `--case environment` with a separate output directory.

## Installation boundary

Run `PYTHONPATH=. python3 studies/install_matrix.py ../study/iters ../study/install-matrix.jsonl` to exercise the installation path on 127 incomplete and complete combinations. The script uses source and tests from the same more-itertools revision as the composition experiment. It stops on an unexpected outcome or if any rejected patch reaches the project file.
