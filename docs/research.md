# Which GitHub workflows informed PatchFinch?

I sampled GitHub Trending and the GitHub repository API on 27 December 2026 UTC. The two measurements answer different questions. Trending reports stars gained over a window. The repository API reports the accumulated total at collection. Neither tells us whether a tool produces correct code.

## Discovery

The [daily](https://github.com/trending?since=daily), [weekly](https://github.com/trending?since=weekly) and [monthly](https://github.com/trending?since=monthly) pages rotate. These are the relevant entries I recorded.

| Project | Window | Stars added |
|---|---|---:|
| [anthropics/claude-code-action](https://github.com/anthropics/claude-code-action) | daily | 253 |
| [alibaba/open-code-review](https://github.com/alibaba/open-code-review) | daily | 433 |
| [shanraisshan/claude-code-best-practice](https://github.com/shanraisshan/claude-code-best-practice) | weekly | 2,180 |
| [mksglu/context-mode](https://github.com/mksglu/context-mode) | monthly | 10,371 |
| [ccch1mneyyy/dsh-Go](https://github.com/ccch1mneyyy/dsh-Go) | monthly | 48,794 |
| [shanraisshan/claude-code-best-practice](https://github.com/shanraisshan/claude-code-best-practice) | monthly | 6,823 |

I also searched for projects created since 27 November with at least 100 stars, excluding archived repositories and sorting by stars. The queries [“agent harness”](https://github.com/search?q=%22agent+harness%22+created%3A%3E%3D2026-11-27+stars%3A%3E99+archived%3Afalse&type=repositories&s=stars) and [“coding agent”](https://github.com/search?q=%22coding+agent%22+created%3A%3E%3D2026-11-27+stars%3A%3E99+archived%3Afalse&type=repositories&s=stars) returned 13 and 70 matches, respectively. I selected projects with source or documentation relevant to organizing a code repair. I added established editing tools and small-model projects for comparison.

## What to test

Each link points to the source revision sampled. The last column describes a possible adaptation. Some alternatives compete with each other. These are design notes, not replications of the authors’ performance claims.

| Source | Total stars | Idea to investigate |
|---|---:|---|
| [chen9965/shift](https://github.com/chen9965/shift/blob/db124f64ac8c1887552cfb1bb7a1bdc4dc6c41eb/src/server/team-plan.ts) | 1,422 | Fast Arena separates competing fixes from test design. Keep evaluation independent of patch selection. |
| [itsthecsguy/ratchet](https://github.com/itsthecsguy/ratchet/blob/c42776be0a777aec649b7290e064c5707145d4e1/crates/ratchet-core/src/freshness.rs) | 617 | A recorded pass can go stale. Recheck the exact candidate after its last change. |
| [XHToken/spark-ace-harness](https://github.com/XHToken/spark-ace-harness/blob/241b2d51e9c5c8c6a12287e90ab6e1eddf0f18a6/packages/core/src/policy/error-loop.js) | 198 | Group recurring errors by signature. Do not spend the whole budget repeating the same edit. |
| [ftooling/fcode](https://github.com/ftooling/fcode/blob/bd15255e68f1c5839f7309df913b5365a5102840/crates/fcode-tools/src/hash_edit.rs) | 357 | Anchors detect stale reads. Bind each proposal to a particular input snapshot. |
| [cloudspannerecosystem/spannercg](https://github.com/cloudspannerecosystem/spannercg/blob/74ada9f2c3754b084ad21ba70c4278d1cb7e2ecc/README.md) | 3,881 | Call relationships add context beyond similarity. Test whether a small local symbol index suffices. |
| [githubnext/pdd-kit](https://github.com/githubnext/pdd-kit/blob/74543c6415e80b6c2c367ef8100eaeee650cc80d/README.md) | 1,137 | A specification can miss behavior. State the limits of any executable check. |
| [mksglu/context-mode](https://github.com/mksglu/context-mode/blob/843e6c26a0383e6ab9fb9db814d429a20128c60b/src/core/index/select.ts) | 44,719 | Rank whole blocks against an intent and a byte budget. Show selected source and useful failure lines. |
| [alibaba/open-code-review](https://github.com/alibaba/open-code-review/blob/6678704e617c22fdfd339dddf45b8a8d2fe8e99e/internal/behaviortask/context.go) | 61,987 | Page through previously captured observations. Avoid unlimited output in the next prompt. |
| [anthropics/claude-code-action](https://github.com/anthropics/claude-code-action/blob/a1c1ca95b1c7d4bc259239f197fef687e3c00ebf/.github/workflows/claude-review.yml) | 11,076 | Keep action permissions explicit. Separate secret-free CI from networked experiments. |
| [shanraisshan/claude-code-best-practice](https://github.com/shanraisshan/claude-code-best-practice/blob/a7fc0981746086e601b153505c43c82d7035d939/orchestration-workflow/orchestration-workflow.md) | 76,217 | Make the responsibilities of each step explicit. Put mechanical decisions in code. |
| [Aider-AI/aider](https://github.com/Aider-AI/aider/blob/5dc9490bb35f9729ef2c95d00a19ccd30c26339c/aider/coders/editblock_coder.py) | 50,615 | Compare an exact search block with returning the whole file or the target definition. |
| [earendil-works/pi](https://github.com/earendil-works/pi/blob/295ba95efc37a1096fe9aea1f6ee518447968008/packages/coding-agent/src/core/tools/edit.ts) | 129,866 | Normalize line endings for matching and preserve the original file convention on write. |
| [openai/codex](https://github.com/openai/codex/blob/2a755237a77d340c532f0c107531beb5405f61b5/codex-rs/apply-patch/src/seek_sequence.rs) | 140,177 | Whitespace tolerance makes more patches apply. Avoid ambiguous matches by assigning regions on the host. |
| [SWE-agent/mini-swe-agent](https://github.com/SWE-agent/mini-swe-agent/blob/eea7bc9f9c5eed05a176203c4eb8734c95d26e1e/src/minisweagent/agents/default.py) | 10,931 | An inspectable step loop makes budgets and failure paths easier to audit. |
| [obra/superpowers](https://github.com/obra/superpowers/blob/522986dabe61efd8bee711a6ffe30df679cf6195/skills/verification-before-completion/SKILL.md) | 344,205 | Check the command result before claiming success. |
| [gsd-build/get-shit-done](https://github.com/gsd-build/get-shit-done/blob/bdcaab2c752d9a33a1a1ca9acf3a3c81fb991815/get-shit-done/workflows/verify-work.md) | 63,997 | Preserve the distinction between executing a check and meeting a user requirement. |
| [langchain-ai/deepagents](https://github.com/langchain-ai/deepagents/blob/a800d23796dcb5978b01f884c5023342679e419e/libs/deepagents/deepagents/middleware/summarization.py) | 32,264 | Bound accumulated context. Compare a fresh prompt with a growing transcript. |
| [1jehuang/jcode](https://github.com/1jehuang/jcode/blob/f1258d1c34bb6740d8737b21257800d4416840b4/crates/jcode-app-core/src/agent/turn_loop_policy.rs) | 24,154 | Set limits for retries and incomplete turns. Separate infrastructure failures from bad patches. |
| [qybaihe/mu](https://github.com/qybaihe/mu/blob/d5e3ea41706b62113ebd8ad0180570d0d9df99f4/docs/reference/decision-points.md) | 635 | Small decisions are distinct from code generation. Test taking routine choices out of the model call. |
| [sergezuber/FABULA-LLM-5](https://github.com/sergezuber/FABULA-LLM-5/blob/44e8a5481bf7d7c30945f58c9c96908ba1d2ad2c/README.md) | 83 | A reviewable record should identify the command and result behind a claimed fix. |
| [affaan-m/ECC](https://github.com/affaan-m/ECC/blob/88e768f5966094ce7ee163d205ce61c0a566ae31/.agents/skills/verification-loop/SKILL.md) | 329,877 | Make verification repeatable and include scope in the final review. |

## Questions for the experiments

1. Can a model return only the function it needs to change? Compare the number of output characters, parse failures, unrelated edits and unit test results with two other edit formats.
2. Can the verifier recover useful parts of a patch even when the whole proposal fails? Measure additional executions and the risk of selecting a patch that overfits visible tests.
3. How much does a green check tell us? Reserve tests outside the working directory and report results on the full suite separately.
4. How well does a coding client work when the provider is overloaded? Report API failures, wall time and completed comparisons separately. A queue rejection says nothing about reasoning ability.

The project uses independent implementations of the ideas above. Third-party benchmarks are fetched separately at pinned revisions. Their own licenses apply.

## What the CI files actually did

I took the first workflow named `ci`, `test`, `tests`, `checks`, `ci-all`, `ci-pr`, `continuous-integration` or `test-and-build` from each sampled repository that had one. The [20 matching files](../results/workflows.jsonl) include the path and Git revision for replication. After dropping full-line comments I searched the YAML text for the following markers.

| Marker | Files out of 20 |
|---|---:|
| `matrix:` | 16 |
| `permissions:` | 15 |
| `timeout-minutes:` | 15 |
| `workflow_dispatch` | 9 |
| `actions/upload-artifact@` | 9 |

Of 258 external `uses:` references matched by a text scan, 182 had full 40-character hexadecimal pins. References can repeat. The scan cannot tell whether a job ran or how well the CI detected failures. PatchFinch can use a read-only test matrix with bounded runtime and no model key on pull requests.

## Which decisions should the model make?

The [FreeHand results](https://github.com/microsoft/FreeHand/blob/6812004f612c3814039ad331217360b39c3680c0/README.md#results) report an important reversal. On Terminal-Bench 4, its authors found that delegating more decisions to the model worked well for their strongest models. For DeepSeek V4.1 Flash they report 23.8% with FreeHand and 28.9% with DeepSeek Harness. I have not reproduced those numbers. This motivates testing a narrower interface for models that have trouble managing their own tools.

[Agentic Harness Engineering](https://github.com/china-qijizhifeng/agentic-harness-engineering/tree/182ea06e578df7b1d503eca537503c1e4c5a8a58) separates model quality from orchestration by keeping the model fixed and studying per-task traces. That suggests recording failure types and checking which steps actually changed the outcome. The [readmap](https://github.com/coctostan/pi-hashline-readmap/tree/ee3686433ec1434a1ae07baa9fc879b844c58114) and [hashline edit](https://github.com/RimuruW/pi-hashline-edit/tree/850b17fcc825450a1664d4bb6f6a73c2ea455c86) extensions show two approaches to edits anchored in prior reads. For a single-user repair loop we can issue short labels and have the host check freshness before applying a patch.

### Selection limits

These repositories are a purposive sample. A high star count, a README benchmark, or a popular workflow is a lead for investigation. Independent experiments here use different tasks. The endpoint does not substantiate the sizes, pricing or underlying identities associated with its model labels. Constraining the output length tests one resource limitation and cannot simulate a smaller model's reasoning.
