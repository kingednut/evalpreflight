"""Additional checks. No submitted Python is imported by the static reviewer."""
import ast
import csv
import html
import math
from itertools import zip_longest
from pathlib import Path
import re
import subprocess
import tempfile


def submission(a):
    issues = {}
    seen = set()
    actual = {}
    count = 0

    def flag(code, n):
        entry = issues.setdefault(code, {"count": 0, "examples": []})
        entry["count"] += 1
        if len(entry["examples"]) < 3:
            entry["examples"].append(n)

    with a.sample.open(encoding="utf-8-sig", newline="") as f, a.predictions.open(
            encoding="utf-8-sig", newline="") as g:
        ref, out = (csv.reader(stream, strict=True) for stream in (f, g))
        columns = next(ref, [])
        if not columns or len(set(columns)) != len(columns) or "" in columns:
            raise ValueError("sample requires unique nonempty column names")
        keys = a.key or columns[:1]
        if not set(keys) < set(columns):
            raise ValueError("key columns must exist and leave at least one prediction")
        indices = [columns.index(c) for c in keys]
        targets = [i for i in range(len(columns)) if i not in indices]
        if next(out, []) != columns:
            return {"summary": {"columns": len(columns)}, "issues": {"header": "Match sample names and order"}}
        for n, (x, y) in enumerate(zip_longest(ref, out), 2):
            count += 1
            if x is None:
                flag("extra_row", n)
                continue
            if len(x) != len(columns):
                raise ValueError(f"invalid sample record {n}")
            key = tuple(x[i] for i in indices)
            if key in seen or any(not k.strip() for k in key):
                raise ValueError(f"sample key missing or repeated at record {n}, check --key")
            seen.add(key)
            if y is None:
                flag("missing_row", n)
                continue
            if len(y) != len(columns):
                flag("field_count", n)
                continue
            submitted = tuple(y[i] for i in indices)
            if a.unordered:
                if submitted in actual:
                    flag("duplicate_key", n)
                actual.setdefault(submitted, n)
            elif submitted != key:
                flag("key_order", n)
            values = [y[i].strip() for i in targets]
            if not all(values):
                flag("blank_prediction", n)
            elif a.kind != "label":
                try:
                    numbers = list(map(float, values))
                    if not all(map(math.isfinite, numbers)):
                        raise ValueError
                except ValueError:
                    flag("invalid_number", n)
                    continue
                if a.kind == "probability" and any(v < 0 or v > 1 for v in numbers):
                    flag("outside_probability_range", n)
        if a.unordered:
            for submitted, line in actual.items():
                if submitted not in seen:
                    flag("unexpected_key", line)
            missing = len(seen.difference(actual))
            if missing:
                issues["missing_key"] = {"count": missing}
        if not count:
            raise ValueError("empty sample")
    return {"summary": {"records_compared": count, "targets": len(targets)}, "issues": issues}


def review(a):
    tree = ast.parse(a.source.read_text(encoding="utf-8-sig"))
    issues = {}
    held = set(a.holdout or ["test", "X_test", "test_df", "X_val", "val_df"])
    train = set(a.train or ["train", "X_train", "train_df"])
    if held & train:
        raise ValueError("train and holdout names must be distinct")

    def refs(node):
        return {x.id for x in ast.walk(node) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Load)}

    for node in sorted(ast.walk(tree), key=lambda n: getattr(n, "lineno", 0)):
        if isinstance(node, ast.Assign):
            uses = refs(node.value)
            for target in node.targets:
                if isinstance(target, ast.Name):
                    for pool in (held, train):
                        if uses & pool:
                            pool.add(target.id)
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "attr", getattr(node.func, "id", ""))
        uses = refs(node)
        inputs = set().union(*(refs(v) for v in [*node.args, *node.keywords]))
        if name in ("fit", "fit_transform", "partial_fit") and inputs & held:
            issues.setdefault("fit_references_holdout", []).append(node.lineno)
        if name in ("concat", "concatenate", "vstack", "stack") and uses & held and uses & train:
            issues.setdefault("combined_partitions", []).append(node.lineno)
        if name in ("mean", "std", "quantile", "value_counts", "median") and uses & held:
            issues.setdefault("holdout_statistics", []).append(node.lineno)
    return {"summary": {"review_sites": sum(map(len, issues.values()))}, "issues": issues}


