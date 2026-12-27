"""Second evaluation. Alternate client order and use a common Messages gateway."""

import argparse
import json
import time
from pathlib import Path

from exercises import exercise, preflight, run_claude, run_finch, score

CASES = ["prism", "word-search", "alphametics", "bank-account", "react", "zipper", "two-bucket"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--model", required=True)
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for i, slug in enumerate(CASES):
        case = exercise(args.root, slug)
        preflight(case)
        print(slug, case.count, flush=True)
        if args.preflight:
            continue
        for arm in ["claude", "finch"][:: 1 if i % 2 == 0 else -1]:
            out = args.output / f"{slug}.{arm}.json"
            if out.exists():
                continue
            print("start", slug, arm, flush=True)
            if arm == "finch":
                source, info = run_finch(case, args.model, "messages")
            else:
                source, info = run_claude(case, args.model)
            row = score(case, source, dict(order=i, arm=arm, model=args.model, **info))
            out.write_text(json.dumps(row, indent=2) + "\n")
            print(slug, arm, row["stop"], row["full"], row["seconds"], flush=True)
            time.sleep(10)


if __name__ == "__main__":
    main()
