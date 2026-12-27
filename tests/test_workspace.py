import os
import shutil
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from patchfinch.engine import Result
from patchfinch.receipt import replay, save
from patchfinch.workspace import FinchError, Project, clean, relative, replace_file


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.tmp / "project"
        self.root.mkdir()
        self.src = self.root / "price.py"
        self.src.write_bytes(b"price = 0\n")
        self.p = Project(self.root, self.tmp, ["price.py"])
        self.state = {"price.py": "price = 1\n"}

    def test_links_and_paths(self):
        for s in [
            "./foo",
            "../out",
            "/abs",
            "C:/root",
            "a:b",
            "CON.txt",
            "foo./x",
            "nested//p",
            ".git/HEAD",
            "dir/../p",
            "bad\rname",
            "p\\x",
            ".env",
            ".env.prod",
            "src/.ssh/id",
            "a.key",
        ]:
            with self.subTest(path=s), self.assertRaises(FinchError):
                relative(s)
        self.assertEqual(relative("src/port costs.py"), "src/port costs.py")

    def test_private_paths_not_copied(self):
        (self.root / ".env").write_text("key")
        (self.root / ".git").mkdir()
        (self.root / ".git/config").write_text("key")
        project = Project(self.root, self.tmp / "fresh", ["price.py"])
        self.assertEqual([p.name for p in project.base.iterdir()], ["price.py"])

    def test_scope_refused(self):
        with self.assertRaises(FinchError):
            self.p.install({"other.py": "pass"})
        self.assertFalse((self.root / "other.py").exists())

    def test_empty_and_duplicate(self):
        for args in [[], ["price.py", "price.py"]]:
            with self.assertRaises(FinchError):
                Project(self.root, self.tmp / "temp", args)

    def test_root_unchanged_on_failed_install(self):
        (self.root / "config").write_text("changed")
        with self.assertRaisesRegex(FinchError, "changed"):
            self.p.install(self.state)
        self.assertEqual(self.src.read_text(), "price = 0\n")

    def test_create_and_install(self):
        project = Project(self.root, self.tmp / "new", ["price.py"], create=["sub.py"])
        project.install({**self.state, "sub.py": "x = 2\n"})
        self.assertEqual((self.root / "sub.py").read_text(), "x = 2\n")
        self.assertEqual(self.src.read_text(), "price = 1\n")

    def test_rollback(self):
        project = Project(self.root, self.tmp / "new", ["price.py"], create=["sub.py"])

        def fail_second(path, *args, **kwargs):
            if path.name == "sub.py":
                raise OSError
            replace_file(path, *args, **kwargs)

        with (
            patch("patchfinch.workspace.replace_file", side_effect=fail_second),
            self.assertRaises(OSError),
        ):
            project.install({**self.state, "sub.py": "x = 2\n"})
        self.assertEqual(self.src.read_bytes(), b"price = 0\n")

    def test_existing_new_file(self):
        with self.assertRaises(FinchError):
            Project(self.root, self.tmp / "new", [], create=["price.py"])

    def test_bom_crlf_and_mode(self):
        self.src.write_bytes(b"\xef\xbb\xbfprice = 0\r\n")
        self.src.chmod(0o755)
        p = Project(self.root, self.tmp / "dos", ["price.py"])
        self.assertEqual(p.original["price.py"], "price = 0\n")
        p.install(self.state)
        self.assertEqual(self.src.read_bytes(), b"\xef\xbb\xbfprice = 1\r\n")
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(self.src.stat().st_mode), 0o755)

    def test_binary_and_mixed(self):
        for i, x in enumerate([b"hi\x00bye", b"x\r\ny\n"]):
            self.src.write_bytes(x)
            with self.assertRaises(FinchError):
                Project(self.root, self.tmp / str(i), ["price.py"])

    def test_secret_not_shared(self):
        with patch.dict(os.environ, OPENAI_API_KEY="internal-unit-test-value"):
            self.src.write_text("price='internal-unit-test-value'")
            with self.assertRaisesRegex(FinchError, "secret"):
                Project(self.root, self.tmp / "bad", ["price.py"])
            self.assertNotIn("internal-unit-test-value", clean(self.src.read_text()))

    @unittest.skipUnless(os.name == "posix", "requires POSIX links")
    def test_symlink_and_hardlink(self):
        link = self.root / "link"
        link.symlink_to(self.src)
        with self.assertRaises(FinchError):
            Project(self.root, self.tmp / "linked", ["link"])
        link.unlink()
        os.link(self.src, link)
        with self.assertRaises(FinchError):
            Project(self.root, self.tmp / "hardlinked", ["price.py"])

    @unittest.skipUnless(os.name == "posix", "requires POSIX links")
    def test_symlink_at_application(self):
        target = self.tmp / "external"
        target.write_bytes(self.src.read_bytes())
        self.src.unlink()
        self.src.symlink_to(target)
        with self.assertRaises(FinchError):
            self.p.install(self.state)
        self.assertEqual(target.read_text(), "price = 0\n")

    def receipt(self):
        result = Result("verified", self.state, [], "test", 1.5, 1, 3, 0, "model")
        return save(self.p, result, ["ignored"], model="tiny", requests=[])

    def test_receipt_scope(self):
        with self.assertRaises(FinchError):
            replay(self.root, self.receipt(), self.tmp / "c", [], ["unrelated.py"], ["true"])

    def test_tampered(self):
        report = self.receipt()
        (report / "candidate.patch").write_text("!!!")
        with self.assertRaisesRegex(FinchError, "invalid"):
            replay(self.root, report, self.tmp / "c", ["price.py"], [], ["true"])

    @unittest.skipUnless(shutil.which("git"), "git needed")
    def test_replay_does_not_execute_embedded_command(self):
        import sys

        cmd = f'"{Path(sys.executable).as_posix()}" -c "import price; assert price.price==1"'
        r = self.receipt()
        replay(self.root, r, self.tmp / "c", ["price.py"], [], [cmd], trust=True)
        self.assertEqual(self.src.read_text(), "price = 0\n")
        replay(self.root, r, self.tmp / "c2", ["price.py"], [], [cmd], trust=True, apply=True)
        self.assertEqual(self.src.read_text(), "price = 1\n")

    @unittest.skipUnless(shutil.which("git"), "Git required")
    def test_recover_interrupted_work(self):
        from patchfinch.receipt import load_candidate

        result = Result("timeout", self.state, [], "test", 1.5, 1, 3, 0, "model")
        folder = save(self.p, result, ["ignored"], model="tiny", requests=[])
        self.assertEqual(load_candidate(self.p, folder, resume=True), self.state)
        with self.assertRaisesRegex(FinchError, "unfinished"):
            load_candidate(self.p, self.receipt(), resume=True)
        self.src.write_text("value = 2")
        changed = Project(self.root, self.tmp / "fresh", ["price.py"])
        with self.assertRaisesRegex(FinchError, "differs"):
            load_candidate(changed, folder, resume=True)

    @unittest.skipUnless(shutil.which("git"), "Git required")
    def test_recover_new_file_and_unterminated_lines(self):
        from patchfinch.receipt import load_candidate

        self.src.write_bytes(b"value = 3")
        name = "tax tables.py"
        p = Project(self.root, self.tmp / "multi", ["price.py"], create=[name])
        state = {"price.py": "value = 4", name: "rate = 0.01\n"}
        result = Result("exhausted", state, [], "test", 1, 2, 3, 0, "model")
        folder = save(p, result, ["ignored"], model="tiny", requests=[])
        self.assertEqual(load_candidate(p, folder, resume=True), state)

    def test_create_in_existing_empty_directory(self):
        parent = self.root / "lib" / "src"
        parent.mkdir(parents=True)
        name = "lib/src/new.py"
        project = Project(self.root, self.tmp / "new-dir", [], create=[name])
        state = {name: "answer = 42\n"}
        work = self.tmp / "work"
        project.stage(state, work)
        self.assertEqual((work / name).read_bytes(), b"answer = 42\n")
        self.assertFalse((self.root / name).exists())
        project.install(state)
        self.assertEqual((self.root / name).read_bytes(), b"answer = 42\n")

    def test_deleted_create_parent_fails_closed(self):
        parent = self.root / "empty"
        parent.mkdir()
        name = "empty/new.py"
        project = Project(self.root, self.tmp / "empty-parent", [], create=[name])
        parent.rmdir()
        with self.assertRaises(FinchError):
            project.install({name: "answer = 42\n"})
        self.assertFalse(parent.exists())
