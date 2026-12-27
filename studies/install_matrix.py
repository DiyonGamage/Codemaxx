"""Exercise replay --apply on every nonempty subset of seven historical fixes."""

from __future__ import annotations

import argparse
import json
import tempfile
from collections import Counter
from pathlib import Path

from combine import fixtures
from iterators import CLASSES, FIXES, TARGET, prepare
from repair import public

from patchfinch.engine import Result
from patchfinch.receipt import replay, save
from patchfinch.workspace import FinchError, Project, digest

CHECK = "python3 -m unittest -q test_public"


def gate_module(source):
    # unittest lets a module supply its own suite. Restrict the original suite
    # to the same eight upstream classes used in the composition study.
    names = ", ".join(CLASSES)
    return (
        source
        + f"""

def load_tests(loader, tests, pattern):
    import unittest
    return unittest.TestSuite(loader.loadTestsFromTestCase(cls) for cls in ({names},))
"""
    )


def check(files, diffs, candidate):
    with tempfile.TemporaryDirectory() as td:
        cache = Path(td)
        work = cache / "project"
        visible = {n: data for n, data in files.items() if not n.startswith("tests/")}
        prepare(work, visible, diffs, FIXES)
        (work / "test_public.py").write_text(public(["seek"]))
        external = cache / "gate.py"
        external.write_text(gate_module(files["tests/test_more.py"].decode()))
        before = (work / TARGET).read_bytes()
        project = Project(work, cache, [TARGET])
        state = {TARGET: candidate}
        result = Result("exhausted", state, [], "fixture", 0, 0, 0, 0, "controlled")
        folder = save(project, result, [CHECK], model="controlled", requests=[])
        try:
            replay(
                work,
                folder,
                cache / "replay",
                [TARGET],
                [],
                [CHECK],
                gate_path=external,
                apply=True,
            )
        except FinchError as exc:
            if (work / TARGET).read_bytes() != before:
                raise RuntimeError("Rejected fixture was installed") from exc
            if "failed the separate gate" in str(exc):
                return "gate rejected"
            if "did not pass twice" in str(exc):
                return "public rejected"
            raise
        if (work / TARGET).read_bytes() != candidate.encode():
            raise RuntimeError("Wrong file installed")
        return "installed"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", type=Path)
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    files, diffs, variants = fixtures(args.repo)
    counts = Counter()
    with args.output.open("x") as stream:
        for bugs, candidate in variants.items():
            if len(bugs) == len(FIXES):
                continue
            expected = (
                "installed"
                if not bugs
                else ("public rejected" if "seek" in bugs else "gate rejected")
            )
            outcome = check(files, diffs, candidate)
            if expected != outcome:
                raise RuntimeError((expected, outcome, bugs))
            counts[outcome] += 1
            row = dict(sha256=digest(candidate.encode()), remaining=sorted(bugs), outcome=outcome)
            print(json.dumps(row), file=stream, flush=True)
            if sum(counts.values()) % 16 == 0:
                print(sum(counts.values()), counts, flush=True)
    print(counts, flush=True)


if __name__ == "__main__":
    main()
