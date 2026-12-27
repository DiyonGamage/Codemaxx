"""A pinned public benchmark with every third unit test withheld until grading."""

from __future__ import annotations

import argparse
import ast
import dataclasses
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REV = "21db81a6072fafbf9986f10a8abd6c64613cbff8"
REPO = "exercism/python"
SUITE = ["dominoes", "satellite", "book-store", "sgf-parsing", "paasio", "rest-api", "pov"]
CHECK = "python3 -m unittest -q"
LIMIT = 420


@dataclasses.dataclass(frozen=True)
class Exercise:
    slug: str
    task: str
    filename: str
    starter: str
    sample: str
    public: dict[str, str]
    full: dict[str, str]
    count: int

    def write(self, directory, answer=None, full=False):
        (directory / self.filename).write_text(self.starter if answer is None else answer)
        for filename, text in (self.full if full else self.public).items():
            (directory / filename).write_text(text)


def exercise(root: Path, slug: str):
    src = root / "exercises" / "practice" / slug
    mod = slug.replace("-", "_")
    filename = mod + ".py"
    tests = (src / (mod + "_test.py")).read_text()
    lines = tests.splitlines(keepends=True)
    methods = sorted(
        [
            node
            for node in ast.walk(ast.parse(tests))
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
        ],
        key=lambda n: n.lineno,
    )
    for method in reversed(methods[2::3]):
        start = min([d.lineno for d in method.decorator_list] + [method.lineno])
        del lines[start - 1 : method.end_lineno]
    helpers = {
        p.name: p.read_text()
        for p in src.glob("*.py")
        if p.name not in (filename, mod + "_test.py")
    }
    public = {"test_public.py": "".join(lines), **helpers}
    full = {"test_public.py": tests, **helpers}
    docs = src / ".docs"
    brief = (docs / "instructions.md").read_text()
    if (docs / "instructions.append.md").exists():
        brief += "\n" + (docs / "instructions.append.md").read_text()
    task = (
        f"Implement the Python exercise in {filename}. Change only {filename}. Use the "
        f"standard library. Read test_public.py for examples. Additional tests are "
        f"withheld. Run {CHECK} to verify.\n\n{brief}"
    )
    return Exercise(
        slug,
        task,
        filename,
        (src / filename).read_text(),
        (src / ".meta/example.py").read_text(),
        public,
        full,
        len(methods),
    )


def grade(case, source, full=True):
    """Only the requested file crosses into this fresh, offline grading process."""
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        case.write(p, source, full)
        cmd = [
            "bwrap",
            "--unshare-all",
            "--die-with-parent",
            "--new-session",
            "--clearenv",
            "--ro-bind",
            "/usr",
            "/usr",
            "--symlink",
            "usr/lib",
            "/lib",
            "--symlink",
            "usr/lib64",
            "/lib64",
            "--dev",
            "/dev",
            "--proc",
            "/proc",
            "--tmpfs",
            "/tmp",
            "--ro-bind",
            td,
            "/work",
            "--chdir",
            "/work",
            "/usr/bin/prlimit",
            "--cpu=10",
            "--as=536870912",
            "--nproc=48",
            "--",
            "/usr/bin/python3",
            "-B",
            "-m",
            "unittest",
            "-q",
        ]
        try:
            result = subprocess.run(
                cmd, timeout=20, capture_output=True, text=True, errors="replace"
            )
        except subprocess.TimeoutExpired:
            return False, "Timeout"
        count = case.count if full else case.count - case.count // 3
        ok = result.returncode == 0 and re.search(rf"Ran {count} tests? in ", result.stderr)
        return bool(ok), result.stderr[-500:]


def preflight(case):
    for full in [False, True]:
        ok, error = grade(case, case.sample, full=full)
        if not ok:
            raise SystemExit(f"{case.slug}: upstream example failed\n{error}")
        if grade(case, case.starter, full=full)[0]:
            raise SystemExit("Starter passed " + case.slug)


def score(case, source, details):
    row = {
        "task": case.slug,
        "tests": case.count,
        "withheld": case.count // 3,
        "changed": source != case.starter,
        "public": grade(case, source, False)[0],
        "full": grade(case, source)[0],
        "sha256": hashlib.sha256(source.encode()).hexdigest(),
        **details,
    }
    return row


def run_claude(case, model, full_shell=False):
    from claude_client import claude

    with tempfile.TemporaryDirectory() as td:
        path = Path(td)
        case.write(path)
        details, _ = claude(path, case.task, model, LIMIT, full_shell=full_shell)
        target = path / case.filename
        source = case.starter
        if not target.is_symlink() and target.is_file() and target.stat().st_size < 100_000:
            source = target.read_text(errors="replace")
        return source, details


def run_finch(case, model, protocol="chat"):
    with tempfile.TemporaryDirectory() as td:
        path = Path(td)
        case.write(path)
        cmd = [
            sys.executable,
            "-m",
            "patchfinch",
            "fix",
            case.task,
            "-C",
            td,
            "--protocol",
            protocol,
            "--model",
            model,
            "--edit",
            case.filename,
            "--check",
            CHECK,
            "--apply",
            "--json",
            "--deadline",
            str(LIMIT),
            "--steps",
            "4",
            "--probes",
            "8",
            "--max-tokens",
            "4096",
        ]
        for source in case.public:
            cmd += ["--read", source]
        start = time.monotonic()
        details = {}
        try:
            run = subprocess.run(cmd, text=True, capture_output=True, timeout=LIMIT)
            if run.returncode not in (0, 1, 3):
                raise RuntimeError(run.stderr[-400:])
            result = json.loads(run.stdout)
            report = json.loads((Path(result["run"]) / "report.json").read_text())
            details = dict(
                stop="success" if result["applied"] else report["status"],
                turns=result["attempts"],
                requests=report["requests"],
                verifications=result["checks"],
                source=report["source"],
            )
        except subprocess.TimeoutExpired:
            details["stop"] = "timeout"
        details["seconds"] = round(time.monotonic() - start, 2)
        return (path / case.filename).read_text(), details


def main():
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path, help=f"{REPO} at {REV}")
    p.add_argument(
        "--arm", choices=["preflight", "claude", "claude-shell", "finch"], default="preflight"
    )
    p.add_argument("--model")
    p.add_argument("--output", type=Path)
    p.add_argument("--only", choices=SUITE, nargs="+")
    args = p.parse_args()
    config = json.loads((args.root / "config.json").read_text())
    selection = [e["slug"] for e in config["exercises"]["practice"] if e["difficulty"] >= 7]
    if selection != SUITE:
        raise SystemExit("Use exercism/python at " + REV)
    for slug in args.only or (SUITE[::-1] if args.arm == "claude-shell" else SUITE):
        case = exercise(args.root, slug)
        preflight(case)
        if args.arm == "preflight":
            print(slug, "ok", case.count, case.count // 3, flush=True)
            continue
        if not args.output or not args.model:
            p.error("Set --model and --output for a live run.")
        args.output.mkdir(exist_ok=True, parents=True)
        out = args.output / (slug + ".json")
        if out.exists():
            continue
        if args.arm == "finch":
            source, info = run_finch(case, args.model)
        else:
            source, info = run_claude(case, args.model, args.arm == "claude-shell")
        row = score(case, source, dict(model=args.model, arm=args.arm, **info))
        (args.output / (slug + ".txt")).write_text(source)
        out.write_text(json.dumps(row, indent=2) + "\n")
        print(
            slug,
            row["stop"],
            row["seconds"],
            row["changed"],
            row["public"],
            row["full"],
            flush=True,
        )
        time.sleep(5)


if __name__ == "__main__":
    main()
