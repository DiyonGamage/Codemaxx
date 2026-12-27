"""A gate is staged only after the last provider request and cannot authorize edits."""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from patchfinch.checks import Gate
from patchfinch.cli import main
from patchfinch.workspace import FinchError, Project

SUITE = """import unittest
import price

class Cases(unittest.TestCase):
    def test_reserved(self):
        self.assertEqual(price.value, 2, "private-diagnostic")
"""


class GateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.tmp / "app"
        self.root.mkdir()
        self.src = self.root / "price.py"
        self.src.write_bytes(b"value = 0\n")
        self.suite = self.tmp / "external.py"
        self.suite.write_text(SUITE)
        self.enterContext(
            patch.dict(
                os.environ,
                OPENAI_API_KEY="private-unit-token",
                OPENAI_MODEL="unit",
                OPENAI_BASE_URL="https://example.invalid/v1",
            )
        )
        self.opts = [
            "-C",
            str(self.root),
            "--edit",
            "price.py",
            "--trust-check",
            "--check",
            f'"{Path(sys.executable).as_posix()}" -c "import price, pathlib; assert not pathlib.Path(\'_patchfinch_gate.py\').exists(); assert price.value > 0"',
        ]
        self.flag = ["--gate", str(self.suite)]

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def proposal(self, value, apply=False):
        seen = []

        def fake(client, system, user, deadline):
            seen.append(system + user)
            return f"```R1\nvalue = {value}\n```"

        argv = ["fix", "Make value positive", "--json", *self.opts, *self.flag]
        if apply:
            argv.append("--apply")
        with patch("patchfinch.client.Client.__call__", fake):
            code, out, err = self.run_cli(argv)
        self.assertIn(code, [0, 1], err)
        info = json.loads(out)
        raw = (Path(info["run"]) / "report.json").read_text()
        self.assertEqual(len(seen), 1)
        for text in (seen[0], err, out, raw):
            self.assertNotIn("private-diagnostic", text)
            self.assertNotIn("test_reserved", text)
            self.assertNotIn("external.py", text)
        return code, info, json.loads(raw)

    def test_rejection_never_installs_or_prompts_again(self):
        code, info, report = self.proposal(1, apply=True)
        self.assertEqual((code, info["status"], info["applied"]), (1, "rejected", False))
        self.assertEqual(report["events"][-1]["kind"], "gate")
        self.assertEqual(self.src.read_bytes(), b"value = 0\n")

    @unittest.skipUnless(shutil.which("git"), "Git required")
    def test_replay_requires_gate_and_runs_it_again(self):
        code, info, report = self.proposal(2)
        self.assertEqual((code, info["status"], info["checks"]), (0, "verified", 6))
        self.assertEqual(report["events"][-1]["kind"], "gate-confirm")
        argv = ["replay", info["run"], *self.opts, "--apply"]
        self.assertEqual(self.run_cli(argv)[0], 2)
        self.suite.write_text(SUITE + "\n")
        self.assertEqual(self.run_cli(argv + self.flag)[0], 2)
        self.assertEqual(self.src.read_bytes(), b"value = 0\n")
        self.suite.write_text(SUITE)
        self.assertEqual(self.run_cli(argv + self.flag)[0], 0)
        self.assertEqual(self.src.read_bytes(), b"value = 2\n")

    def test_external_only(self):
        p = Project(self.root, self.tmp, ["price.py"])
        with self.assertRaisesRegex(FinchError, "outside"):
            Gate(p, self.src)
        f = self.tmp / "invalid.txt"
        f.write_text("pass")
        with self.assertRaisesRegex(FinchError, "unittest"):
            Gate(p, f)

    def test_gate_requires_counts(self):
        p = Project(self.root, self.tmp, ["price.py"])
        with patch("patchfinch.checks.execute", return_value=(0, "")):
            self.assertFalse(Gate(p, self.suite)(p.original).passed)

    @unittest.skipUnless(
        shutil.which("node") and os.environ.get("FINCH_SANDBOX_TESTS"), "Node and bubblewrap opt-in"
    )
    def test_isolated_node(self):
        p = Project(self.root, self.tmp, ["price.py"], create=["index.cjs"])
        f = self.tmp / "suite.cjs"
        f.write_text(
            "require('node:test')('ok',()=>require('node:assert').equal(require('./index.cjs'),2))"
        )
        gate = Gate(p, f)
        self.assertTrue(
            gate.evaluate(
                {"price.py": "value = 0\n", "index.cjs": "module.exports=2;"}, lambda *_: None
            )
        )
