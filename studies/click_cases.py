"""Regression smoke test for an installed PatchFinch CLI on upstream Click sources."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import tempfile
import textwrap
import time
from pathlib import Path

CASES = {
    "color": (
        "07c909f23f0f83b5ca137c167b9a134d66201f67",
        "termui.py",
        "In click.style, support color index 0 for fg and bg. Validate indexed and RGB "
        "colors as non-bool integers from 0 to 255, raising ValueError('Unknown color ...') "
        "on invalid values. Keep named colors, reset, RGB lists and tuples.",
        r"self.assertEqual(click.style('o',fg=0),'\x1b[38;5;0mo\x1b[0m')",
        [
            r"self.assertEqual(click.style('b',bg=0),'\x1b[48;5;0mb\x1b[0m')",
            r"self.assertEqual(click.style('c',fg=[3,0,255]),'\x1b[38;2;3;0;255mc\x1b[0m')",
            """for c in [-1,256,(1,256,0),(False,1,1),[],(0,0)]:
    with self.assertRaisesRegex(ValueError,'Unknown color'):
        click.style('z',bg=c)""",
        ],
    ),
    "short": (
        "f67c2bb6c2f055c1c7a57cd46c3697fc26a7742e",
        "utils.py",
        "Fix make_default_short_help to respect abbreviations. A period ends a sentence "
        "at end of text or before a capital or digit, not before a lowercase word. "
        "Use a literal three-dot suffix when truncating. Never split a word.",
        "self.assertEqual(click.utils.make_default_short_help('Go vs. stay.', 35),'Go vs. stay.')",
        [
            "self.assertEqual(click.utils.make_default_short_help('Go now. 5 remain.',12),'Go now.')",
            "self.assertEqual(click.utils.make_default_short_help('Non-trivial.',7),'...')",
            "self.assertEqual(click.utils.make_default_short_help('Go now. Or stay.',7),'Go now.')",
        ],
    ),
    "order": (
        "047adef258fc25566163ffc3efd14effc0ef7352",
        "core.py",
        "Command.get_help_option_names must preserve declaration order, drop duplicates "
        "after the first occurrence and skip conflicts with both options and secondary options.",
        """cmd=click.Command('app')
for ns in [['--assist','-a','--hi'],['--hi','-a','--assist'],['-a','--hi','--assist']]:
    self.assertEqual(cmd.get_help_option_names(click.Context(cmd,help_option_names=ns)),ns)""",
        [
            """cmd=click.Command('app')
ctx=click.Context(cmd,help_option_names=['-x','--help','-x','--z'])
self.assertEqual(cmd.get_help_option_names(ctx),['-x','--help','--z'])""",
            """cmd=click.Command('demo',params=[click.Option(['--save/--no-save'])])
ctx=click.Context(cmd,help_option_names=['--save','-h','--no-save'])
self.assertEqual(cmd.get_help_option_names(ctx),['-h'])""",
            """cmd=click.Command('demo',params=[click.Option(['--help'])])
self.assertEqual(cmd.get_help_option_names(click.Context(cmd)),[])""",
        ],
    ),
    "sentinel": (
        "f58ca3e81424a35626c8a475eb59ab95589008ce",
        "_utils.py",
        "Preserve enum member identity for both Sentinel members under copy, deepcopy "
        "and pickle round trips, including when held by a click.Option. Keep enum values and repr.",
        """from click._utils import UNSET
import pickle
self.assertIs(pickle.loads(pickle.dumps(UNSET)),UNSET)""",
        [
            """from click._utils import FLAG_NEEDS_VALUE
import copy
self.assertIs(copy.copy(FLAG_NEEDS_VALUE),FLAG_NEEDS_VALUE)""",
            """from click._utils import FLAG_NEEDS_VALUE
import pickle
self.assertIs(pickle.loads(pickle.dumps(FLAG_NEEDS_VALUE)),FLAG_NEEDS_VALUE)""",
            """from click._utils import UNSET
import pickle
obj=pickle.loads(pickle.dumps(click.Option(['--tag'])))
self.assertIs(obj.default,UNSET)""",
        ],
    ),
    "environment": (
        "c53d3732b98c764932e146c007146ad402acb229",
        "core.py",
        "Fix Option.get_error_hint when show_envvar is true. A sequence of variable names "
        "should be individually quoted and comma separated. Empty envvar values should add "
        "no annotation. Preserve string and disabled behavior.",
        """o=click.Option(['--mode'],show_envvar=True,envvar=['MODE','FALLBACK'])
