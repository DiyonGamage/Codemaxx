"""Controlled edit-format study using four public LFRX tasks. See studies/README.md."""

import argparse
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

REV = "d162d0724943b45367e8408f336f6f712a14fb60"
CASES = ["ranges", "slug", "ledger", "versions"]
BEFORE = '''"""Operations used by both batch and interactive clients."""
from typing import Iterable


def select_recent(values: Iterable[int], threshold: int):
    """Public helper retained for existing users."""
    return [x for x in values if x >= threshold]


DEFAULT_LIMIT = 500


'''
AFTER = '''


def page(values, start=0, limit=DEFAULT_LIMIT):
    """Take a view of the requested items."""
    if start < 0 or limit < 0:
        raise ValueError("invalid page")
    return values[start:start + limit]
'''
TRIALS = {
    "whole": "Return the entire new solution.py in one Python code fence.",
    "search": """Return ONE exact replacement inside one code fence in this format.
<<<<<<< SEARCH
<exact old lines including indentation>
=======
<replacement lines>
>>>>>>> REPLACE""",
    "region": "Return only the complete replacement of the target function (including its def) in one Python code fence. Any new helpers or imports must go in that region.",
}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def generate(model, prompt):
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 768,
        "stream": False,
        "temperature": 0,
    }
    url = os.environ["OPENAI_BASE_URL"].rstrip("/") + "/chat/completions"
    if not url.startswith("https://"):
        raise ValueError("Use an HTTPS provider")
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={
            "User-Agent": "PatchFinch-evaluation",
            "Authorization": "Bearer " + os.environ["OPENAI_API_KEY"],
            "Content-Type": "application/json",
        },
    )
    failures = []
    for delay in (0, 8, 19, 35, 60):
        time.sleep(delay)
        try:
            with urllib.request.build_opener(NoRedirect()).open(req, timeout=100) as r:
                data = json.load(r)
            choice = data["choices"][0]
            return choice["message"]["content"] or "", choice["finish_reason"], failures
        except urllib.error.HTTPError as exc:
            failures.append(exc.code)
            if exc.code not in (408, 429, 500, 502, 503, 504):
                break
        except (OSError, ValueError, KeyError, IndexError):
            failures.append(0)
    return "", "unavailable", failures


def apply(text, body, original, mode):
    fences = re.findall(r"(?ms)^```[^\n]*\n(.*?)^```[ \t]*$", text)
    if len(fences) != 1:
        return None
    code = fences[0].rstrip("\n")
    if mode == "whole":
        return code + "\n"
    if mode == "region":
        return BEFORE + code + AFTER
    m = re.fullmatch(r"<<<<<<< SEARCH\n(.+?)\n=======\n(.*?)\n>>>>>>> REPLACE", code, re.S)
    if not m or original.count(m[1]) != 1 or m[1] not in body:
        return None
    return original.replace(m[1], m[2])


def grade(root, name, code):
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        (p / "solution.py").write_text(code)
        (p / "test_public.py").write_bytes((root / "tasks" / name / "test_public.py").read_bytes())
        (p / "hidden.py").write_bytes((root / "hidden.py").read_bytes())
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
            "--ro-bind",
            td,
            "/work",
            "--chdir",
            "/work",
            "/usr/bin/prlimit",
            "--cpu=4",
            "--as=536870912",
            "--nproc=32",
            "--",
            "/usr/bin/python3",
            "-B",
            "-m",
            "unittest",
            "-q",
            "test_public",
            "hidden." + name.title(),
        ]
        try:
            r = subprocess.run(cmd, timeout=10, capture_output=True)
        except subprocess.TimeoutExpired:
            return "timeout"
        if r.returncode == 0 and b"Ran 10 tests" in r.stderr:
            return "pass"
        if b"Ran " not in r.stderr:
            raise RuntimeError("check isolation and test runner")
        return "fail"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("lfrx", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("models", nargs="+")
    args = ap.parse_args()
    rev = subprocess.check_output(["git", "-C", args.lfrx, "rev-parse", "HEAD"], text=True).strip()
    if rev != REV:
        raise SystemExit("Use LFRX at " + REV)
    root = args.lfrx / "benchmarks" / "paired"
    seen = set()
    if args.output.exists():
        for line in args.output.read_text().splitlines():
            row = json.loads(line)
            seen.add((row["model"], row["task"], row["mode"]))
    modes = list(TRIALS)
    for i, name in enumerate(CASES):
        base = root / "tasks" / name
        body = (base / "solution.py").read_text().strip()
        source = BEFORE + body + AFTER
        assert grade(root, name, source) == "fail"
        task = (base / "task.txt").read_text().split("Run python")[0].strip()
        for k in range(3):
            for j, model in enumerate(args.models):
                mode = modes[(i + j + k) % 3]
                if (model, name, mode) in seen:
                    continue
                prompt = f"""{task}
Preserve the unrelated helpers, imports, constants and comments verbatim. No execution tools are available. {TRIALS[mode]} No prose.

solution.py
```python
{source}```"""
                start = time.monotonic()
                text, stop, failures = generate(model, prompt)
                elapsed = round(time.monotonic() - start, 2)
                code = apply(text, body, source, mode)
                preserved = bool(code and code.startswith(BEFORE) and code.endswith(AFTER))
                status = grade(root, name, code) if code else "unparsed"
                row = dict(
                    model=model,
                    task=name,
                    mode=mode,
                    stop=stop,
                    errors=failures,
                    seconds=elapsed,
                    chars=len(text),
                    parsed=bool(code),
                    preserved=preserved,
                    tests=status,
                    success=status == "pass" and preserved,
                )
                print(row, flush=True)
                with args.output.open("a") as out:
                    print(json.dumps(row), file=out)
                time.sleep(4)


if __name__ == "__main__":
    main()
