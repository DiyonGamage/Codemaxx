# PatchFinch

**A coding harness for models with tight output budgets.** Give it a failing check and the files it may edit. The model writes small pieces of code. PatchFinch handles file selection, patching, retries and verification.

![The scripted parcel demo combines a weight fix and an insurance fix from two failing proposals, then checks the result twice.](docs/repair.svg)

[Run the example](#try-it-without-an-api-key) · [CLI guide](docs/guide.md) · [Safety and data flow](docs/safety.md) · [Experiments](docs/experiments.md) · [Claude Code comparison](docs/comparison.md)

## Try it without an API key

Use Python 3.11 or newer. PatchFinch has no runtime package dependencies. Default verification uses Linux, bubblewrap (`bwrap`), `prlimit` and enabled user namespaces. Git is required to replay or resume a patch.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
patchfinch demo
```

The demo runs two scripted replies against a disposable parcel calculator. The first rounds weight correctly and undercharges for insurance. The second fixes insurance and loses the rounding fix. PatchFinch tests individual changes, tries a compatible combination and checks that combination again on a fresh copy.

```diff
-    return grams // 1000
+    return (grams + 999) // 1000

-    return 0
+    return cents * 2 // 100
```

Expected final line is `VERIFIED · combine · 7 checks`. On a machine without bubblewrap, use `patchfinch demo --trust-check` for this built-in example. The demo uses no inference service.

## Make a real repair

Start in the checkout. These two commands run locally without executing project code or contacting a provider.

```sh
patchfinch locate "billable_kg and insurance" -C examples/parcel

patchfinch inspect "Round grams up to kg. Charge 2% insurance, rounding cents down." \
  -C examples/parcel --edit quote.py --read test_quote.py
```

Set `OPENAI_BASE_URL` to your trusted HTTPS API root, typically ending in `/v1`. Set `OPENAI_MODEL` to a model offered by that service. Supply `OPENAI_API_KEY` through your environment or secret manager. The default protocol is Chat Completions. Use `--protocol messages` for a bearer-authenticated Messages gateway.

```sh
patchfinch fix "Round grams up to kg. Charge 2% insurance, rounding cents down." \
  -C examples/parcel --edit quote.py --read test_quote.py \
  --check "python3 -m unittest -q" --gate examples/parcel_gate.py \
  --steps 3 --max-tokens 600
```

This sends the task, selected source, references and public failure evidence to the configured provider. Review the [data flow and execution limits](docs/safety.md) before running on your own code. The external gate suite is staged only after the final model request.

**Source files stay unchanged by default.** Review `candidate.patch` and `report.json` in the printed run directory. To recheck and install a reviewed change, replace the example run path below with that directory.

```sh
patchfinch replay examples/parcel/.patchfinch/run-EXAMPLE \
  -C examples/parcel --edit quote.py --check "python3 -m unittest -q" \
  --gate examples/parcel_gate.py --apply
```

Replay needs no provider. It checks the original snapshot, reconstructs the candidate in a disposable directory and runs only the commands you specify.

## When the model struggles

| Symptom | What to try |
|---|---|
| A large Python module crowds out the task | Use `--focus Cart.total --mode body` to keep the signature and docstring in place. |
| The model overwrites a sibling file | Use `--by-file` to rotate edit access while keeping the other selected files visible. |
| The reply keeps addressing the same requirement | Repeat `--part` with the priorities in turn order. |
| A proposal fixes one bug and introduces another | Allow a few extra test runs with `--probes 8` to isolate changes and combine compatible edits. |
| A model is frequently unavailable | Set `--fallback-model` to an approved label on the same service. Retries stay within the configured budget. |
| The provider times out after partial progress | Use `fix --resume RUN` with the same task, authorizations and gate. The previous patch is checked again. |
| Visible tests pass on an incomplete solution | Provide a separate `--gate` suite. A rejection ends the run without sending the failure back to the model. |

Start with a small project and deterministic tests. Python gets syntax-aware editing. Other UTF-8 files use whole-file replacements and must fit the context budget. This is a targeted repair tool. It does not provision project dependencies, run model-chosen shell commands or push code.

## What the evidence supports

| Question | Result |
|---|---|
| Can a model spend less output on boilerplate? | [Body-only replies](docs/experiments.md#should-the-host-keep-signatures-and-docstrings) used **42% fewer characters** than whole functions. They passed 13/14 cases versus 12/14 with known edit locations. |
| Can a local search narrow down the files? | In [136 historical changes](docs/experiments.md#can-a-short-title-locate-a-likely-file), the changed file ranked first **78 times** versus **54** for raw identifier counts. |
| How often does combining answers help? | [Controlled pairs](docs/experiments.md#when-can-two-incorrect-patches-make-a-correct-one) yielded 966 passing combinations out of 8,001. The first [live study](docs/experiments.md#did-live-answers-complement-each-other) found no extra solves. In a [deliberately coupled test](docs/experiments.md#can-real-replies-repair-a-coupled-writer-and-reader), combination rescued both available reply pairs. A joint answer solved all three tasks. |
| Should files be edited separately? | [Six two-module JavaScript tasks](docs/experiments.md#should-the-model-edit-one-file-at-a-time) scored **4/6** in both modes. Joint editing remains the default. |
| Did it outperform Claude Code? | [The primary seven exercises](docs/comparison.md) scored **6/7 versus 5/7**. Excluding two timeout pairs left both at **5/5**. Tool-call compatibility problems affected the comparison. |

These small studies used third-party hosted labels. Model identity and size could not be verified. The results support narrower edit formats and suggest useful search strategies. They do not establish general superiority or perfect correctness.

## Explore the work

* [GitHub workflow research](docs/research.md) links to the sampled projects and revisions.
* [Study plans](studies/plan.md), [reproduction commands](studies/README.md) and [result records](results/) include transport failures and negative results.
* [The search loop](patchfinch/engine.py) and [its tests](tests/test_search.py) show how candidates compete and combine.
* Run the offline unit tests with `python -m unittest discover -s tests -v`. On Linux with Node and bubblewrap, set `FINCH_SANDBOX_TESTS=1` to exercise isolation too.