self.assertEqual(o.get_error_hint(None),"'--mode' (env var: 'MODE', 'FALLBACK')")""",
        [
            """o=click.Option(['--mode'],show_envvar=True,envvar=[])
self.assertEqual(o.get_error_hint(None),"'--mode'")""",
            """o=click.Option(['--mode'],show_envvar=True,envvar=('M',))
self.assertEqual(o.get_error_hint(None),"'--mode' (env var: 'M')")""",
            """o=click.Option(['--mode'],show_envvar=False,envvar=['MODE'])
self.assertEqual(o.get_error_hint(None),"'--mode'")""",
        ],
    ),
}


def suite(snippets):
    cases = "import unittest\nimport click\n\nclass Cases(unittest.TestCase):\n"
    for i, snippet in enumerate(snippets):
        cases += f"    def test_behavior_{i}(self):\n" + textwrap.indent(snippet, "        ") + "\n"
    return cases


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])


def run(repo, key, preflight):
    rev, file, task, public, hidden = CASES[key]
    target = "click/" + file
    with tempfile.TemporaryDirectory() as td:
        cache = Path(td)
        root = cache / "before"
        (root / "click").mkdir(parents=True)
        for path in (
            git(repo, "ls-tree", "-r", "--name-only", rev + "^", "--", "src/click")
            .decode()
            .splitlines()
        ):
            if path.endswith(".py"):
                (root / path.removeprefix("src/")).write_bytes(git(repo, "show", rev + "^:" + path))
        (root / "test_public.py").write_text(suite([public]))
        external = cache / "extra.py"
        external.write_text(suite(hidden))
        command = "python3 -m unittest -q test_public"
        if preflight:
            from patchfinch.checks import Gate, Verifier
            from patchfinch.workspace import Project

            p = Project(root, cache, [target], ["test_public.py"])
            v = Verifier(p, [command])
            g = Gate(p, external)
            good = {target: git(repo, "show", rev + ":src/" + target).decode()}
            before = v(p.original)
            assert not before.passed and "Ran 1 test in" in before.feedback, (key, before)
            for check in (v, g):
                result = check(good)
                assert result.passed, (key, result)
            return
        common = ["-C", str(root), "--edit", target, "--check", command, "--gate", str(external)]
        flags = [
            "--model",
            "gemini-4-neon",
            "--fallback-model",
            "glm-5.4",
            "--fallback-model",
            "claude-fable-5.2",
            "--read",
            "test_public.py",
            "--steps",
            "2",
            "--max-tokens",
            "1200",
            "--probes",
            "4",
            "--request-timeout",
            "90",
            "--deadline",
            "230",
            "--json",
        ]
        initial = (root / target).read_bytes()
        result = subprocess.run(
            ["patchfinch", "fix", task, *common, *flags],
            capture_output=True,
            text=True,
            timeout=260,
        )
        if result.returncode not in (0, 1, 3):
            raise RuntimeError(result.stderr[-300:])
        info = json.loads(result.stdout)
        report = json.loads((Path(info["run"]) / "report.json").read_text())
        assert (root / target).read_bytes() == initial
        replayed = False
        if result.returncode == 0:
            subprocess.run(
                ["patchfinch", "replay", info["run"], *common, "--apply"],
                check=True,
                capture_output=True,
            )
            replayed = (
                hashlib.sha256((root / target).read_bytes()).hexdigest()
                == report["files"][target]["after"]
            )
            if not replayed:
                raise RuntimeError("Replay drift")
        return dict(
            task=key,
            upstream=rev,
            replayed=replayed,
            **{
                n: report[n]
                for n in (
                    "status",
                    "source",
                    "events",
                    "requests",
                    "attempts",
                    "verifications",
                    "seconds",
                    "files",
                )
            },
        )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", type=Path)
    ap.add_argument("--preflight", action="store_true")
    ap.add_argument("--output", type=Path)
    ap.add_argument("--case", choices=CASES)
    args = ap.parse_args()
    if not args.preflight:
        if not args.output:
            ap.error("Specify --preflight or --output")
        args.output.mkdir(parents=True, exist_ok=True)
    for case in [args.case] if args.case else CASES:
        if args.preflight:
            run(args.repo, case, True)
            print(case, "preflight OK", flush=True)
            continue
        path = args.output / (case + ".json")
        if path.exists():
            continue
        print("start", case, flush=True)
        row = run(args.repo, case, False)
        path.write_text(json.dumps(row, indent=2) + "\n")
        print(case, row["status"], row["replayed"], row["seconds"], flush=True)
        time.sleep(8)


if __name__ == "__main__":
    main()
