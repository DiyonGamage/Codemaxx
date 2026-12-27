"""A reproducible mixed-quality edit for trying the harness without a model."""

from __future__ import annotations

from .checks import Verifier
from .engine import Options, Search
from .workspace import Project

SOURCE = """def billable_kg(grams):
    return grams // 1000


def insurance(cents):
    return 0
"""
TESTS = """import unittest

from quote import billable_kg, insurance


class ParcelTests(unittest.TestCase):
    def test_kilo(self):
        self.assertEqual([billable_kg(n) for n in (0, 1, 1000, 1001)], [0, 1, 1, 2])

    def test_cover(self):
        self.assertEqual([insurance(n) for n in (0, 100, 3100)], [0, 2, 62])
"""


def demo(cache, trust=False):
    from .cli import progress

    root = cache / "parcel"
    root.mkdir()
    (root / "quote.py").write_text(SOURCE)
    (root / "test_quote.py").write_text(TESTS)
    project = Project(root, cache, ["quote.py"], ["test_quote.py"])
    replies = iter(
        [
            SOURCE.replace("grams //", "(grams + 999) //").replace(
                "return 0", "return cents // 100"
            ),
            SOURCE.replace("return 0", "return cents * 2 // 100"),
        ]
    )
    print("Scripted demo · two proposals, each with one correct fix and one bug", flush=True)

    def scripted(system, user, deadline):
        return "```R1\n" + next(replies) + "```"

    verify = Verifier(
        project, ["python3 -m unittest -q" if not trust else "python -m unittest -q"], trust=trust
    )
    result = Search(
        project.original,
        project.refs,
        "Fix the parcel fees",
        scripted,
        verify,
        options=Options(steps=2),
        progress=progress,
    ).run()
    print(project.diff(result.state))
    print(f"{result.status.upper()} · {result.source} · {result.checks} checks")
    return 0 if result.passed else 1
