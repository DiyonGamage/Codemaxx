import itertools
import time
import unittest

from patchfinch.checks import Verdict
from patchfinch.client import TransportError
from patchfinch.context import Edit, materialize
from patchfinch.engine import Options, Search, merge, split

START = {"x.py": "a = 0\n\nb = 0\n"}


def fence(source, label="R1"):
    return f"```{label}\n{source}\n```"


def check(*ids):
    return Verdict(frozenset(ids), ",".join(ids), (int(bool(ids)),))


def independent(state):
    return check(*(s for s in ("a", "b") if f"{s} = 1" not in state["x.py"]))


def replies(*values):
    iterator = iter(values)
    return lambda s, u, d: next(iterator)


class SearchTests(unittest.TestCase):
    def solve(self, model, verify=independent, steps=2, probes=8, base=START):
        return Search(
            base, {}, "Repair a and b", model, verify, options=Options(steps=steps, probes=probes)
        ).run()

    def test_broken_together_good_in_parts(self):
        model = replies(fence("a = 1\n\nb = -1"), fence("a = 0\n\nb = 1"))
        result = self.solve(model)
        self.assertTrue(result.passed)
        self.assertEqual(result.source, "combine")
        self.assertEqual(result.state, {"x.py": "a = 1\n\nb = 1\n"})
        self.assertEqual(result.attempts, 2)
        self.assertEqual(result.checks, 7)
        self.assertEqual(result.events[-1]["kind"], "confirm")
        self.assertEqual(result.events[-1]["state"], result.events[-2]["state"])

    def test_probes_disabled(self):
        model = replies(fence("a = 1\n\nb = -1"), fence("a = 0\n\nb = 1"))
        result = self.solve(model, probes=0)
        self.assertEqual(result.status, "exhausted")
        self.assertEqual(result.checks, 3)
        self.assertEqual(result.probes, 0)

    def test_coupled_changes_need_both(self):
        base = {"a.txt": "old\n", "b.txt": "old\n"}

        def verify(st):
            if st["a.txt"] != st["b.txt"]:
                return check("integration", "behavior")
            return check() if st["a.txt"] == "new\n" else check("behavior")

        result = self.solve(replies(fence("new"), fence("new", "R2")), verify, base=base)
        self.assertTrue(result.passed)
        self.assertEqual(result.source, "combine")
        self.assertEqual(result.state, dict.fromkeys(base, "new\n"))

    def test_incompatible_donors_never_forge_a_pass(self):
        def verify(st):
            a = "a = 1" in st["x.py"]
            b = "b = 1" in st["x.py"]
            if a and b:
                return check("interaction")
            if a:
                return check("b")
            if b:
                return check("a")
            return check("a", "b")

        result = self.solve(replies(fence("a = 1\n\nb = 0"), fence("a = 0\n\nb = 1")), verify)
        self.assertFalse(result.passed)
        self.assertIn("combine", [x.get("kind") for x in result.events])
        self.assertNotIn("interaction", verify(result.state).failed)

    def test_isolate_drops_new_regression(self):
        base = {"a.txt": "old\n", "b.txt": "good\n"}

        def verify(st):
            return check(*[k for k, v in st.items() if v != "good\n"])

        result = self.solve(
            replies(fence("good") + "\n" + fence("bad", "R2")), verify, steps=1, base=base
        )
        self.assertTrue(result.passed)
        self.assertEqual(result.source, "isolate")
        self.assertEqual(result.state["b.txt"], "good\n")

    def test_probe_ceiling(self):
        result = self.solve(replies(fence("a = 1\n\nb = -1")), steps=1, probes=1)
        self.assertEqual(result.checks, 3)
        self.assertEqual(result.probes, 1)
        self.assertFalse(result.passed)

    def test_fresh_check_must_agree(self):
        counts = iter([check("a"), check(), check("flaky")])
        result = self.solve(replies(fence("a = 1\n\nb = 0")), lambda _: next(counts), steps=1)
        self.assertFalse(result.passed)
        self.assertIn({"event": "unstable", "state": result.events[-1]["state"]}, result.events)

    def test_green_baseline_still_requires_a_change(self):
        result = self.solve(replies(fence(START["x.py"].rstrip())), lambda _: check(), steps=1)
        self.assertFalse(result.passed)
        self.assertEqual(result.checks, 1)

    def test_retry_bad_format_and_syntax(self):
        calls = []
        answers = iter(["No change", fence("a = ("), fence("a = 1\n\nb = 1")])

        def scripted(system, user, deadline):
            calls.append(user)
            return next(answers)

        result = self.solve(scripted, steps=3)
        self.assertTrue(result.passed)
        self.assertIn("fence", calls[1].lower())
        self.assertIn("Syntax failure", calls[2])
        self.assertEqual(result.checks, 3)

    def test_duplicate_does_not_execute_again(self):
        result = self.solve(replies(fence("a = 1\n\nb = 0"), fence(START["x.py"].rstrip())))
        self.assertEqual(result.checks, 2)
        self.assertIn("duplicate", [e["event"] for e in result.events])

    def test_provider_failure(self):
        def no_service(*args):
            raise TransportError("service busy")

        self.assertEqual(self.solve(no_service).status, "unavailable")

    def test_deadline(self):
        result = Search(
            START, {}, "repair", replies(), independent, deadline=time.monotonic() - 1
        ).run()
        self.assertEqual((result.status, result.checks), ("timeout", 0))

    def test_round_trip_changes(self):
        variants = ["a\n", "a\nb", "a\nb\nc\n", "", "x\nb\n", "a\na\n", "a\n\nb\n", "λ\r\n"]
        for a, b in itertools.product(variants, repeat=2):
            x, y = {"x": a}, {"x": b}
            self.assertEqual(materialize(x, split(x, y)), y)

    def test_merge_rejects_same_slot_and_overlaps(self):
        def change(i, j, content):
            return Edit("a", "", i, j, content)

        a = change(2, 4, "a")
        for b in (change(2, 4, "b"), change(1, 3, "b"), change(3, 5, "b"), change(2, 2, "x")):
            self.assertIsNone(merge([a], [b]))
        self.assertEqual(merge([a], [a]), (a,))

    def test_turn_priorities(self):
        calls = []
        answers = iter([fence("a = 1\n\nb = 0"), fence("a = 1\n\nb = 1")])

        def model(system, user, deadline):
            calls.append(user)
            return next(answers)

        result = Search(
            START,
            {},
            "Fix a and b",
            model,
            independent,
            options=Options(steps=2, parts=("start with a", "finish b")),
        ).run()
        self.assertTrue(result.passed)
        self.assertIn("start with a", calls[0])
        self.assertIn("finish b", calls[1])
        self.assertIn("a = 1", calls[1])


