"""A controlled composition stress test. No inference or hidden-test access during merging."""

from __future__ import annotations

import argparse
import itertools
import json
import tempfile
from pathlib import Path

from iterators import FIXES, TARGET, check, prepare, read_source

from patchfinch.context import materialize
from patchfinch.engine import merge, split
from patchfinch.workspace import digest


def fixtures(repo):
    files, diffs = read_source(repo)
    variants = {}
    for count in range(len(FIXES) + 1):
        for bugs in itertools.combinations(FIXES, count):
            with tempfile.TemporaryDirectory() as td:
                prepare(Path(td), files, diffs, bugs)
                variants[frozenset(bugs)] = (Path(td) / TARGET).read_text()
    return files, diffs, variants


def evaluate(variants):
    """Keep change generation and verification independent of the defect labels."""
    base = {TARGET: variants[frozenset(FIXES)]}
    donors = {bugs: split(base, {TARGET: text}) for bugs, text in variants.items() if bugs}
    rows = []
    outputs = {}
    for left, right in itertools.combinations(donors, 2):
        combined = merge(donors[left], donors[right])
        row = {"a": sorted(left), "b": sorted(right), "oracle_complete": not bool(left & right)}
        if combined is None:
            row.update(conflict=True)
        else:
            proposed = materialize(base, combined)[TARGET]
            hashed = digest(proposed.encode())
            outputs[hashed] = proposed
            row.update(
                conflict=False, output=hashed, expected_source=proposed == variants[left & right]
            )
        rows.append(row)
    return rows, outputs


def main():
    p = argparse.ArgumentParser()
    p.add_argument("repo", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    files, diffs, variants = fixtures(args.repo)
    rows, outputs = evaluate(variants)
    print(len(rows), "donor pairs produced", len(outputs), "distinct outputs", flush=True)
    outcomes = {}
    history = args.output / "verification.jsonl"
    if history.exists():
        for entry in history.read_text().splitlines():
            d = json.loads(entry)
            outcomes[d["sha256"]] = d
    for key, source in outputs.items():
        if key in outcomes:
            continue
        with tempfile.TemporaryDirectory() as td:
            prepare(Path(td), files, diffs, [])
            (Path(td) / TARGET).write_text(source)
            failures = check(Path(td))
            record = {"sha256": key, "failed": sorted({x[1] for x in failures})}
            outcomes[key] = record
            with history.open("a") as f:
                print(json.dumps(record), file=f)
    for row in rows:
        row["passed"] = not row["conflict"] and not outcomes[row["output"]]["failed"]
    summary = {
        "donors": len(variants) - 1,
        "pairs": len(rows),
        "unique_outputs": len(outputs),
        "conflicts": sum(x["conflict"] for x in rows),
        "exact_requested_union": sum(x.get("expected_source", False) for x in rows),
        "can_complete": sum(x["oracle_complete"] for x in rows),
        "complete_and_passed": sum(x["oracle_complete"] and x["passed"] for x in rows),
        "incomplete_and_passed": sum(not x["oracle_complete"] and x["passed"] for x in rows),
        "actual_passes": sum(x["passed"] for x in rows),
    }
    (args.output / "pairs.jsonl").write_text("".join(json.dumps(x) + "\n" for x in rows))
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(summary, flush=True)


if __name__ == "__main__":
    main()
