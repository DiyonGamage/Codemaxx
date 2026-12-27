"""PatchFinch command line."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

from . import __version__
from .checks import Gate, Verifier
from .client import Client
from .context import SYSTEM, prompt
from .engine import Options, Search
from .locate import suggest
from .receipt import load_candidate, replay, save
from .workspace import FinchError, Project, clean


def integer(lo, hi):
    def convert(s):
        v = int(s)
        if not lo <= v <= hi:
            raise argparse.ArgumentTypeError(f"Expected {lo} to {hi}")
        return v

    return convert


def parser():
    p = argparse.ArgumentParser(
        prog="patchfinch", description="Propose small repairs and test them on disposable copies."
    )
    p.add_argument("--version", action="version", version=__version__)
    cmds = p.add_subparsers(dest="action", required=True)
    for action, title in [
        ("locate", "Rank likely files locally without running code"),
        ("fix", "Generate a patch and check it twice"),
        ("inspect", "Preview model input without a network call or a check"),
        ("replay", "Check a saved patch without a model"),
        ("demo", "Exercise a scripted repair without an API key"),
    ]:
        c = cmds.add_parser(action, help=title)
        if action == "demo":
            c.add_argument(
                "--trust-check",
                action="store_true",
                help="Run the built-in example without isolation",
            )
            continue
        c.add_argument("-C", "--project", type=Path, default=Path.cwd())
        if action == "locate":
            c.add_argument("task")
            c.add_argument("--limit", type=integer(1, 100), default=8)
            c.add_argument("--json", action="store_true")
            continue
        c.add_argument(
            "--edit",
            action="append",
            default=[],
            metavar="FILE",
            help="Authorize an existing file (repeatable)",
        )
        c.add_argument(
            "--create",
            action="append",
            default=[],
            metavar="FILE",
            help="Authorize a new file in an existing directory",
        )
        if action == "replay":
            c.add_argument("run", type=Path)
        else:
            c.add_argument("task")
            c.add_argument(
                "--read",
                action="append",
                default=[],
                metavar="FILE",
                help="Share a read-only reference (repeatable)",
            )
            c.add_argument(
                "--context",
                type=integer(1500, 500000),
                default=32000,
                help="Maximum input characters",
            )
            c.add_argument(
                "--by-file",
                action="store_true",
                help="Rotate one editable file per turn. Treat the others as references.",
            )
            c.add_argument("--mode", choices=["auto", "file", "definition", "body"], default="auto")
            c.add_argument(
                "--focus",
                action="append",
                default=[],
                metavar="SYMBOL",
                help="Select a Python name, e.g. Cart.total",
            )
        if action in ("fix", "replay"):
            c.add_argument(
                "--check",
                action="append",
                required=True,
                metavar="COMMAND",
                help="Verifier command without shell syntax (repeatable)",
            )
            c.add_argument(
                "--gate",
                type=Path,
                metavar="FILE",
                help="Require a separate external unittest or node:test suite before acceptance",
            )
            c.add_argument("--timeout", type=integer(1, 3600), default=30, help="Seconds per check")
            c.add_argument(
                "--apply",
                action="store_true",
                help="Install only a verified patch, subject to a freshness check",
            )
            c.add_argument(
                "--trust-check",
                action="store_true",
                help="Run generated code without isolation. Use only in a trusted disposable environment",
            )
        if action == "fix":
            c.add_argument(
                "--resume",
                type=Path,
                metavar="RUN",
                help="Recheck an unfinished patch and continue from it with a new budget",
            )
            c.add_argument(
                "--base-url",
                default=os.getenv("OPENAI_BASE_URL", ""),
                help="HTTPS API root, usually ending in /v1",
            )
            c.add_argument(
                "--protocol",
                choices=("chat", "messages"),
                default="chat",
                help="Bearer-authenticated Chat Completions or Messages API",
            )
            c.add_argument("--model", default=os.getenv("OPENAI_MODEL", ""))
            c.add_argument(
                "--fallback-model",
                action="append",
                default=[],
                metavar="MODEL",
                help="Permit a same-provider model on transient errors within --retries (repeatable)",
            )
            c.add_argument(
                "--part",
                action="append",
                default=[],
                metavar="PRIORITY",
                help="Emphasize one requirement per turn (repeat in order). Include all requirements in the task.",
            )
            c.add_argument("--steps", type=integer(1, 40), default=4, help="Maximum model replies")
            c.add_argument(
                "--probes",
                type=integer(0, 64),
                default=8,
                help="Extra patch evaluations for isolation and combination",
            )
            c.add_argument(
                "--deadline",
                type=integer(1, 7200),
                default=420,
                help="Seconds for the entire repair",
            )
            c.add_argument("--max-tokens", type=integer(32, 64000), default=2048)
            c.add_argument("--retries", type=integer(0, 6), default=3)
            c.add_argument("--request-timeout", type=integer(1, 3600), default=120)
            c.add_argument("--json", action="store_true", help="Emit a machine-readable result")
    return p


def progress(event):
    kind = event["event"]
    if kind == "check":
        message = "pass" if event["passed"] else f"{event['failures']} failure(s)"
        print(f"  {event['kind']:10} {message}   {event['seconds']:.2f}s", file=sys.stderr)
    elif kind == "request":
        print(
            f"  attempt {event['attempt']}  {event['chars']:,} input characters · "
            f"{len(event['regions'])} region(s)",
            file=sys.stderr,
        )
    else:
        print(f"  {kind}", file=sys.stderr)


def execute(args, cache):
    start = time.monotonic()
    if args.action == "locate":
        result = suggest(args.project, args.task, args.limit)
        if args.json:
            print(json.dumps(result))
        else:
            print(f"{result['indexed']} files indexed locally · {result['skipped']} skipped")
            for row in result["matches"]:
                print(f"{row['path']}:{row['line']}  {', '.join(row['terms'])}")
            if not result["matches"]:
                print("No matches. Try a function or filename.")
        return 0
    if args.action == "demo":
        from .demo import demo

        return demo(cache, args.trust_check)
    if args.action == "replay":
        replay(
            args.project,
            args.run,
            cache,
            args.edit,
            args.create,
            args.check,
            trust=args.trust_check,
            timeout=args.timeout,
            apply=args.apply,
            gate_path=args.gate,
        )
        print("Verified twice" + (" and applied." if args.apply else "."))
        return 0
    project = Project(args.project, cache, args.edit, args.read, args.create)
    if not args.task.strip() or clean(args.task) != args.task:
        raise FinchError("Supply a nonempty task without credentials")
    if args.action == "inspect":
        slots, body = prompt(
            project.original,
            project.refs,
            args.task,
            context=args.context,
            mode=args.mode,
            focus=args.focus,
            file_turn=0 if args.by_file else None,
        )
        print(SYSTEM + "\n\n" + body)
        return 0
    deadline = start + args.deadline
    client = Client(
        args.base_url,
        args.model,
        args.max_tokens,
        args.retries,
        args.request_timeout,
        args.protocol,
        fallbacks=tuple(args.fallback_model),
    )
    verifier = Verifier(
        project, args.check, trust=args.trust_check, timeout=args.timeout, deadline=deadline
    )
    cfg = Options(
        steps=args.steps,
        probes=args.probes,
        context=args.context,
        mode=args.mode,
        focus=tuple(args.focus),
        parts=tuple(args.part),
        by_file=args.by_file,
    )
    search = Search(
        project.original,
        project.refs,
        args.task,
        client,
        verifier,
        options=cfg,
        deadline=deadline,
        progress=None if args.json else progress,
    )
    gate = (
        Gate(project, args.gate, trust=args.trust_check, timeout=args.timeout, deadline=deadline)
        if args.gate
        else None
    )
    seed = load_candidate(project, args.resume, gate, resume=True) if args.resume else None
    result = search.run(gate, resume=seed)
    folder = save(
        project,
        result,
        args.check,
        model=args.model,
        protocol=args.protocol,
        requests=client.requests,
        gate=gate,
        trust=args.trust_check,
    )
    if args.apply and result.passed:
        project.install(result.state)
    summary = dict(
        status=result.status,
        run=str(folder),
        applied=args.apply and result.passed,
        attempts=result.attempts,
        checks=result.checks,
        seconds=result.seconds,
        reason=result.reason,
    )
    if args.json:
        print(json.dumps(summary))
    else:
        print(f"\n{result.status.upper()} · {result.attempts} attempts · {result.checks} checks")
        print(result.reason)
        print("Applied." if summary["applied"] else "Working files unchanged.")
        print("Run directory", folder)
    return {"verified": 0, "rejected": 1, "exhausted": 1, "timeout": 3, "unavailable": 3}[
        result.status
    ]


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        with tempfile.TemporaryDirectory(prefix="patchfinch-") as td:
            return execute(args, Path(td))
    except (FinchError, ValueError, OSError, KeyError) as e:
        print("PatchFinch:", clean(str(e)), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        return 130