def run_check(a):
    if not a.trusted:
        raise ValueError("review the repository, patches and commands before using --trusted")
    if a.timeout <= 0 or not 1 <= a.failure <= 124:
        raise ValueError("use positive timeout and failure code 1 through 124")
    if a.image and not re.fullmatch(r"[\w./:-]+@sha256:[0-9a-f]{64}", a.image):
        raise ValueError("supply an immutable image reference name@sha256:<64 hex digits>")

    def execute(cmd, cwd, required=True):
        p = subprocess.run(cmd, cwd=cwd, timeout=a.timeout, capture_output=True)
        if required and p.returncode:
            raise ValueError(f"{cmd[0]} setup failed: " + p.stderr.decode(errors="replace")[-400:])
        return p

    repo = a.repo.resolve()
    base = execute(["git", "rev-parse", "--verify", "--end-of-options",
                    a.base + "^{commit}"], repo).stdout.decode().strip()
    results, issues = {}, {}
    if a.image:
        execute(["docker", "image", "inspect", a.image], repo)
    for fixed in (False, True):
        for suite in ("base", "new"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / "repo"
                execute(["git", "clone", "--no-local", "--no-checkout", str(repo), str(root)], tmp)
                execute(["git", "checkout", "--detach", base], root)
                for patch in ([a.tests, a.solution] if fixed else [a.tests]):
                    execute(["git", "apply", "--", str(patch.resolve())], root)
                cmd = ["bash", "test.sh", suite]
                if a.image:
                    cmd = ["docker", "run", "--rm", "--pull=never", "--network=none",
                           "--cap-drop=ALL", "--security-opt=no-new-privileges",
                           "--mount", f"type=bind,src={root},dst=/app", "-w", "/app",
                           "--entrypoint", "bash", a.image, "test.sh", suite]
                p = execute(cmd, root, False)
                label = ("after_" if fixed else "before_") + suite
                expected = a.failure if not fixed and suite == "new" else 0
                results[label] = p.returncode
                if p.returncode != expected:
                    issues[label] = {"expected": expected, "actual": p.returncode}
                if a.verbose:
                    import sys
                    print(label, (p.stdout + p.stderr).decode(errors="replace")[-2000:], file=sys.stderr)
    return {"summary": {"base": base, "runtime": a.image or "host", **results}, "issues": issues}


def dashboard(path, command, result):
    import json
    esc = html.escape
    issues = result["issues"]
    tiles = "".join(f"<article>{esc(k)}<b>{esc(str(v))}</b></article>"
                    for k, v in result["summary"].items())
    rows = "".join(f"<details open><summary>{esc(k)}</summary><pre>{esc(json.dumps(v, indent=2))}</pre></details>"
                   for k, v in issues.items())
    page = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>EvalPreflight report</title><style>
body{background:#101923;color:#e6f2ff;font:16px system-ui;max-width:860px;margin:7vh auto;padding:20px}
small,b{color:#59e5c4}section{display:flex;flex-wrap:wrap;gap:12px}article,details,input{background:#192938;padding:18px;border-radius:10px}
article{flex:1;overflow-wrap:anywhere}b{display:block;font:22px monospace;margin-top:10px}
input{color:white;border:1px solid #789;margin:20px 0}summary{color:#ffbf73;cursor:pointer}
details{margin:8px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style>"""
    page += f"<small>EVALPREFLIGHT / {esc(command.upper())}</small><h1>{len(issues)} finding categories</h1><section>{tiles}</section>"
    if issues:
        page += """<input type="search" aria-label="Filter findings" placeholder="Filter findings" oninput="for(const d of document.querySelectorAll('details'))d.hidden=!d.textContent.toLowerCase().includes(this.value.toLowerCase())">""" + rows
    else:
        page += "<p>No findings in the requested checks.</p>"
    with path.open("x", encoding="utf-8") as f:
        f.write(page)
