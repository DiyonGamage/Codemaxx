"""Two file-scoped hosted replies, scored with and without compatible combinations."""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
import time
from dataclasses import dataclass, replace
from pathlib import Path

from patchfinch.checks import Gate, Verifier, identity
from patchfinch.client import Client
from patchfinch.engine import Options, Search
from patchfinch.workspace import Project, digest

STARTER = {
    "writer.py": "def encode(items):\n    return list(items)\n",
    "reader.py": "def decode(data):\n    return list(data)\n",
}
CHECK = "python3 -m unittest -q test_public"


@dataclass(frozen=True)
class Case:
    name: str
    spec: str
    public: tuple
    gate: tuple
    writer: str
    reader: str


CASES = [
    Case(
        "runs",
        "The input is a list of integers. Encode consecutive runs as a list of "
        "(value, count) tuples in order. Decode the new representation back to a list.",
        ([4, 4, 3], [(4, 2), (3, 1)]),
        (
            ([], []),
            ([0], [(0, 1)]),
            ([-1, -1, 0, -1], [(-1, 2), (0, 1), (-1, 1)]),
            ([2] * 250, [(2, 250)]),
        ),
        "    from itertools import groupby\n    return [(x,len(list(g))) for x,g in groupby(items)]",
        "    return [v for v,n in data for _ in range(n)]",
    ),
    Case(
        "deltas",
        "The input is a list of integer timestamps in arbitrary order. Keep the first "
        "timestamp as-is. Replace each subsequent value with the signed difference "
        "from its predecessor. Decode by accumulating. Preserve empty lists.",
        ([10, 13, 12], [10, 3, -1]),
        (([], []), ([9], [9]), ([-1, 0, 0, -8], [-1, 1, 0, -8]), ([2**60, 2**60 + 1], [2**60, 1])),
        "    return items[:1] + [b-a for a,b in zip(items,items[1:])]",
        "    from itertools import accumulate\n    return list(accumulate(data))",
    ),
    Case(
        "framing",
        "The input is a list of Unicode strings. Produce a single bytes object. "
        "For each string append its UTF-8 byte length as two unsigned big-endian bytes "
        "then its UTF-8 bytes. Every string fits. Decode a valid stream back to a list.",
        (["a", "é"], bytes([0, 1, 97, 0, 2, 195, 169])),
        (
            ([], b""),
            ([""], bytes([0, 0])),
            (["😀", "x"], bytes([0, 4]) + "😀".encode() + bytes([0, 1, 120])),
            (["a" * 256], bytes([1, 0]) + b"a" * 256),
        ),
        "    chunks = [s.encode() for s in items]\n    return b''.join(len(c).to_bytes(2,'big')+c for c in chunks)",
        "    out=[]\n    while data:\n        n=int.from_bytes(data[:2],'big')\n        out.append(data[2:2+n].decode())\n        data=data[2+n:]\n    return out",
    ),
]


def suite(pairs, external=False):
    source = "import unittest\nfrom writer import encode\nfrom reader import decode\n\nclass Tests(unittest.TestCase):\n"
    for i, (value, wire) in enumerate(pairs):
        source += (
            f"    def test_wire_{i}(self):\n        self.assertEqual(encode({value!r}),{wire!r})\n"
        )
        source += f"    def test_roundtrip_{i}(self):\n        self.assertEqual(decode(encode({value!r})),{value!r})\n"
        if external:
            source += f"    def test_decode_{i}(self):\n        self.assertEqual(decode({wire!r}),{value!r})\n"
    return source


class StableVerifier(Verifier):
    """Exclude volatile unittest elapsed times from both arms before prompting."""

    def __call__(self, state):
        verdict = super().__call__(state)
        return replace(
            verdict,
            feedback=re.sub(
                r"(?m)^Ran (\d+) tests? in [0-9.]+s$", r"Ran \1 tests", verdict.feedback
            ),
        )


