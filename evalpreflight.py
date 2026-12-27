"""Offline preflight checks for code patches and ML evaluation splits."""
import argparse
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def splits(args):
    counts = {"rows": 0, "train": 0, "test": 0}
    issues = {}
    seen = {}
    groups = {}
    folds = set()
    columns = [c for c in (args.id, args.split, args.group, args.fold) if c]
    if len(set(columns)) != len(columns):
        raise ValueError("each role needs a different column")

    def flag(code, *lines):
        item = issues.setdefault(code, {"count": 0, "examples": []})
        item["count"] += 1
        if len(item["examples"]) < 3:
            item["examples"].append(lines)

    with args.csv.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        fields = reader.fieldnames or []
        if len(set(fields)) != len(fields) or not set(columns) <= set(fields):
            raise ValueError("duplicate headers or missing required columns: " + ", ".join(columns))
        for row in reader:
            line = reader.line_num
            if None in row or None in row.values():
                raise ValueError(f"wrong field count at line {line}")
            counts["rows"] += 1
            key = row[args.id].strip()
            part = row[args.split].strip()
            if not key or part not in ("train", "test"):
                raise ValueError(f"expected an ID and train/test split at line {line}")
            counts[part] += 1
            history = seen.setdefault(key, {})
            other = "train" if part == "test" else "test"
            if other in history:
                flag("id_across_splits", history[other], line)
            if part in history:
                flag("duplicate_id", history[part], line)
            history.setdefault(part, line)
            fold = row[args.fold].strip() if args.fold else ""
            if args.fold:
                if part == "train" and not fold:
                    flag("missing_train_fold", line)
                if part == "test" and fold:
                    flag("test_in_cv", line)
                if part == "train" and fold:
                    folds.add(fold)
            if args.group:
                group = row[args.group].strip()
                if not group:
                    raise ValueError(f"empty group at line {line}")
                buckets = groups.setdefault(group, {})
                if other in buckets:
                    flag("group_across_splits", buckets[other][1], line)
                if part == "train" and fold and part in buckets:
                    prior, where = buckets[part]
                    if prior and prior != fold:
                        flag("group_across_folds", where, line)
                if part not in buckets or not buckets[part][0]:
                    buckets[part] = (fold, line)
    for part in ("train", "test"):
        if not counts[part]:
            flag("missing_" + part)
    if args.fold:
        counts["folds"] = len(folds)
        if len(folds) < 2:
            flag("too_few_folds")
    return {"summary": counts, "issues": issues}


def patches(args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

    def git(*cmd):
        p = subprocess.run(["git", *cmd], cwd=args.repo, env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if p.returncode:
            raise ValueError(p.stderr.decode(errors="replace").strip() or "git failed")
        return p.stdout

    root = git("rev-parse", "--show-toplevel").decode().strip()
    args.repo = Path(root)
    base = git("rev-parse", "--verify", "--end-of-options",
               args.base + "^{commit}").decode().strip()
    objects = git("rev-parse", "--git-path", "objects").decode().strip()
    files = {"tests": args.tests.resolve(strict=True),
             "solution": args.solution.resolve(strict=True)}
    issues = {}
    touched = {}
    with tempfile.TemporaryDirectory() as temp:
        # Keep the index and every newly created blob outside the repository.
        env.update(GIT_INDEX_FILE=str(Path(temp) / "index"),
                   GIT_OBJECT_DIRECTORY=temp,
                   GIT_ALTERNATE_OBJECT_DIRECTORIES=str((args.repo / objects).resolve()))
        for first, second in (("tests", "solution"), ("solution", "tests")):
            git("read-tree", base)
            for name in (first, second):
                try:
                    git("apply", "--cached", "--whitespace=nowarn", "--", str(files[name]))
                except ValueError as exc:
                    stage = first if name == first else first + "_then_" + second
                    issues[stage] = str(exc)
                    break
                if name == first:
                    changed = git("diff", "--cached", "--no-renames", "--name-only",
                                  "-z", base, "--").split(b"\0")
                    touched[name] = {os.fsdecode(path) for path in changed if path}
                    if not touched[name]:
                        issues[name] = "No net change"
    shared = touched.get("tests", set()) & touched.get("solution", set())
    if shared:
        issues["shared_paths"] = sorted(shared)
    return {"summary": {"base": base, **{k: len(v) for k, v in touched.items()}},
            "issues": issues}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True)
    data = sub.add_parser("splits", help="audit a train/test CSV manifest")
    data.add_argument("csv", type=Path)
    data.add_argument("--id", default="id")
    data.add_argument("--split", default="split")
    data.add_argument("--group", help="entity column that must stay together")
    data.add_argument("--fold", help="validation fold column, blank for test rows")
    data.set_defaults(run=splits)
    code = sub.add_parser("patches", help="check independent and combined Git patches")
    code.add_argument("tests", type=Path)
    code.add_argument("solution", type=Path)
    code.add_argument("--repo", type=Path, default=Path("."))
    code.add_argument("--base", default="HEAD")
    code.set_defaults(run=patches)
    for command in (data, code):
        command.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        result = args.run(args)
    except (ValueError, OSError, csv.Error) as exc:
        print(json.dumps({"error": str(exc)}) if args.json else f"ERROR: {exc}", file=sys.stderr)
        return 2
    failed = bool(result["issues"])
    if args.json:
        print(json.dumps(result, sort_keys=True))
    else:
        print("FAIL" if failed else "PASS", *(f"{k}={v}" for k, v in result["summary"].items()))
        for key, detail in result["issues"].items():
            print(f"  {key}: {json.dumps(detail)}")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
