"""Retrieve likely files using only pre-change sources and public commit titles."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

from patchfinch.locate import evidence, rank, terms
from patchfinch.workspace import clean, permitted

TIPS = {
    "click": "fb0a8e1a6283e5267478120a6cc0a01909fff3b0",
    "flask": "49943b5a94413a530761350f04e896f76e8d620e",
    "pytest": "b252dc21da10c669486b2ace7b052a6b049b7e4b",
}
CUE = re.compile(
    r"\b(?:fix|avoid|handl|ensur|prevent|correct|restor|support)(?:e|es|ed|s|ing)?\b", re.I
)


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])


def cases(root, tip):
    count = 0
    for line in git(root, "log", "-800", "--format=%H %P%x09%s", tip).decode().splitlines():
        revisions, _, title = line.partition("\t")
        if len(revisions.split()) != 2 or not CUE.search(title):
            continue
        commit, parent = revisions.split()
        changes = (
            git(root, "diff", "--name-status", "--no-renames", parent, commit, "--", "src")
            .decode()
            .splitlines()
        )
        changed = [s for s in changes if s.endswith(".py")]
        if len(changed) != 1 or not changed[0].startswith("M\t"):
            continue
        count += 1
        yield commit, parent, changed[0][2:], title
        if count == 50:
            break


def position(target, paths):
    return paths.index(target) + 1 if target in paths else None


def collect(root, project):
    for commit, parent, target, title in cases(root, TIPS[project]):
        query = set(terms(title))
        docs = []
        for line in git(root, "ls-tree", "-r", parent, "--", "src").decode().splitlines():
            meta, _, path = line.partition("\t")
            if (
                not path.endswith(".py")
                or not meta.startswith("100")
                or not all(map(permitted, path.split("/")))
            ):
                continue
            text = git(root, "cat-file", "blob", meta.split()[-1]).decode("utf-8-sig")
            if clean(text) == text:
                docs.append(evidence(path, text, query))
        learned = [x["path"] for x in rank(docs)]
        counts = Counter({d.path: sum(d.counts.values()) for d in docs if d.counts})
        simple = sorted(counts, key=lambda n: (-counts[n], n))
        yield dict(
            repo=project,
            revision=commit,
            files=len(docs),
            target=target,
            locate=position(target, learned),
            raw=position(target, simple),
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "base", type=Path, help="Parent of lookup-click, lookup-flask and lookup-pytest"
    )
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.output.open("x") as out:
        for project in TIPS:
            rows = []
            for row in collect(args.base / f"lookup-{project}", project):
                rows.append(row)
                out.write(json.dumps(row) + "\n")
                out.flush()
            print(
                project,
                len(rows),
                {
                    (arm, k): sum(0 < (r[arm] or 0) <= k for r in rows)
                    for arm in ("raw", "locate")
                    for k in (1, 3)
                },
                flush=True,
            )


if __name__ == "__main__":
    main()