class Separate(Search):
    def alternatives(self, prior, edits, candidate):
        for state, kind in super().alternatives(prior, edits, candidate):
            if kind != "combine":
                yield state, kind


class Unmatched(Exception):
    pass


def summarize(r):
    return dict(
        status=r.status,
        source=r.source,
        checks=r.checks,
        probes=r.probes,
        attempts=r.attempts,
        seconds=r.seconds,
        state=identity(r.state),
        events=r.events,
    )


def run(case, preflight, joint=False):
    with tempfile.TemporaryDirectory() as td:
        path = Path(td)
        root = path / "app"
        root.mkdir()
        for file, content in STARTER.items():
            (root / file).write_text(content)
        (root / "test_public.py").write_text(suite([case.public]), encoding="utf8")
        external = path / "external.py"
        external.write_text(suite(case.gate, True), encoding="utf8")
        p = Project(root, path, list(STARTER), ["test_public.py"])
        if preflight:
            verify = StableVerifier(p, [CHECK])
            g = Gate(p, external)
            pair = {
                "writer.py": "def encode(items):\n" + case.writer + "\n",
                "reader.py": "def decode(data):\n" + case.reader + "\n",
            }
            before = verify(p.original)
            partial = verify({**p.original, "writer.py": pair["writer.py"]})
            assert (
                len(before.failed) == len(partial.failed) == 1 and before.failed != partial.failed
            )
            assert verify(pair).passed and g(pair).passed and not g(p.original).passed
            return

        issue = (
            "Migrate writer.encode and reader.decode together. Keep their signatures. "
            "Readers only need to support the new format. Do not mutate inputs. " + case.spec
        )
        options = Options(steps=1 if joint else 2, by_file=not joint, probes=8, context=12000)
        client = Client(
            os.environ["OPENAI_BASE_URL"],
            "gemini-4-neon",
            1024 if joint else 512,
            3,
            100,
            fallbacks=("glm-5.4", "claude-fable-5.2"),
        )
        transcript = []

        def hosted(system, user, deadline):
            answer = client(system, user, deadline)
            transcript.append((system, user, answer))
            return answer

        def play(engine, model, seconds):
            end = time.monotonic() + seconds
            verify = StableVerifier(p, [CHECK], deadline=end)
            gate = Gate(p, external, deadline=end)
            search = engine(p.original, p.refs, issue, model, verify, options=options, deadline=end)
            return search.run(gate)

        result = play(Search, hosted, 300)
        replayed = 0

        def replay(system, user, deadline):
            nonlocal replayed
            if replayed >= len(transcript) or transcript[replayed][:2] != (system, user):
                raise Unmatched
            replayed += 1
            return transcript[replayed - 1][2]

        control = None
        if len(transcript) == 2:
            try:
                other = play(Separate, replay, 120)
                if replayed == 2:
                    control = summarize(other)
            except Unmatched:
                pass
        return dict(
            task=case.name,
            requests=client.requests,
            replies=[
                dict(prompt=digest((s + "\0" + u).encode()), answer=digest(a.encode()))
                for s, u, a in transcript
            ],
            search=summarize(result),
            separate=control,
        )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preflight", action="store_true")
    ap.add_argument("--joint", action="store_true", help="One answer with both modules editable")
    ap.add_argument("--output", type=Path)
    args = ap.parse_args()
    if not args.preflight:
        if not args.output:
            ap.error("Use --preflight or provide --output")
        args.output.mkdir(parents=True, exist_ok=True)
    for case in CASES:
        if args.preflight:
            run(case, True)
            print(case.name, "preflight OK", flush=True)
            continue
        dest = args.output / (case.name + ".json")
        if dest.exists():
            continue
        print("start", case.name, flush=True)
        row = run(case, False, args.joint)
        dest.write_text(json.dumps(row, indent=2) + "\n")
        print(
            case.name,
            row["search"]["status"],
            row["search"]["source"],
            (row["separate"] or {}).get("status", "unmatched"),
            flush=True,
        )
        time.sleep(8)


if __name__ == "__main__":
    main()
