"""Compare joint edits and file-scoped turns at equal requested output budget."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
import time
from pathlib import Path

from pipelines import TASKS

from patchfinch.checks import Gate, Verifier, identity
from patchfinch.client import Client
from patchfinch.engine import Options, Search
from patchfinch.workspace import Project

CHECK = "node --test --test-reporter=tap public.cjs"
TARGETS = ["a.cjs", "b.cjs"]


def suite(tests):
    pre = """const {deepStrictEqual:eq, throws} = require('node:assert');
const test = require('node:test');
const A = require('./a.cjs'), B = require('./b.cjs');
"""
    return pre + "".join(f"test('case {i + 1}',()=>{{{test}}});\n" for i, test in enumerate(tests))


def module(body):
    return f"module.exports = {body};\n"


def preflight(project, case, verifier, gate):
    reference = dict(zip(TARGETS, map(module, [case.left, case.right]), strict=True))
    for state in [
        project.original,
        *({**project.original, name: code} for name, code in reference.items()),
    ]:
        result = verifier(state)
        assert not result.passed, (case.name, result)
    assert not gate(project.original).passed
    for check in (verifier, gate):
        verdict = check(reference)
        assert verdict.passed, (case.name, verdict)


def run(case, turns, model):
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        root = work / "project"
        root.mkdir()
        for name, fn in zip(TARGETS, ["A", "B"], strict=True):
            (root / name).write_text(module(f"function {fn}() {{ throw new Error('TODO'); }}"))
        (root / "public.cjs").write_text(suite(case.visible), encoding="utf8")
        external = work / "independent.cjs"
        external.write_text(suite(case.withheld), encoding="utf8")
        project = Project(root, work, TARGETS, ["public.cjs"])
        deadline = time.monotonic() + 300
        verify = Verifier(project, [CHECK], deadline=deadline)
        gate = Gate(project, external, deadline=deadline)
        if not turns:
            return preflight(project, case, verify, gate)
        cap = 640 // turns
        client = Client(os.environ["OPENAI_BASE_URL"], model, cap)
        task = (
            "Implement A in a.cjs and B in b.cjs for Node.js. Each CommonJS file must "
            "export one function via module.exports. No dependencies. " + case.description
        )
        options = Options(steps=turns, probes=4, context=12000, by_file=turns == 2)
        result = Search(
            project.original, project.refs, task, client, verify, options=options, deadline=deadline
        ).run(gate)
        public = any(e.get("kind") == "confirm" and e["passed"] for e in result.events)
        return dict(
            task=case.name,
            model=model,
            turns=turns,
            cap=cap,
            status=result.status,
            public=public,
            full=result.passed,
            seconds=result.seconds,
            attempts=result.attempts,
            source=result.source,
            state=identity(result.state),
            requests=client.requests,
            events=result.events,
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    parser.add_argument("--model")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if not args.preflight:
        if not args.output or not args.model:
            parser.error("Specify --preflight or --model and --output")
        args.output.mkdir(parents=True, exist_ok=True)
    for i, case in enumerate(TASKS):
        if args.preflight:
            run(case, 0, "")
            print(case.name, "preflight OK", flush=True)
            continue
        for turns in [1, 2] if i % 2 == 0 else [2, 1]:
            path = args.output / f"{i}-{turns}.json"
            if path.exists():
                continue
            print("start", case.name, turns, flush=True)
            row = run(case, turns, args.model)
            path.write_text(json.dumps(row, indent=2) + "\n")
            print(case.name, turns, row["status"], row["seconds"], flush=True)
            time.sleep(8)


if __name__ == "__main__":
    main()
