# EvalPreflight

**Check the evaluation before you pay for the run.**  
[Quick start](#quick-start) · [Submission checks](#submission-checks) · [Regression runs](#regression-runs) · [Contributing](#contributing)

[![Tests](https://github.com/kingednut/evalpreflight/actions/workflows/tests.yml/badge.svg)](https://github.com/kingednut/evalpreflight/actions/workflows/tests.yml)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-245776)
![License MIT](https://img.shields.io/badge/license-MIT-18876e)

Five offline checks for benchmark authors and ML competitors. Python standard library at runtime. Git is needed for patch and regression checks.

## Quick start

```sh
git clone https://github.com/kingednut/evalpreflight.git
cd evalpreflight
python3 evalpreflight.py splits example.csv --group patient --fold fold --html report.html
```

Expect exit 1. Open report.html in any browser to filter and expand the two planted findings. Reports are self-contained and never overwrite files. Use a fresh filename each time. Keep reports private if paths or errors may reveal sensitive information.

For a system command, install in a virtual environment with `python3 -m pip install .` and run `evalpreflight --help`. The source scripts also work without installation. Keep both Python modules together.

| Command | What it catches |
| --- | --- |
| splits | Duplicate IDs, groups crossing partitions or validation folds |
| submission | Correct number of rows but wrong IDs, order or values |
| review | Possible use of validation or test rows during fitting |
| patches | Test and fix patches that silently depend on each other |
| run | Regressions that pass too early or fail after a fix |

## Submission checks

```sh
evalpreflight submission sample_submission.csv submission.csv --kind probability
evalpreflight submission template.csv output.csv --key store --key date --kind number
```

By default, the header and row order must match the template. If the competition permits shuffled rows, use `evalpreflight submission sample.csv predictions.csv --unordered`. This compares unique keys, including composite keys. Duplicate, missing and unknown keys still fail. Column order remains strict. Default key is the first column. Repeat --key for composite IDs. All other columns are predictions. Numeric mode rejects NaN and infinity. Probability checks individual values in [0,1], without requiring a sum of one. Label mode allows any nonblank string. Record numbers include the header. No ground truth is needed or scored.

## Review a Python pipeline

```sh
evalpreflight review solution.py --train dev --holdout unseen --html review.html
```

For example, fitting a scaler on `combined = pd.concat([dev, unseen])` triggers a combination warning and `scaler.fit(combined)` triggers a fit warning. Fit preprocessing inside each training fold and transform the held-out rows separately where required.

This parses Python without executing it. Defaults track train, X_train, train_df and test, X_test, test_df, X_val, val_df. Repeat options to replace either list. This heuristic follows simple assignments, ignores scope and can flag legitimate validation metrics. It can miss aliases, custom wrappers and indirect leakage. Review line numbers against the task rules. A clean scan cannot certify compliance.

## Regression runs

**Only run trusted code.** Review the checkout, patches and test.sh first. Host mode runs arbitrary shell commands with your account permissions. Disposable clones do not protect your machine.

```sh
evalpreflight patches tests.patch solution.patch --repo ./project
evalpreflight run tests.patch solution.patch --repo ./project --trusted --verbose
```

Supply a tracked or patched Bash test.sh accepting base and new. Each cell runs in a fresh clone of the committed revision with the tests applied. Local changes, dependencies outside Git and submodules are not copied.

| Expected exit | base | new |
| --- | --- | --- |
| Tests only | 0 | 1 |
| Tests and solution | 0 | 0 |

Use --base with a reachable commit, --failure for a different expected failure code and --timeout for seconds per subprocess (default 300). Inspect --verbose logs to verify the intended assertion failed. A matching exit code alone cannot establish cause. A timeout may leave child processes running.

### Docker mode

Preload a trusted Linux image containing Bash and dependencies outside /app. Use its local repository digest, for example:

```sh
IMAGE=$(docker image inspect --format '{{index .RepoDigests 0}}' ubuntu:24.04)
evalpreflight run tests.patch solution.patch --repo ./project --trusted --image "$IMAGE"
```

Checks local image availability and runs all four cells with networking disabled, no image pulls and dropped capabilities. A writable disposable checkout mounts at /app. This verifies behavior for that image and host, not Dockerfile reproducibility or untrusted-code isolation.

## GitHub Actions

After checkout, run the following step in this repo. Replace the demo with a real manifest and expect zero for clean data. Never run untrusted PR code with secrets.

```yaml
- name: Check split assignments
  run: python3 evalpreflight.py splits manifest.csv --group patient --fold fold --json
```

## Try a deliberately broken split

```sh
git clone https://github.com/kingednut/evalpreflight.git
cd evalpreflight
python3 evalpreflight.py splits example.csv --group patient --fold fold
```

The included synthetic data has unique row IDs. It still fails two checks.

```text
FAIL rows=4 train=3 test=1 folds=2
  group_across_folds: {"count": 1, "examples": [[2, 4]]}
  group_across_splits: {"count": 1, "examples": [[3, 5]]}
```

Lines 2 and 4 put patient A in different validation folds. Lines 3 and 5 put patient B on both sides of the holdout. To see a passing run, change line 4 to `003,train,A,0` and line 5 to `004,test,C,` in a copy.

### Use your own manifest

```sh
python3 evalpreflight.py splits manifest.csv --id record_id --split partition --group customer --fold cv --json
```

| Column | Contract |
| --- | --- |
| `--id` (default `id`) | Unique row identifier. Leading zeros matter. |
| `--split` (default `split`) | Both `train` and `test` must be present. |
| `--group` (optional) | Entity that must stay in one split and one fold. Omit for intentionally shared entities. |
| `--fold` (optional) | One validation fold per training row, at least two distinct folds. Leave blank on test rows. |

Use UTF-8 CSV. Extra columns are ignored. Values are trimmed and case-sensitive. Reports show up to three examples per issue using physical line numbers (last line for multiline records). Counts refer to flagged occurrences, not every possible pair. Memory scales with distinct IDs and groups.

This checks manifest assignments. It cannot detect leaked features, preprocessing fit on test data, near duplicates or future information in time series.

## Check a pair of Git patches

```sh
python3 evalpreflight.py patches tests.patch solution.patch --repo /path/to/checkout --base HEAD
```

Use a full commit hash instead of HEAD for reproducibility. Patch paths are relative to your current directory. Use standard Git diffs with a/ and b/ prefixes.

1. Start from the selected commit in a temporary Git index.
2. Apply tests alone, then add the solution.
3. Reset the temporary index and try the reverse order.
4. Flag empty changes and shared paths, even when both orders apply cleanly.

A failure named `tests` means the tests alone failed. A failure named `tests_then_solution` means the second step failed. Fix dependencies by regenerating each patch directly against the same base and keeping test and implementation paths separate.

The tool uses a temporary object directory and never checks out changes or runs submitted code. Use a trusted, complete local Git checkout. This is a structural check, not a sandbox. It does not determine whether tests actually fail before a fix and pass afterwards. Git diagnostics can include paths and patch excerpts.

## Automation

Append `--json` to either command. A completed check prints `summary` and `issues` to stdout.

| Exit | Meaning |
| --- | --- |
| 0 | All requested checks passed |
| 1 | Findings to review |
| 2 | Invalid input, missing dependency or setup error (stderr) |

## Contributing

Run `python3 -m unittest -v` from this directory. Tests create disposable local fixtures. For a bug report, include the command, expected result and a minimal synthetic example. Please leave private datasets and proprietary patches out of issues and pull requests.

[Report a problem](https://github.com/kingednut/evalpreflight/issues) · [MIT license](LICENSE)
