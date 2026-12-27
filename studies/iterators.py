"""Build and validate fixtures by reversing seven upstream more-itertools fixes."""

from __future__ import annotations

import argparse
import itertools
import json
import re
import subprocess
import tempfile
from pathlib import Path

REV = "dee080e17b6f9130c3e381f49578caa258e08a36"
TARGET = "more_itertools/more.py"
FILES = [
    "LICENSE",
    "more_itertools/__init__.py",
    "more_itertools/recipes.py",
    TARGET,
    "tests/__init__.py",
    "tests/test_more.py",
]
FIXES = {
    "seek": (
        "9cb9bf106364ece6ec66890398dc82a723c850de",
        ["SeekableTest"],
        "In seekable, relative_seek after seeking past the end must use the requested "
        "position as its origin, even when the source is exhausted.",
    ),
    "range": (
        "c629214760c78c0a2235e896d335cccfb3a64466",
        ["NumericRangeTests"],
        "numeric_range equality and hashing must work for lengths above sys.maxsize "
        "without materializing the sequence.",
    ),
    "chunk": (
        "fbd55137fe47b44f55190c3714c75f1b21bf834d",
        ["ChunkedEvenTests"],
        "Make chunked_even yield nothing for zero size, and raise ValueError('n must "
        "be at least 0') for negative size. Neither case may consume any input.",
    ),
    "slice": (
        "e6ce1b0f65a57c459fc5004ad84158447b65b0ac",
        ["PeekableTests"],
        "In peekable, slicing with a finite nonnegative start, omitted stop and negative "
        "step must never read past start. Preserve normal slice semantics.",
    ),
    "bucket": (
        "67fcf640477c78605580f5ee703a54c73c1e7a8a",
        ["BucketTests"],
        "In bucket, a supplied callable validator must still be used when falsey.",
    ),
    "exception": (
        "def2dabea858b6ecb84ee0c52e6e07929f2c409c",
        ["OneTests", "OnlyTests"],
        "Ensure one and only raise the exact supplied too_long or too_short "
        "exception even when it is falsey. Preserve default behavior.",
    ),
    "count": (
        "d032cab7798c7a072ecbb8ade4dfa50030c75cb5",
        ["ConstrainedBatchesTests"],
        "In constrained_batches, reject nonpositive max_count with ValueError "
        "('maximum count must be greater than zero'). Keep None unlimited.",
    ),
}
CLASSES = {c: key for key, (_, classes, _) in FIXES.items() for c in classes}
ARGS = ["tests.test_more." + c for c in CLASSES]


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def read_source(repo: Path):
    files = {name: git(repo, "show", f"{REV}:{name}") for name in FILES}
    deltas = {
        key: git(repo, "diff", rev + "^", rev, "--", TARGET) for key, (rev, _, _) in FIXES.items()
    }
    return files, deltas


def prepare(directory, files, deltas, bugs):
    for name, data in files.items():
        p = directory / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        if name == TARGET:
            p.chmod(0o755)
    for key in bugs:
        subprocess.run(
            ["git", "apply", "-R", "--whitespace=nowarn"],
            cwd=directory,
            input=deltas[key],
            check=True,
        )


def check(directory):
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
        str(directory.resolve()),
        "/work",
        "--chdir",
        "/work",
        "/usr/bin/prlimit",
        "--cpu=10",
        "--as=1500000000",
        "--nproc=48",
        "--",
        "/usr/bin/python3",
        "-B",
        "-m",
        "unittest",
        "-q",
        *ARGS,
    ]
    r = subprocess.run(cmd, timeout=20, capture_output=True, text=True, errors="replace")
    if "Ran 105 tests in " not in r.stderr:
        raise RuntimeError("Check isolation or test count\n" + r.stderr[-500:])
    matches = re.findall(r"^(?:ERROR|FAIL): (\w+) \(tests.test_more\.(\w+)\.", r.stderr, re.M)
    assert bool(matches) == bool(r.returncode), r.stderr[-500:]
    return [(CLASSES[cls], cls + "." + method) for method, cls in matches]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("repo", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    files, deltas = read_source(args.repo)
    completed = set()
    if args.output.exists():
        for line in args.output.read_text().splitlines():
            completed.add(tuple(json.loads(line)["reverted"]))
    for n in range(len(FIXES) + 1):
        for bugs in itertools.combinations(FIXES, n):
            if bugs in completed:
                continue
            with tempfile.TemporaryDirectory() as td:
                work = Path(td)
                prepare(work, files, deltas, bugs)
                problems = check(work)
                row = {
                    "reverted": bugs,
                    "failures": sorted(k for _, k in problems),
                    "matched": set(bugs) == {key for key, _ in problems},
                }
                print(bugs, len(problems), row["matched"], flush=True)
                with args.output.open("a") as out:
                    print(json.dumps(row), file=out)


if __name__ == "__main__":
    main()
