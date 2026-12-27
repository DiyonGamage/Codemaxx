"""Seeded property checks of line editing and Git patch reconstruction. No model calls."""

from __future__ import annotations

import random
import tempfile
from pathlib import Path

from patchfinch.context import materialize
from patchfinch.engine import Result, merge, split
from patchfinch.receipt import load_candidate, save
from patchfinch.workspace import Project

LINES = [
    "",
    "abc",
    "x",
    "a",
    "c",
    " ",
    "\t x",
    "汉字",
    "🍎",
    "abcdef:",
    "--- a/example",
    "+++ b/example",
]


def sample(rng):
    value = "\n".join(rng.choices(LINES, k=rng.randrange(0, 20)))
    return value + "\n" if rng.random() < 0.7 else value


def independent_files(rng):
    for index in range(10000):
        base = {"a": sample(rng), "b": sample(rng)}
        left = {**base, "a": sample(rng)}
        right = {**base, "b": sample(rng)}
        a, b = split(base, left), split(base, right)
        assert materialize(base, a) == left, index
        assert materialize(base, b) == right, index
        union = merge(a, b)
        assert union == merge(b, a), index
        assert materialize(base, union) == {"a": left["a"], "b": right["b"]}, index
    print("10,000 independent pairs reconstructed in both orders")


def replay_cases(rng):
    checked = 0
    for index in range(144):
        name = ["a.py", "invoice tax.py", "例.py", "src/🍎.py"][index % 4]
        crlf = (index // 4) % 2
        bom = (index // 8) % 2
        new = (index // 16) % 2
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            root = work / "repository"
            root.mkdir()
            target = root / name
            target.parent.mkdir(exist_ok=True)
            if new:
                (target.parent / "__init__.py").write_bytes(b"")
            else:
                value = sample(rng)
                if crlf:
                    value = value.replace("\n", "\r\n")
                target.write_bytes((b"\xef\xbb\xbf" if bom else b"") + value.encode())
            project = Project(root, work, [] if new else [name], create=[name] if new else [])
            state = {name: sample(rng) or "a\n"}
            if state == project.original:
                continue
            result = Result("exhausted", state, [], "", 0, 1, 1, 0, "scripted")
            folder = save(project, result, ["ignored"], model="scripted", requests=[])
            assert load_candidate(project, folder, resume=True) == state, index
            checked += 1
    print(f"{checked} Git patch reconstructions verified")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    rng = random.Random(20261227)
    independent_files(rng)
    replay_cases(rng)
