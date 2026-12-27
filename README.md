# EvalPreflight

Catch two easy ways to get a misleading evaluation result before spending time on a model run. A test patch might depend on the fix it should evaluate. A validation fold might include another record from a patient in the training data.

**Python 3.9+ · Standard library only · Offline · MIT**  
Git is required only for patch checks. No account, downloads at runtime or dataset uploads.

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
