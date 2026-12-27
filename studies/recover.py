"""Retry only missing transport responses, writing new rows to a separate file."""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("script", choices=["formats", "regions"])
    p.add_argument("repo", type=Path)
    p.add_argument("models", nargs="+")
    args = p.parse_args()
    if args.output.exists():
        sys.exit("Use an empty output path.")
    todo = [json.loads(line) for line in args.source.read_text().splitlines()]
    retained = [r for r in todo if r["stop"] != "unavailable"]
    here = Path(__file__).parent
    with tempfile.TemporaryDirectory() as d:
        target = Path(d) / "completed.jsonl"
        target.write_text("".join(json.dumps(r) + "\n" for r in retained))
        subprocess.run(
            [
                sys.executable,
                str(here / (args.script + ".py")),
                str(args.repo),
                str(target),
                *args.models,
            ],
            check=True,
        )
        new_rows = target.read_text().splitlines()[len(retained) :]
        missing = {(r["model"], r["task"], r["mode"]) for r in todo if r["stop"] == "unavailable"}
        for line in new_rows:
            row = json.loads(line)
            if (row["model"], row["task"], row["mode"]) not in missing:
                raise SystemExit("Input study was incomplete or parameters did not match")
        args.output.write_text("".join(line + "\n" for line in new_rows))


if __name__ == "__main__":
    main()
