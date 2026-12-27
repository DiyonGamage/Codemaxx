"""Offline check of previously generated Exercism answers against final gate behavior."""

from __future__ import annotations

import argparse
import ast
import json
import tempfile
from pathlib import Path

from exercises import CHECK, SUITE, exercise

from patchfinch.engine import Result
from patchfinch.receipt import replay, save
from patchfinch.workspace import FinchError, Project, digest


def hidden_only(case):
    tests = case.full["test_public.py"]
    lines = tests.splitlines(keepends=True)
    methods = sorted(
        (
            node
            for node in ast.walk(ast.parse(tests))
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
        ),
        key=lambda n: n.lineno,
    )
    for i, method in reversed(list(enumerate(methods))):
        if i % 3 == 2:
            continue
        start = min([d.lineno for d in method.decorator_list] + [method.lineno])
        lines[start - 1 : method.end_lineno] = [" " * method.col_offset + "pass\n"]
    return "".join(lines)


def evaluate(case, source, gate):
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        root = tmp / "project"
        root.mkdir()
        case.write(root)
        external = tmp / "heldout.py"
        external.write_text(hidden_only(case))
        project = Project(root, tmp, [case.filename])
        if source == case.starter:
            return "unchanged"
        result = Result("exhausted", {case.filename: source}, [], "saved", 0, 0, 0, 0, "archive")
        record = save(project, result, [CHECK], model="archive", requests=[])
        try:
            replay(
                root,
                record,
                tmp / "recheck",
                [case.filename],
                [],
                [CHECK],
                gate_path=external if gate else None,
                apply=True,
            )
        except FinchError as exc:
            if (root / case.filename).read_text() != case.starter:
                raise RuntimeError("A rejected patch reached the project") from exc
            if "failed the separate gate" in str(exc):
                return "gate rejected"
            if "did not pass twice" in str(exc):
                return "public rejected"
            raise
        if (root / case.filename).read_text() != source:
            raise RuntimeError("Verified file differs")
        return "installed"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("finch", type=Path)
    p.add_argument("claude", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    rows = []
    for name, folder in [("finch", args.finch), ("claude", args.claude)]:
        for slug in SUITE:
            case = exercise(args.root, slug)
            row = json.loads((folder / (slug + ".json")).read_text())
            source = (folder / (slug + ".txt")).read_text()
            if digest(source.encode()) != row["sha256"]:
                raise ValueError("Saved answer hash mismatch")
            public = evaluate(case, source, False)
            gated = evaluate(case, source, True)
            if (public == "installed") != row["public"] or (gated == "installed") != row["full"]:
                raise RuntimeError((name, slug, public, gated))
            print(name, slug, public, gated, flush=True)
            rows.append(dict(task=slug, arm=name, sha256=row["sha256"], public=public, gated=gated))
    args.output.write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    main()
