"""Compare whole proposals and checked recombinations of the exact same hosted answers."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

from iterators import FIXES, TARGET, check, prepare, read_source
from repair import public

from patchfinch.checks import Verifier, identity
from patchfinch.client import Client
from patchfinch.context import SYSTEM, BadReply, decode, materialize, prompt
from patchfinch.engine import Options, Search
from patchfinch.workspace import FinchError, Project, digest

ORDER = ["seek", "chunk", "range", "bucket", "slice", "exception", "count"]
TRIPLES = [(ORDER * 2)[i : i + 3] for i in range(7)]
MODELS = ["gemini-4-neon", "glm-5.4"]
CAP = 640


def request(model, body, cap):
    client = Client(os.environ["OPENAI_BASE_URL"], model, tokens=cap, retries=3)
    start = time.monotonic()
    try:
        answer = client(SYSTEM, body, start + 300)
    except FinchError:
        answer = None
    return answer, dict(
        model=model,
        cap=cap,
        seconds=round(time.monotonic() - start, 2),
        requests=client.requests,
        received=bool(answer),
    )


def evaluation(project, verify, entries, budget):
    search = Search(
        project.original, project.refs, "", None, verify, options=Options(probes=budget)
    )
    search.attempt(project.original, "baseline")
    for index, edits in entries:
        candidate = search.attempt(materialize(project.original, edits), f"donor-{index}")
        if search.confirmed:
            break
        if budget:
            for state, kind in search.alternatives(project.original, edits, candidate):
                if search.extra >= budget:
                    break
                search.attempt(state, kind, extra=True)
                if search.confirmed:
                    break
        if search.confirmed:
            break
    return search


def trial(files, deltas, names, i, preflight, cap):
    with tempfile.TemporaryDirectory() as td:
        visible = Path(td) / "visible"
        prepare(
            visible, {k: v for k, v in files.items() if not k.startswith("tests/")}, deltas, names
        )
        (visible / "test_public.py").write_text(public(names))
        project = Project(visible, Path(td), [TARGET], ["test_public.py"])
        verify = Verifier(project, ["python3 -m unittest -q test_public"], timeout=12)
        base = verify(project.original)
        if len(base.failed) != len(names):
            raise ValueError("unexpected fixture result")
        items = []
        proposals = []
        for index in range(2):
            order = names if not index else names[::-1]
            task = (
                "Fix all three independent bugs. Preserve existing imports and interfaces. "
                "Keep the changes concise.\n" + "\n".join(FIXES[key][2] for key in order)
            )
            slots, body = prompt(project.original, project.refs, task, base.feedback, context=18000)
            model = MODELS[(index + i) % 2]
            if preflight:
                print(names, index, len(body), [s.name for s in slots.values()], flush=True)
                continue
            answer, info = request(model, body, cap)
            info.update(
                regions=[s.name for s in slots.values()], prompt_sha256=digest(body.encode())
            )
            if answer:
                try:
                    edits = decode(answer, slots, project.original)
                    info["patch_state"] = identity(materialize(project.original, edits))
                    proposals.append((index, edits))
                except BadReply:
                    info["unparsed"] = True
            items.append(info)
            print("  ", model, info["received"], len(proposals), flush=True)
            time.sleep(7)
        if preflight:
            return
        row = {"task": names, "inputs": items, "arms": {}}
        for label, budget in [("whole", 0), ("search", 10)]:
            run = evaluation(project, verify, proposals, budget)
            winner = run.confirmed or run.best()
            with tempfile.TemporaryDirectory() as fresh:
                folder = Path(fresh)
                prepare(folder, files, deltas, [])
                (folder / TARGET).write_text(winner.state[TARGET])
                try:
                    failures = check(folder)
                    full = not failures
                    methods = sorted({m for _, m in failures})
                except (RuntimeError, subprocess.TimeoutExpired):
                    full = False
                    methods = ["incomplete"]
            row["arms"][label] = dict(
                verified=bool(run.confirmed),
                source=winner.source,
                upstream=full,
                success=bool(run.confirmed) and full,
                failed=methods,
                probes=run.extra,
                checks=run.checks,
                state=identity(winner.state),
                events=run.events,
            )
        return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("repo", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--tokens", type=int, default=CAP)
    args = parser.parse_args()
    files, deltas = read_source(args.repo)
    args.out.mkdir(parents=True, exist_ok=True)
    for i, names in enumerate(TRIPLES):
        output = args.out / ("+".join(names) + ".json")
        if output.exists():
            continue
        print("Testing", names, flush=True)
        row = trial(files, deltas, names, i, args.preflight, args.tokens)
        if row:
            output.write_text(json.dumps(row, indent=2) + "\n")
            print([r["success"] for r in row["arms"].values()], flush=True)


if __name__ == "__main__":
    main()
