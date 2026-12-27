# What happened in the Claude Code comparison?

PatchFinch solved **6 of 7** Python exercises and Claude Code solved **5 of 7** in the primary run. Both clients passed five of the same tasks. A single extra pass on SGF parsing accounts for the difference. Neither solved POV. This is weak evidence about relative accuracy, particularly because the provider was overloaded.

Both clients used the hosted label `claude-fable-5.2`. The third-party gateway did not establish which model actually ran. This is a comparison of specific client configurations on that service. It cannot tell us how Claude Code performs on Anthropic’s own service.

## Primary results

| Exercise | All tests | Withheld | PatchFinch | Claude Code |
|---|---:|---:|---:|---:|
| Dominoes | 13 | 4 | Pass · 50 s | Pass · 292 s |
| Satellite | 9 | 3 | Pass · 35 s | Pass · 121 s |
| Book store | 20 | 6 | Pass · 17 s | Pass · 195 s |
| SGF parsing | 23 | 7 | Pass · 105 s | Timeout · 420 s |
| PaaS I/O | 25 | 8 | Pass · 223 s | Pass · 283 s |
| REST API | 9 | 3 | Pass · 28 s | Pass · 125 s |
| POV | 15 | 5 | Failed withheld tests · 239 s | Timeout · 420 s |
| **Median wall time** | | | **50.18 s** | **282.65 s** |

The times include provider waits and exclude external grading. Timeout cleanup can add a fraction of a second. PatchFinch used 11 successful API responses and encountered seven HTTP 503s. Claude Code used 46 successful responses, encountered 39 HTTP 503s and had one request still in flight at the deadline. That difference affects elapsed time. With the two timed-out pairs removed, both clients solved **5/5**. Every PatchFinch task produced a patch that passed the public tests. The POV failure illustrates why a verified patch still needs review.

## What the clients saw

* The [predeclared selection](../studies/plan.md) used every difficulty 7–9 exercise at [one pinned Exercism revision](https://github.com/exercism/python/tree/21db81a6072fafbf9986f10a8abd6c64613cbff8). This makes an accessible, reproducible coding test. Public exercises may have appeared in training data.
* Each client got a fresh copy of the starter and the same instructions. Every third test method was kept outside the workspace, giving 78 public and 36 withheld checks. The reference solutions passed and all starters failed. Only the answer file was copied into a fresh grader containing the original, complete suite.
* [PatchFinch at 24a8f92](../studies/exercises.py) received the target file and public tests in its prompt. It could request up to four model replies. It used Chat Completions, a 32,000-character input limit and a requested 4,096-token output limit.
* The official Claude Code 2.1.358 Linux executable ran in print mode with `--bare`, an empty home, a file-tool allowlist and the specified test command. It used its native Messages API through a credential-isolating relay. Its workspace had no other network access. A 24-request ceiling was never reached. It had to read files with its tools. The CLI recorded seven permission denials across completed tasks. The timeouts have no final permissions report.
* Each task had the same 420-second wall-clock allowance. The primary runs were sequential by client, first Claude Code, then PatchFinch. The two clients did not receive the same number of tokens or API calls. This study isolates neither the protocol nor time-of-day effects.

[Primary PatchFinch records](../results/finch.json) · [Primary Claude Code records](../results/claude.json) · [Reproduction](../studies/README.md)

## Broader shell permissions

I repeated all seven Claude Code tasks in reverse order with general Bash access inside the isolated workspace. This second run solved SGF parsing only. Five files were unchanged despite successful CLI exits. There were no recorded tool denials and 13 HTTP 503 responses.

A separate one-function diagnostic with the same setting returned a Bash tool invocation as plain text. The client exited successfully and never changed the file. This demonstrates a gateway or tool-protocol compatibility problem. The evidence does not establish the cause of each individual missed edit. I would not use this **1/7** sensitivity result to rank the clients.

[Secondary records](../results/claude-shell.json) · [Relay and CLI invocation](../studies/claude_client.py)

## Second suite with alternating client order

For a second test I used [seven new exercises](../studies/crossover.py), alternating which client ran first. Both used the same Messages endpoint, model label and 420-second allowance. There were 103 tests, of which 31 were withheld. The PatchFinch client at `de76cf9` requested text. Claude Code used streaming and tool calls. The same endpoint still leaves major differences in the work the gateway must perform.

| Exercise | PatchFinch | Claude Code |
|---|---|---|
| Prism | HTTP 503, no patch | File unchanged |
| Word search | Pass | File unchanged |
| Alphametics | Pass | File unchanged |
| Bank account | Pass | Pass |
| React | Pass | Time limit exceeded, final file passes |
| Zipper | Pass | File unchanged |
| Two bucket | Pass | File unchanged |
| **Passed within deadline** | **6/7** | **1/7** |

Claude Code’s React file passed all tests after the process timed out. Counting that file alone would raise its total to **2/7**. Excluding both the Prism and React pairs leaves five pairs with completed requests, scoring 5/5 for PatchFinch and 1/5 for Claude Code. The five unchanged files coincided with nominally successful CLI exits. That makes this a useful observation about this gateway’s compatibility and a poor estimate of general client quality.

PatchFinch received six HTTP 200 and twelve HTTP 503 responses. Claude Code received twenty-five HTTP 200 and twenty HTTP 503 responses. Median elapsed times were 77.43 and 69.17 seconds respectively, including jobs that returned without edits. There is no evidence here for a general latency advantage. Do not pool these tasks with the primary seven.

[All fourteen records](../results/crossover.json) · [Registered procedure](../studies/plan.md#alternating-second-suite)

## Did the final replay check catch the false positives?

After implementing separate gate suites, I [reconstructed](../studies/gate_replay.py) the 14 original answer files by their recorded SHA-256 hashes. I ran each through the new offline replay command's verification and installation path in disposable projects. The first run used only the public checks. The second added the withheld methods as an external gate. This is a retrospective test of the verifier. The original client scores stay fixed.

| Stored answers | Public checks would install | With external gate |
|---|---:|---:|
| PatchFinch | 7/7 | 6/7 |
| Claude Code | 6/7 | 5/7 |

Both POV files passed the public checks but failed the gate. Claude Code’s POV process had already timed out in the primary run. Its SGF file failed the public checks. All eleven fully correct files installed byte for byte. Both rejected POV files left their working trees unchanged. These outcomes show that the gate enforced this particular split correctly. It cannot identify behavior absent from the tests.

[Replay records and original answer hashes](../results/gate-replay.json)
