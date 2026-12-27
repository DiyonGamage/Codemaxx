import tempfile
import unittest
from pathlib import Path

from patchfinch.locate import evidence, rank, suggest, terms
from patchfinch.workspace import FinchError


class LocateTests(unittest.TestCase):
    def test_identifier_forms(self):
        self.assertTrue(
            {"http", "client", "read", "timeout", "read_timeout"}
            <= set(terms("HTTPClient read_timeout"))
        )

    def test_definition_over_mentions(self):
        query = set(terms("Parcel charges"))
        docs = [
            evidence("use.py", "Parcel()\n" * 100, query),
            evidence("quote.py", "x = 1\n\nclass Parcel:\n    pass", query),
        ]
        result = rank(docs)
        self.assertEqual((result[0]["path"], result[0]["line"]), ("quote.py", 3))

    def test_private_files_and_binary(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "secrets.py").write_text("class Parcel: pass")
            (root / "sensitive.py").write_text("password='xyzabcdefgi'\nclass Parcel: pass")
            (root / "binary.py").write_bytes(b"\x00Parcel")
            (root / "parcel.js").write_text("const a=42")
            (root / "unrelated.py").write_text("raise Exception")
            result = suggest(root, "find Parcel")
            self.assertEqual(result["indexed"], 2)
            self.assertEqual(result["skipped"], 2)
            self.assertEqual([r["path"] for r in result["matches"]], ["parcel.js"])

    def test_empty_task_and_tie_order(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for name in ["z.py", "a.py"]:
                (root / name).write_text("parcel()")
            self.assertEqual(suggest(root, "Parcel", 1)["matches"][0]["path"], "a.py")
            with self.assertRaises(FinchError):
                suggest(root, "...")
