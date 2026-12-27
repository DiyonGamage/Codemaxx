"""Fixed total requested output, with one answer versus three prioritized turns."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from iterators import read_source
from repair import run

RING = ["seek", "chunk", "range", "bucket", "slice", "exception", "count"]
GROUPS = [[RING[(i + offset) % 7] for offset in (0, 1, 3)] for i in range(7)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--model", required=True)
    ap.add_argument("--preflight", action="store_true")
    a = ap.parse_args()
    a.output.mkdir(parents=True, exist_ok=True)
    files, diffs = read_source(a.repo)
    for i, group in enumerate(GROUPS):
        if a.preflight:
            run(a.repo, files, diffs, group, a.model, True, 6, 18000, 1536, 1)
            continue
        for steps in (1, 3) if i % 2 == 0 else (3, 1):
            path = a.output / f"{i}-{steps}.json"
            if path.exists():
                continue
            print("start", group, steps, flush=True)
            row = run(
                a.repo,
                files,
                diffs,
                group,
                a.model,
                False,
                6,
                18000,
                1536 // steps,
                steps,
                prioritized=steps == 3,
            )
            path.write_text(json.dumps(row, indent=2) + "\n")
            print(group, steps, row["status"], row["full"], row["seconds"], flush=True)
            time.sleep(10)


if __name__ == "__main__":
    main()
