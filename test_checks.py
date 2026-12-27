from test_evalpreflight import Sandbox
from pathlib import Path
import subprocess
from unittest.mock import patch
import preflight_checks


class Checks(Sandbox):
    def write(self, path, text):
        (self.root / path).write_text(text)

    def test_submission(self):
        self.write("sample", "id,v\n01,0\n02,0\n")
        self.write("p", "id,v\n02,nan\n01,1.1\n")
        r = self.check(1, "submission", "sample", "p", "--kind", "probability")
        self.assertEqual(set(r["issues"]), {"invalid_number", "key_order", "outside_probability_range"})
        self.write("p", "id,v\n01,cat\n02,dog\n")
        self.check(0, "submission", "sample", "p", "--kind", "label")

    def test_composite(self):
        self.write("s", "id,k,v\na,a,1\na,b,2\n")
        self.check(2, "submission", "s", "s")
        self.check(0, "submission", "s", "s", "--key", "id", "--key", "k")

    def test_permutation(self):
        self.write("s", "id,k,v\na,1,0\na,2,0\n")
        self.write("p", "id,k,v\na,2,1\na,1,2\n")
        args = ("submission", "s", "p", "--key", "id", "--key", "k")
        self.assertIn("key_order", self.check(1, *args)["issues"])
        self.check(0, *args, "--unordered")

    def test_unordered_validation(self):
        self.write("s", "id,v\n01,0\n02,0\n")
        for text, issue in [("01,1\n01,2", "duplicate_key"), ("02,0\n1,0", "unexpected_key"),
                            ("02,nan\n01,1", "invalid_number"), ("01,1", "missing_key"),
                            ("02,1\n01,2\n03,0", "extra_row")]:
            self.write("p", "id,v\n" + text)
            self.assertIn(issue, self.check(1, "submission", "s", "p", "--unordered")["issues"])

    def test_missing(self):
        self.write("s", "id,v\na,1\nb,2\n")
        self.write("p", "id,v\na,\n")
        self.assertEqual(set(self.check(1, "submission", "s", "p")["issues"]),
                         {"blank_prediction", "missing_row"})

    def test_review(self):
        self.write("code", "import nonexistent\nx=pd.concat([train,test])\nm.fit(x)\ntest.mean()")
        r = self.check(1, "review", "code")
        self.assertEqual(r["issues"]["fit_references_holdout"], [3])
        self.assertEqual(r["summary"]["review_sites"], 3)
        self.write("code", "m.fit(train)\nm.transform(test)")
        self.check(0, "review", "code")

    def test_report(self):
        preflight_checks.dashboard(self.root / "out", "review",
                                   {"summary": {}, "issues": {"problem": "</details><script>"}})
        self.assertNotIn("<script>", (self.root / "out").read_text())
        self.write("src", "test.mean()")
        self.check(2, "review", "src", "--html", "out")
        self.check(1, "review", "src", "--html", "new.html")
        self.assertIn("holdout_statistics", (self.root / "new.html").read_text())

    def test_guard(self):
        self.check(2, "run", "a", "b")
        self.check(2, "run", "a", "b", "--trusted", "--image", "unversioned")

    def test_real_run(self):
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=self.root)
        git("init", "-q")
        self.write("value", "0\n")
        git("add", "value")
        git("-c", "user.name=demo", "-c", "user.email=test@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "-qm", "base")
        self.write("value", "1\n")
        (self.root / "s").write_bytes(git("diff"))
        self.write("test.sh", 'test ! -e marker || exit 5\ntouch marker\n[ "$1" = base ] || grep -q 1 value\n')
        git("add", "test.sh")
        (self.root / "t").write_bytes(git("diff", "--cached"))
        import os
        if os.getenv("EVAL_TEST_IMAGE"):
            self.check(0, "run", "t", "s", "--trusted", "--image", os.environ["EVAL_TEST_IMAGE"])
        result = self.check(0, "run", "t", "s", "--trusted")
        self.assertEqual(result["summary"]["before_new"], 1)
        self.check(1, "run", "t", "s", "--trusted", "--failure", "3")
        self.assertFalse((self.root / "marker").exists())

    def test_docker_command(self):
        import argparse
        args = argparse.Namespace(trusted=True, timeout=5, failure=1, repo=self.root,
                                  image="demo@sha256:" + "a"*64, base="HEAD", verbose=False,
                                  tests=Path("t"), solution=Path("s"))
        calls = []

        def fake(cmd, **kw):
            if cmd[:2] == ["docker", "run"]:
                calls.append(cmd)
            return subprocess.CompletedProcess(cmd, int(len(calls) == 2 and cmd[0] == "docker"),
                                               b"abc", b"")
        with patch("preflight_checks.subprocess.run", side_effect=fake):
            self.assertFalse(preflight_checks.run_check(args)["issues"])
        self.assertEqual(len(calls), 4)
        for cmd in calls:
            self.assertIn("--network=none", cmd)
            self.assertIn("--pull=never", cmd)
