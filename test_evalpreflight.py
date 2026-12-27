import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().with_name("evalpreflight.py")


class Sandbox(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def check(self, status, *args):
        p = subprocess.run([sys.executable, str(CLI), *args, "--json"],
                           cwd=self.root, capture_output=True, text=True)
        self.assertEqual(status, p.returncode, p.stdout + p.stderr)
        return json.loads(p.stderr if status == 2 else p.stdout)


class Manifest(Sandbox):
    def audit(self, status, rows):
        (self.root / "data.csv").write_text("id,split,g,f\n" + rows)
        return self.check(status, "splits", "data.csv", "--group", "g", "--fold", "f")

    def test_clean(self):
        self.assertFalse(self.audit(0, "01,train,a,0\n1,train,b,1\n2,test,c,")["issues"])

    def test_leaks_and_privacy(self):
        report = self.audit(1, "1,train,private,0\n2,train,private,1\n1,test,private,")
        self.assertEqual(set(report["issues"]), {"group_across_folds", "id_across_splits",
                                                 "group_across_splits"})
        self.assertNotIn("private", str(report))
        self.assertEqual(report["issues"]["id_across_splits"]["examples"], [[2, 4]])

    def test_incomplete_cv(self):
        report = self.audit(1, "1,train,a,\n1,train,a,1\n2,test,b,2")
        self.assertEqual(set(report["issues"]), {"duplicate_id", "missing_train_fold",
                                                 "test_in_cv", "too_few_folds"})

    def test_invalid(self):
        for bad in ("1,val,a,1", "1,train,a", "1,train,,1", ",train,a,1"):
            self.audit(2, bad)

    def test_empty(self):
        self.assertIn("missing_test", self.audit(1, "")["issues"])


class Patches(Sandbox):
    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root)

    def setUp(self):
        super().setUp()
        self.git("init", "-q")
        for name in ("test file", "source"):
            (self.root / name).write_text("original\n")
        self.git("add", ".")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")
        for name, patch in (("test file", "t"), ("source", "s")):
            path = self.root / name
            path.write_text("updated\n")
            (self.root / patch).write_bytes(self.git("diff", "--", name))
            path.write_text("original\n")

    def test_preserves_dirty_tree_and_index(self):
        path = self.root / "source"
        path.write_text("staged")
        self.git("add", "source")
        path.write_text("unstaged")
        before = (self.root / ".git/index").read_bytes()
        blobs = self.git("count-objects", "-v")
        self.check(0, "patches", "t", "s")
        self.assertEqual(before, (self.root / ".git/index").read_bytes())
        self.assertEqual(path.read_text(), "unstaged")
        self.assertEqual(blobs, self.git("count-objects", "-v"))

    def test_overlap(self):
        result = self.check(1, "patches", "t", "t")
        self.assertEqual(result["issues"]["shared_paths"], ["test file"])
        self.assertIn("solution_then_tests", result["issues"])

    def test_dependency(self):
        (self.root / "test file").write_text("updated\n")
        self.git("add", "test file")
        (self.root / "test file").write_text("third\n")
        (self.root / "s").write_bytes(self.git("diff", "--", "test file"))
        self.assertEqual(set(self.check(1, "patches", "t", "s")["issues"]), {"solution"})

    def test_bad_base(self):
        self.check(2, "patches", "t", "s", "--base", "missing")


if __name__ == "__main__":
    unittest.main()
