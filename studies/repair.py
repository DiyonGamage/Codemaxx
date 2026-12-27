"""End-to-end repair of a large module, without telling the harness where to edit."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from iterators import FIXES, TARGET, check, prepare, read_source

CASES = {
    "seek": """s=mi.seekable([1,2,3])
s.seek(7)
s.relative_seek(-1)
self.assertEqual(list(s),[])""",
    "range": """a=mi.numeric_range(10**30)
b=mi.numeric_range(0,10**30,1)
self.assertEqual(a,b)
self.assertEqual(hash(a),hash(b))""",
    "chunk": """s=iter([1,2])
self.assertEqual(list(mi.chunked_even(s,0)),[])
self.assertEqual(next(s),1)
with self.assertRaises(ValueError):
    list(mi.chunked_even([], -1))""",
    "slice": """seen=[]
def read():
    for n in range(12):
        seen.append(n)
        yield n
s=mi.peekable(read())
self.assertEqual(s[3::-2],[3,1])
self.assertEqual(seen,[0,1,2,3])""",
    "bucket": """class Reject:
    def __bool__(self): return False
    def __call__(self, item): return False
b=mi.bucket([1,2], key=lambda x:x, validator=Reject())
self.assertEqual(list(b[1]),[])""",
    "exception": """class Quiet(Exception):
    def __bool__(self): return False
with self.assertRaises(Quiet):
    mi.one([],too_short=Quiet())
with self.assertRaises(Quiet):
    mi.only([1,2],too_long=Quiet())""",
    "count": """with self.assertRaises(ValueError):
    list(mi.constrained_batches([b'x'], 10, max_count=0))""",
}


def public(names):
    import textwrap

    return (
        "import unittest\nimport more_itertools as mi\n\nclass TestIssue(unittest.TestCase):\n"
        + "".join(
            f"    def test_{n}(self):\n" + textwrap.indent(CASES[n], "        ") + "\n\n"
            for n in names
        )
    )


def run(
    repo,
    files,
    diffs,
    names,
    model,
    preflight,
    probes,
    context,
    tokens,
    steps,
    *,
    prioritized=False,
):
    from patchfinch.checks import Verifier
    from patchfinch.context import prompt
    from patchfinch.workspace import Project, digest

    issue = "Repair more_itertools/more.py. Use existing imports and preserve the API. " + " ".join(
        FIXES[n][2] for n in names
    )
    test = public(names)
    command = "python3 -m unittest -q test_public"
    visible = {n: b for n, b in files.items() if not n.startswith("tests/")}
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "visible"
        prepare(root, visible, diffs, names)
        (root / "test_public.py").write_text(test)
        starter = (root / TARGET).read_bytes()
        if preflight:
            p = Project(root, Path(td), [TARGET], ["test_public.py"])
            verify = Verifier(p, [command])
            result = verify(p.original)
            assert not result.passed and len(result.failed) == len(names), result
            assert verify({TARGET: files[TARGET].decode()}).passed
            slots, _ = prompt(p.original, p.refs, issue, result.feedback, context=context)
            print(names, [s.name for s in slots.values()], flush=True)
            return
        start = time.monotonic()
        args = [
            sys.executable,
            "-m",
            "patchfinch",
            "fix",
            issue,
            "-C",
            str(root),
            "--model",
            model,
            "--edit",
            TARGET,
            "--read",
            "test_public.py",
            "--check",
            command,
            "--apply",
            "--json",
            "--deadline",
            "420",
            "--steps",
            str(steps),
            "--probes",
            str(probes),
            "--context",
            str(context),
            "--max-tokens",
            str(tokens),
        ]
        if prioritized:
            for n in names:
                args += ["--part", FIXES[n][2]]
        try:
            r = subprocess.run(args, timeout=420, capture_output=True, text=True)
            if r.returncode not in (0, 1, 3):
                raise RuntimeError(r.stderr[-400:])
            header = json.loads(r.stdout)
            report = json.loads((Path(header["run"]) / "report.json").read_text())
            info = {
                k: report[k]
                for k in (
                    "status",
                    "requests",
                    "attempts",
                    "verifications",
                    "probes",
                    "source",
                    "events",
                )
            }
        except subprocess.TimeoutExpired:
            info = {"status": "timeout"}
        spent = round(time.monotonic() - start, 2)
        final = (root / TARGET).read_bytes()
        holdout = Path(td) / "grader"
        prepare(holdout, files, diffs, [])
        (holdout / TARGET).write_bytes(final)
        try:
            issues = check(holdout)
            full = not issues
        except (RuntimeError, subprocess.TimeoutExpired):
            full = False
        row = dict(
            task="+".join(names),
            model=model,
            steps=steps,
            probe_budget=probes,
            context=context,
            tokens=tokens,
            seconds=spent,
            changed=final != starter,
            full=full,
            sha256=digest(final),
            **info,
        )
        return row


def main():
    p = argparse.ArgumentParser()
    p.add_argument("repo", type=Path)
    p.add_argument("--output", type=Path)
    p.add_argument("--model")
    p.add_argument("--preflight", action="store_true")
    p.add_argument("--tokens", type=int, default=900)
    p.add_argument("--context", type=int, default=12000)
    p.add_argument("--steps", type=int, default=3)
    p.add_argument("--probes", type=int, default=6)
    p.add_argument("--group", action="append", help="e.g. seek+range")
    a = p.parse_args()
    files, diffs = read_source(a.repo)
    if not a.preflight:
        if not a.model or not a.output:
            p.error("Use --preflight or set both --model and --output")
        a.output.mkdir(parents=True, exist_ok=True)
    for key in a.group or list(CASES):
        names = key.split("+")
        if not all(n in CASES for n in names):
            p.error("Unknown case")
        if not a.preflight and (a.output / (key + ".json")).exists():
            continue
        row = run(
            a.repo,
            files,
            diffs,
            names,
            a.model,
            a.preflight,
            a.probes,
            a.context,
            a.tokens,
            a.steps,
        )
        if row is not None:
            (a.output / (key + ".json")).write_text(json.dumps(row, indent=2) + "\n")
            print(key, row["status"], row["full"], row["seconds"], flush=True)
            time.sleep(7)


if __name__ == "__main__":
    main()
