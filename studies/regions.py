"""Oracle localization experiment. Both prompts see exactly the same definitions."""

import argparse
import ast
import json
import re
import subprocess
import tempfile
import textwrap
import time
from pathlib import Path

from formats import generate
from iterators import FIXES, TARGET, check, prepare, read_source

SCOPE = {
    "seek": ["seekable.seek"],
    "range": ["numeric_range.__eq__", "numeric_range.__hash__"],
    "chunk": ["chunked_even"],
    "slice": ["peekable._get_slice"],
    "bucket": ["bucket.__init__"],
    "exception": ["one", "only"],
    "count": ["constrained_batches"],
}


def functions(text):
    out = {}
    for node in ast.parse(text).body:
        if isinstance(node, ast.FunctionDef):
            out[node.name] = node
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, ast.FunctionDef):
                    out[node.name + "." + item.name] = item
    return out


def proposal(text, names, mode, request, model):
    symbols = functions(text)
    lines = text.splitlines(keepends=True)
    inputs = []
    for name in names:
        node = symbols[name]
        part = textwrap.dedent("".join(lines[node.lineno - 1 : node.end_lineno]))
        inputs.append(name + "\n```python\n" + part + "```")
    if mode == "body":
        instruction = (
            "Return ONLY each corrected function's executable body. The host keeps "
            "the def and docstring. Omit both, starting at the first executable statement."
        )
    else:
        instruction = (
            "Return each complete corrected function starting at def. "
            "Preserve the signature and docstring exactly."
        )
    prompt = (
        f"Fix this Python bug in more_itertools/more.py. {request} {instruction} "
        f"Use exactly {len(names)} Python code fence(s), one per function, in the "
        "given order. No prose.\n\n" + "\n\n".join(inputs)
    )
    raw, stop, errors = generate(model, prompt)
    stats = dict(stop=stop, errors=errors, chars=len(raw), input_chars=len(prompt))
    blocks = re.findall(r"(?ms)^```[^\n]*\n(.*?)^```[ \t]*$", raw)
    if len(blocks) != len(names):
        return None, stats
    for name, block in reversed(list(zip(names, blocks, strict=True))):
        node = symbols[name]
        start, indent = node.lineno, node.col_offset
        if mode == "body":
            offset = 1 if ast.get_docstring(node, clean=False) is not None else 0
            start, indent = node.body[offset].lineno, node.body[offset].col_offset
        new = textwrap.indent(textwrap.dedent(block).rstrip() + "\n", " " * indent)
        lines[start - 1 : node.end_lineno] = [new]
    updated = "".join(lines)
    try:
        after = functions(updated)
        preserved = all(
            ast.dump(after[n].args) == ast.dump(symbols[n].args)
            and ast.get_docstring(after[n], clean=False)
            == ast.get_docstring(symbols[n], clean=False)
            for n in names
        )
    except (SyntaxError, KeyError):
        return None, stats
    return updated, {**stats, "preserved": preserved}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("model")
    args = ap.parse_args()
    files, diffs = read_source(args.repo)
    seen = set()
    if args.output.exists():
        for line in args.output.read_text().splitlines():
            d = json.loads(line)
            seen.add((d["task"], d["mode"], d["model"]))
    for i, (slug, names) in enumerate(SCOPE.items()):
        modes = ["body", "function"]
        for mode in modes[:: 1 if i % 2 else -1]:
            if (slug, mode, args.model) in seen:
                continue
            with tempfile.TemporaryDirectory() as td:
                p = Path(td)
                prepare(p, files, diffs, [slug])
                text = (p / TARGET).read_text()
                t = time.monotonic()
                patch, result = proposal(text, names, mode, FIXES[slug][2], args.model)
                row = dict(
                    task=slug,
                    model=args.model,
                    mode=mode,
                    seconds=round(time.monotonic() - t, 2),
                    parsed=bool(patch),
                    tests="unparsed",
                    **result,
                )
                if patch:
                    (p / TARGET).write_text(patch)
                    try:
                        row["tests"] = "fail" if check(p) else "pass"
                    except (RuntimeError, subprocess.TimeoutExpired):
                        row["tests"] = "incomplete"
                row["success"] = row["tests"] == "pass" and row.get("preserved", False)
            print(row, flush=True)
            with args.output.open("a") as out:
                print(json.dumps(row), file=out)
            time.sleep(10)


if __name__ == "__main__":
    main()
