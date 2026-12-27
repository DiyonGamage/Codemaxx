import unittest

from patchfinch.context import SYSTEM, BadReply, decode, materialize, prompt, select, window
from patchfinch.workspace import FinchError

EXAMPLE = '''class Example:
    @staticmethod
    def total(a, b):
        """Sum two prices."""
        return 0

    def unchanged(self):
        return 42
'''


class RegionTests(unittest.TestCase):
    def test_body_only_preserves_wrapper(self):
        state = {"price.py": EXAMPLE}
        slots, msg = prompt(
            state, {}, "Repair Example.total", mode="body", focus=("Example.total",)
        )
        self.assertIn("Sum two prices", msg)
        self.assertIn("return 0", msg)
        for code in ["return a + b", "    return a + b", "def total(a, b):\n    return a + b"]:
            edits = decode("```python\n" + code + "\n```", slots, state)
            self.assertEqual(
                materialize(state, edits)["price.py"], EXAMPLE.replace("return 0", "return a + b")
            )

    def test_edit_decorated_method(self):
        state = {"calc.py": EXAMPLE}
        slots = select(state, "total", "", 1024, mode="definition", focus=("Example.total",))
        out = materialize(
            state, decode("```R1\ndef total(a, b):\n    return a+b\n```", slots, state)
        )
        self.assertIn("    @staticmethod\n    def total(a, b):\n        return a+b", out["calc.py"])
        self.assertIn("return 42", out["calc.py"])

    def test_different_region_order(self):
        state = {"main.js": "a\n", "other.js": "b"}
        slots = select(state, "", "", 1000)
        result = decode("R2\n```js\nnew_b\n```\n```R1\nnew_a\n```", slots, state)
        self.assertEqual(materialize(state, result), {"main.js": "new_a\n", "other.js": "new_b"})

    def test_duplicate_unknown_or_unlabeled_regions(self):
        state = {"a.js": "old", "b.js": "old"}
        slots = select(state, "", "", 2500)
        a = "```R1\nnew\n```\n"
        for reply in (a + a, a + "```R9\nx\n```", "```js\nhello\n```", "ok"):
            with self.assertRaises(BadReply):
                decode(reply, slots, state)

    def test_incomplete_and_invalid_source(self):
        s = {"a.py": "pass\n"}
        slots = select(s, "", "", 500)
        for r in ("```R1\nx=1", "```R1\n\x00\n```", "This isn't a Python module!"):
            with self.assertRaises(BadReply):
                decode(r, slots, s)
        self.assertEqual(materialize(s, decode("x = 2", slots, s))["a.py"], "x = 2\n")

    def test_traceback_location(self):
        huge = "".join(f"def normal_{i}():\n    return {i}\n\n" for i in range(1000))
        state = {"src/lib.py": huge}
        slots, user = prompt(
            state,
            {"test.py": huge},
            "wrong output",
            'File "/work/src/lib.py", line 2483',
            context=2400,
        )
        self.assertEqual(slots["R1"].name, "normal_827")
        self.assertLessEqual(len(user) + len(SYSTEM), 2400)

    def test_window_bounds(self):
        src = "\n".join("coupon" if i == 295 else "x" * 20 for i in range(600))
        self.assertIn("coupon", window(src, "coupon", 512))
        self.assertLessEqual(len(window(src, "coupon", 512)), 512)

    def test_newfile(self):
        state = {"new.py": ""}
        slots = select(state, "", "", 700)
        self.assertEqual(
            materialize(state, decode("print(42)", slots, state))["new.py"], "print(42)\n"
        )

    def test_one_line_body_is_a_definition(self):
        s = {"fn.py": "def fn(): pass\n"}
        self.assertEqual(select(s, "", "", 900, mode="body")["R1"].kind, "definition")

    def test_missing_focus_and_excessive_context(self):
        for kwargs in (dict(focus=["not_here"]), dict(context=80)):
            with self.assertRaises(FinchError):
                prompt({"x.py": "pass"}, {}, "do it", **kwargs)


class RetrievalTests(unittest.TestCase):
    def test_calls_and_traceback(self):
        source = """def first(seq): return seq[0]
def last(seq): return seq[-1]

class Label:
    def __init__(self, value):
        self.value = value
    def __eq__(self, rhs):
        return False
    def __hash__(self):
        return 0
"""
        refs = {"demo.py": "assert hash(Label('a')) == hash(Label('b'))"}
        slots, _ = prompt(
            {"m.py": source},
            refs,
            "Repair Label equality and hashing",
            "Traceback (most recent call last):",
            mode="body",
        )
        names = {s.name for s in slots.values()}
        self.assertIn("Label.__hash__", names)
        self.assertIn("Label.__eq__", names)
        self.assertNotIn("last", names)
        self.assertNotIn("first", names)
