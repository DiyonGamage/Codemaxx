import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from patchfinch.checks import Verifier, diagnostic, execute, failures, parse_check
from patchfinch.workspace import FinchError, Project


class CheckTests(unittest.TestCase):
    def test_failures(self):
        self.assertEqual(failures("Ran 0 tests in 0.0s", 0, 1), {"1:no-tests"})
        self.assertFalse(failures("Ran 1 test in 0.0s\nOK", 0, 1))
        self.assertEqual(
            failures("FAIL: a (t.C.a)\nERROR: b (t.D.b)", 1, 2), {"2:a (t.C.a)", "2:b (t.D.b)"}
        )
        self.assertEqual(
            failures("FAILED tests/x.py::test_one - assert 1", 1, 1), {"1:tests/x.py::test_one"}
        )
        self.assertEqual(failures("not ok 3 - bad", 1, 1), {"1:bad"})

    def test_check_command(self):
        self.assertEqual(parse_check('python "a b.py"'), ["python", "a b.py"])
        for cmd in ["", "python && true", "python | tee", '"python']:
            with self.assertRaises(FinchError):
                parse_check(cmd)

    def test_summary(self):
        out = "quiet\n" * 1000 + "AssertionError: expected 7\n" + "more\n" * 1000
        self.assertLessEqual(len(diagnostic(out, 500)), 500)
        self.assertIn("expected 7", diagnostic(out, 500))

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.tmp / "app"
        self.root.mkdir()

    def test_timeout(self):
        code, text = execute(
            self.root, [sys.executable, "-c", "import time; time.sleep(10)"], 0.15, True
        )
        self.assertEqual(code, 124)
        self.assertIn("timed out", text)

    def test_log_cap(self):
        code, text = execute(self.root, [sys.executable, "-c", "print('X'*999999)"], 10, True)
        self.assertEqual(code, 0)
        self.assertLess(len(text), 140000)

    def test_trusted_check_gets_clean_environment_and_fresh_files(self):
        (self.root / "source").write_text("s")
        (self.root / "v.py").write_text(
            "from pathlib import Path\nimport os\nassert 'OPENAI_API_KEY' not in os.environ\nassert not Path('dirty').exists()\nPath('dirty').touch()"
        )
        p = Project(self.root, self.tmp, ["source"])
        cmd = f'"{Path(sys.executable).as_posix()}" v.py'
        with patch.dict(os.environ, OPENAI_API_KEY="unit-credential"):
            result = Verifier(p, [cmd, cmd], trust=True)(p.original)
        self.assertTrue(result.passed)
        self.assertFalse((self.root / "dirty").exists())

    @unittest.skipUnless(
        shutil.which("bwrap") and os.environ.get("FINCH_SANDBOX_TESTS"), "bubblewrap opt-in"
    )
    def test_offline_mount(self):
        outside = self.tmp / "hidden"
        outside.write_text("not mounted")
        (self.root / "app.py").write_text(f"""
import os, pathlib, socket
assert not pathlib.Path({str(outside)!r}).exists()
assert 'OPENAI_API_KEY' not in os.environ
assert not os.access('/work',os.W_OK)
assert [i for _,i in socket.if_nameindex()]==['lo']
""")
        code, out = execute(self.root, ["python3", "app.py"], 8, False)
        self.assertEqual(code, 0, out)

    @patch("patchfinch.checks.shutil.which", return_value=None)
    def test_never_downgrade(self, _):
        with self.assertRaises(FinchError):
            execute(self.root, ["true"], 1, False)

    def test_zero_exit_but_fewer_tests(self):
        (self.root / "lib.py").write_text("x = 1")
        p = Project(self.root, self.tmp, ["lib.py"])
        v = Verifier(p, ["runner"])
        with patch(
            "patchfinch.checks.execute",
            side_effect=[
                (1, "Ran 7 tests in 0.1s"),
                (0, "Ran 2 tests in 0.1s"),
                (0, ""),
                (0, "Ran 7 tests in 0.1s"),
            ],
        ):
            self.assertFalse(v(p.original).passed)
            self.assertFalse(v({"lib.py": "x = 2"}).passed)
            self.assertFalse(v({"lib.py": "x = 3"}).passed)
            self.assertTrue(v({"lib.py": "x = 4"}).passed)

    @unittest.skipUnless(
        shutil.which("node") and os.environ.get("FINCH_SANDBOX_TESTS"), "Node and bubblewrap opt-in"
    )
    def test_node(self):
        code, out = execute(self.root, ["node", "-e", "console.log(2+2)"], 10, False)
        self.assertEqual((code, out.strip()), (0, "4"))

    def test_active_counts(self):
        from patchfinch.checks import test_count

        for text, expected in [
            ("Ran 5 tests in 0.02s\nFAILED (failures=1, skipped=2)", 3),
            ("Ran 1 test in 0.1s\nOK (skipped=1)", 0),
            ("# tests 6\n# todo 1\n# skipped 2\n", 3),
            ("ℹ tests 12\nℹ skipped 4\nℹ todo 0", 8),
            ("=== 1 failed, 3 passed, 1 skipped, 2 warnings in 0.10s ===", 4),
            ("2 skipped in 0.09s", 0),
            ("AssertionError: 8 passed", None),
        ]:
            with self.subTest(text=text):
                self.assertEqual(test_count(text), expected)

    def test_skipping_newly_missing_cases_is_not_a_pass(self):
        (self.root / "lib.py").write_text("v = 0")
        project = Project(self.root, self.tmp, ["lib.py"])
        verifier = Verifier(project, ["runner"])
        with patch(
            "patchfinch.checks.execute",
            side_effect=[
                (1, "Ran 3 tests in 0.1s\nFAILED (failures=1)"),
                (0, "Ran 3 tests in 0.1s\nOK (skipped=1)"),
                (0, "Ran 3 tests in 0.1s\nOK"),
            ],
        ):
            self.assertFalse(verifier(project.original).passed)
            self.assertFalse(verifier({"lib.py": "v = 1"}).passed)
            self.assertTrue(verifier({"lib.py": "v = 2"}).passed)