class FileTurnTests(unittest.TestCase):
    def test_merged_across_files(self):
        seen = []
        answer = iter([fence("after"), fence("after")])

        def fake(system, user, deadline):
            seen.append(user)
            return next(answer)

        def verify(st):
            if st["a.txt"] != st["b.txt"]:
                return check("incompatible")
            return check() if st["a.txt"] == "after\n" else check("not done")

        result = Search(
            dict.fromkeys(["a.txt", "b.txt"], "before\n"),
            {},
            "complete the change",
            fake,
            verify,
            options=Options(steps=2, by_file=True),
        ).run()
        self.assertTrue(result.passed)
        self.assertEqual(result.source, "combine")
        self.assertIn("R1 | a.txt", seen[0])
        self.assertIn("Read only: b.txt", seen[0])
        self.assertIn("R1 | b.txt", seen[1])
        self.assertIn("Read only: a.txt", seen[1])

    def test_show_current_best_sibling(self):
        seen = []

        def fake(system, user, deadline):
            seen.append(user)
            return fence("new")

        result = Search(
            dict.fromkeys(["a.txt", "b.txt"], "old\n"),
            {},
            "replace both",
            fake,
            lambda st: check(*(k for k, v in st.items() if v != "new\n")),
            options=Options(steps=2, by_file=True),
        ).run()
        self.assertTrue(result.passed)
        self.assertIn("Read only: a.txt\nnew", seen[1])

    def test_insufficient_turns(self):
        from patchfinch.workspace import FinchError

        with self.assertRaisesRegex(FinchError, "turn per editable file"):
            Search(
                {"a": "", "b": ""}, {}, "task", None, None, options=Options(by_file=True, steps=1)
            ).run()


class ResumeTests(unittest.TestCase):
    def test_recheck_then_continue(self):
        partial = {"x.py": "a = 1\n\nb = 0\n"}
        calls = []

        def fake(s, u, d):
            calls.append(u)
            return fence("a = 1\n\nb = 1")

        search = Search(START, {}, "repair", fake, independent, options=Options(steps=1))
        result = search.run(resume=partial)
        self.assertTrue(result.passed)
        self.assertEqual(result.checks, 4)
        self.assertEqual(result.events[1]["kind"], "resume")
        self.assertIn("a = 1", calls[0])

    def test_already_passes(self):
        search = Search(START, {}, "repair", None, independent)
        result = search.run(resume={"x.py": "a = 1\n\nb = 1\n"})
        self.assertTrue(result.passed)
        self.assertEqual((result.source, result.checks, result.attempts), ("resume", 3, 0))


class DiagnosticTests(unittest.TestCase):
    def test_rejected_line_reaches_only_the_next_prompt(self):
        import sys

        prompts = []
        answers = iter([fence("bad_expression = (1 + )"), fence("a = 1\n\nb = 1")])

        def fake(s, u, d):
            prompts.append(u)
            return next(answers)

        result = Search(START, {}, "repair", fake, independent, options=Options(steps=2)).run()
        self.assertTrue(result.passed)
        self.assertIn("bad_expression", prompts[1])
        self.assertIn("column", prompts[1])
        self.assertIn(f"Python {sys.version_info.major}.{sys.version_info.minor}", prompts[1])
        self.assertNotIn("bad_expression", str(result.events))

    def test_clip_long_and_sensitive_diagnostic(self):
        import os
        from unittest.mock import patch

        from patchfinch.engine import syntax

        with patch.dict(os.environ, OPENAI_API_KEY="private-value-for-test"):
            hint = syntax(START, {"x.py": "broken = ) # private-value-for-test" + "!" * 1500})
        self.assertNotIn("private-value-for-test", hint)
        self.assertLess(len(hint), 500)
