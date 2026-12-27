# Data flow and execution limits

PatchFinch executes tests on generated code. Use a disposable worker with no sensitive files or privileged credentials for unfamiliar projects. Review the diff even after a successful run.

## What leaves the machine

Only `fix` uses an inference service. It sends a task, selected source regions, read-only excerpts, recent failure evidence and any priorities to the HTTPS API root you configure. After a syntax error the next prompt can contain a short excerpt of the rejected line. A fallback model can receive that feedback. Resuming a run can send the restored patch as part of the source. The default Chat Completions route appends `/chat/completions`. The Messages route appends `/messages`. Both use a bearer credential from `OPENAI_API_KEY` and reject HTTP redirects. Verify the host and its policies before sharing code.

An omitted file may still influence or appear in failure output. For example, a test can print a configuration file. The harness removes recognizable credentials from diagnostics and rejects some sensitive text and paths. These are heuristics. They cannot identify every secret. Remove sensitive data from the entire test project, avoid secrets in commands and use a dedicated limited key. Never commit a key or paste one into a command argument. Rotate a key after accidental disclosure.

`locate`, `inspect`, `replay` and `demo` do not call a model. Local output from inspect contains source code. A report records file paths, region names, hashes, provider metadata and the user-specified commands. A diff contains source. Keep the run directory private. PatchFinch creates a local ignore file in that directory. Check your own version control rules before committing.

## What runs

The host invokes the specified verifier without adding a shell. Model replies are parsed as replacements for labeled source regions. Code can still execute arbitrary behavior when imported or run by a check. The model must never be given permission to edit its own acceptance tests. A passing result means that the selected commands returned success under the observed conditions. A program can fake test output or stop a test runner. Repeated success, recognized test-count checks and external suites reduce some mistakes. Independent review is still needed.

On Linux the default runner uses bubblewrap with separate namespaces, a read-only project copy, read-only system binaries and libraries, isolated temporary storage, a clean environment and `prlimit` resource limits. The host checks wall time and caps captured logs. The runner expects `/usr/bin/prlimit`. For Python, dependencies must already be available to the interpreter inside this environment. For Node, the host can expose the selected Node executable separately. A virtual environment in the checkout and `node_modules` are excluded.

If namespaces or required binaries are unavailable, the command fails. `--trust-check` explicitly turns off isolation. That mode still stages a temporary copy and passes a reduced environment. The process can use the network, read host files and write outside the copy. Use this option only on a disposable machine configured for that risk. On Windows, timed-out child processes may outlive their parent in trusted mode.

The external gate suite is supplied separately and appears only in post-search workspaces. Its output is never used for another model request within the run. The generated program can inspect the gate while it runs. Keep secrets out of the gate and use independent grading infrastructure for adversarial tasks.

## What changes on disk

A project snapshot includes regular files under the chosen root, including untracked files. It excludes links, hard-linked files, common secret filenames, VCS state, several caches, virtual environments and dependency trees. See [the exact filters](../patchfinch/workspace.py). Empty directories are omitted except for the parents of authorized new files. The maximum snapshot is 128 MiB or 12,000 files. Editable and reference files must be UTF-8 text of at most 2,000,000 bytes with consistent LF or CRLF endings. BOMs, newline style and executable permissions are preserved on existing files.

By default the source tree gains only local run artifacts. Before installation PatchFinch rechecks the included tree fingerprint and the bytes of the edited files. It uses per-file replacement, refuses to overwrite an unexpected new path and attempts to roll back earlier files on failure. Multi-file installation is not a transaction. Concurrent writes and process termination can leave partial changes. Avoid concurrent writers, keep source under version control and review the working tree after interruption.

Git is used for replay in a fresh directory. The caller must reauthorize changed paths and supply check commands. Replay compares regenerated patch bytes with the saved patch and verifies the original snapshot. A receipt is unsigned. Treat records from others as untrusted code.
