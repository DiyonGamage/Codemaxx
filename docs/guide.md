# CLI guide

Use `patchfinch COMMAND --help` for the full option list. Run from an installed checkout or substitute `python -m patchfinch` for `patchfinch`.

## 1. Find a small edit surface

```sh
patchfinch locate "Cart.total rounds tax twice" -C shop/src --limit 5
```

This command ranks source and configuration files using local identifier matches, filename matches and declaration lines. It prints likely locations and matching words. It never executes the repository, calls an API or authorizes a file. Terms must contain at least three characters. Search inside the implementation directory to exclude test and fixture matches. Use `--json` for scores, paths and line numbers. Scores are relative to this query and directory.

For repair, pick a project root containing the code and public checks. All edit, create and read paths are relative to that root. Run and gate paths are relative to the current shell. File lists are explicit and repeatable.

| Flag | Role |
|---|---|
| `--edit src/cart.py` | Authorize changing an existing source file. |
| `--create src/tax.py` | Authorize a new file in an existing directory. The new path must be absent. |
| `--read tests/test_cart.py` | Offer this file for reference. The model cannot return edits to it. |
| `--focus Cart.total` | Restrict the edit to this function or method. Use `src/cart.py::Cart.total` to disambiguate. |
| `--context 12000` | Set the maximum number of characters for the two prompt strings combined. This excludes protocol framing. |

With `--mode auto`, a small file can be shown in full. In a larger Python file, PatchFinch ranks functions using the task, reported locations, names called from references and standard Python operations. Up to eight editable regions fit in one request. Reference files may be excerpted. If an important import or type declaration is missing, narrow the target or raise the budget.

* `--mode body` keeps the original signature and docstring when a separate executable body can be identified. One-line definitions can require the full definition.
* `--mode definition` allows a replacement starting at the Python definition line, including its signature. Decorators remain outside it.
* `--mode file` asks for the complete file. Omit `--focus` for whole-file mode. Use this for changes to imports, module-level values and new definitions.
* Non-Python files need enough context and output space for a complete file. A file that cannot fit is refused.

Preview the source selection with `inspect` and the same task, file and context arguments. This is a preview without live test output. A traceback can change the ranking during a repair. Inspect does not simulate later priorities, resumed changes, test logs or model replies.

## 2. Supply checks that discriminate

```sh
patchfinch fix "Correct Cart.total rounding and preserve refunds." \
  -C shop --edit src/cart.py --read tests/test_cart.py \
  --focus Cart.total --mode body \
  --check "python3 -m unittest discover -s tests -q" \
  --gate ./acceptance/shop_edges.py --json
```

Supply one `--check` per executable. Arguments use shell-style quoting for splitting. Pipes, redirects, shell substitutions and command chaining are unsupported. Each command sees a fresh copy, so one check cannot prepare a file for the next. A changed candidate must pass every command twice. Recognized unittest, Node and pytest summaries are checked for missing active tests. Skips can reduce that count. Use explicit checks for runners whose output the parser cannot recognize. A green baseline alone cannot complete a task. A green baseline is useful for extending behavior only if the checks cover the new requirement.

An optional `--gate` is a single external Python unittest module or a Node test file with extension `.js`, `.cjs` or `.mjs`. Place it outside the project and import the application as if the test were in the project root. See [the parcel suite](../examples/parcel_gate.py). The runner copies it into fresh directories under a reserved name only after public confirmation. It measures baseline test counts and requires two consecutive candidate passes. It records counts of failures and exit statuses without retaining assertions or feedback. A rejection ends the run. A gate is a separate acceptance test, not a security boundary against the program it imports.

## 3. Budget and search

| Limit | Default | Meaning |
|---|---:|---|
| `--steps` | 4 | Maximum proposal turns. A malformed or duplicate answer uses a turn. |
| `--max-tokens` | 2,048 | Requested maximum output tokens per call. Enforcement depends on the provider. |
| `--context` | 32,000 | Input characters per proposal, including system text and evidence. |
| `--probes` | 8 | Additional candidates to try locally across the run. Zero disables isolation and combination. |
| `--deadline` | 420 s | Overall repair deadline including snapshot time, requests, retries and verification. Local setup and cleanup can overrun it. |
| `--request-timeout` | 120 s | Per-request ceiling. A local wall-clock expiry ends the search unless model fallback is enabled. |
| `--timeout` | 30 s | Limit per check in each fresh workspace. |
| `--retries` | 3 | Additional attempts for retryable HTTP and connection failures. |

An upper bound on HTTP calls is `steps × (retries + 1)`. The host honors valid Retry-After responses and otherwise backs off. The default uses only the requested model.

For an unreliable service, add `--fallback-model SECONDARY --retries 1` to allow one alternate on the same API root. Repeat the option for additional approved labels and budget at least one retry per label. Retryable transport failures, local request timeouts and temporary HTTP errors can advance to the next label. The order wraps if retries remain. The last working label goes first on the next proposal. Authentication failures and malformed successful responses end the run. The receipt lists the requested label for each call.

Check the cost and data policies of every label before enabling fallback. The provider can continue processing a request after a timeout. A retry can incur another charge. For controlled comparisons, keep one label per run.

The model receives labeled code regions. It can return replacements for one or more of them. PatchFinch checks for repeated source states, syntax errors and malformed replies. It ranks partial repairs by new failing test identities first, then remaining failures. It prefers a changed candidate on a tie and uses edit size to break further ties. A failed attempt can still contribute disjoint line changes to a later candidate. Every combination must run through the checks. Different errors collapsed into a generic check ID can obscure progress.

With `--by-file`, only the next selected file is editable on each turn. Other selected files become references. Existing files rotate first, then new files, in argument order within each group. Allocate at least one turn per file. This option cannot be combined with `--focus`.

Use repeated `--part` options for ordered priorities. Include **all requirements** in the task itself. On each turn the host emphasizes the next priority. Extra turns address any remaining failure. The host stops as soon as a candidate passes. Each important requirement needs a check.

## 4. Review, resume and install

A normal run saves `candidate.patch` and `report.json` under `.patchfinch/run-*`. Inspect the diff before applying it. A failed run can have an empty patch or an incomplete best candidate. The report contains the provider label, check commands, snapshot and file hashes, durations, HTTP metadata and search events. It omits full prompts, replies and test output.

* Use `replay RUN` with the same project, authorized changed files, explicit checks and original gate to recheck a candidate offline. You may add a gate to an ungated result. Include `--apply` to install after successful verification.
* Use `fix "TASK" --resume RUN` with the usual project, files, references, provider and checks to continue a nonempty patch after `timeout`, `unavailable` or `exhausted`. Repeat the original gate if used. A new run resets the request and test budgets. It rechecks the saved patch against the fresh baseline before any provider call. A stronger current baseline can displace it.
* Use `fix --apply` only when immediate installation of a passing change is appropriate. The default leaves the source alone.
* Snapshot differences, including unrelated included files, stop replay and resume. A hash detects accidental changes. A receipt can be forged, so review the patch and commands independently.

### Exit codes

| Code | Meaning |
|---:|---|
| 0 | Command succeeded. For fix or replay the required checks passed twice. |
| 1 | Proposal budget exhausted or external acceptance failed. |
| 2 | Input, environment, replay or filesystem error. Diagnostics go to stderr. |
| 3 | Overall deadline, provider timeout or service failure. |
| 130 | Interrupted by the user. |

`fix --json` writes a single summary object on normal completion, including status, run path and whether a patch was applied. Use the exit code as well. Early setup failures can occur before a report exists.
