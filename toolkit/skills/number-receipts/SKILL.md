---
name: number-receipts
description: Ties each number in a written report to evidence (a line quoted from a file, the logged output of a command, arithmetic on other receipts, or what the user said) and tests the ties with a script. Use when writing or reviewing a report, summary or message that puts measured numbers (scores, row totals, timings, money, shares) in front of people who will act on them, or when the user asks where a number comes from. Not for code changes, brainstorming, rough estimates labelled as estimates, or answers with no figures.
---

# Number receipts

## Rules

1. Every number needs backing. A figure you cannot write a receipt for comes out of the text, or the text says which measurement is missing.
2. Zero is a result. Where nothing was measured (the run died, the test was skipped, the metric was never logged), write `N/A` and back it with a receipt of kind `na`.
3. Look it up again before quoting it. Your memory of an earlier step, a README or a default in a settings file does not tell you what is true now.
4. A changed input voids the receipt. Rerun and cite the new run id. Do not touch sources to get a check through.
5. Round only in the honest direction: 0.8472 may appear as 84.7% or 0.85, but not as 85.2%. A difference, ratio or sum is not rounding and takes a receipt of kind `calc`.

## Procedure

Run everything from the project root. `scripts/receipts.py` below is short for the full path of that file in this skill's folder.

1. Measure through the script, so the output is logged: `python scripts/receipts.py run -- <program> <args...>`. It prints a run id and the files it watches. It runs without a shell: no pipes, redirects, globs or `&&`. Its exit status is that of the program, or 2 when nothing could be started. Default timeout is 600 s (`--timeout`).
2. Name every input file in the arguments (`--input=data.csv` also works). A file the program opens on its own, or a folder argument, is not watched, so that receipt never expires.
3. Write `.receipts/receipts.json` (replace it for each report).
4. Save the draft to a file and run `python scripts/receipts.py check --message draft.md`. Exit 0 means pass, 1 means a finding, 2 means bad input. Fix each `BAD` line and each `no receipt` figure. Add `--all` when plain integers below 100 are results (for example failed tests), because they are skipped otherwise.
5. Send the report. Say how many receipts check out and list every `??` figure as taken from the user, not verified.

`.receipts/` holds command output, which can contain client data, so the script gives it its own `.gitignore` with `*`; never commit or share it.

## Receipts

```json
{"receipts": [
  {"id": "r1", "value": "0.8472", "kind": "file", "path": "runs/a/metrics.json", "quote": "\"val_acc\": 0.8472"},
  {"id": "r2", "value": "0.8060", "kind": "cmd", "run": "run-1a2b3c4d", "quote": "accuracy 0.8060"},
  {"id": "r3", "value": "4.1pp", "kind": "calc", "expr": "r1 - r2"},
  {"id": "r4", "value": "N/A", "kind": "na", "why": "run b crashed before evaluation"},
  {"id": "r5", "value": "800", "kind": "user", "quote": "the budget is 800 rows"}
]}
```

| kind | needs | passes when |
|---|---|---|
| `file` | `path`, `quote` | the quote is in the file now and holds the number |
| `cmd` | `run`, `quote` | the quote is in that run's output, watched files are unchanged and no newer run of the same command exists |
| `calc` | `expr` | the result rounds to the value and every input passes |
| `user` | `quote` | reported as `??`: the script cannot see the conversation |
| `na` | `why`, `value` set to `N/A` | always, if both are given; nobody checks the reason, so make it true |

- `value` must be written as in the draft (thousands commas and spaces do not matter). A figure with `%`, a sign or a unit needs the same in the receipt. Every figure in the draft with the same text counts as covered by one receipt, so check that they mean the same thing. A number glued to an unknown unit (`1.5B`, `512mb`) fails as unsupported: write `1.5 bn` or `512 MB`, and put a name such as `27B` in backticks.
- `quote` is copied exactly from the source and contains whole numbers.
- `calc` allows only `+ - * /`, parentheses and receipt ids. It has no literal numbers, so unit conversion is not possible: get the converted figure from a command. Inputs are used as written in their `value`, so a rounded input gives a wrong difference: add an extra receipt with the full-precision value and use that one. Receipts that the draft does not mention are fine. A ratio of plain numbers may be written as a percentage.
- A receipt for a run with a non-zero exit code can pass. The `ok` line shows the code, so check that the figure is still valid.

## What the figure detector does

- Not counted as figures: anything in backticks or a code block, link targets, moments (dates and clock times), release numbers, source locations (`file:line`), numbering of lists and steps, names that end in a number such as `sha-256`, and a year that follows `in`, `since`, a month or `(`, unless a counted noun such as `requests` or `rows` comes next. Backticks are not a way to hide a result.
- Flagged by mistake now and then, such as a year in other wording: write it as `(2025)` or reword.
- Not supported: decimal comma (`84,7`) and dotted thousands (`1.234,5`) are reported as findings. Space-separated thousands (`1 234 567`) are misread. Numbers written as words are not seen. The suffixes `k` and `M` multiply; `B` for billion is not read.
- Units are compared, never converted: `250ms` does not support `250s` or `0.25s`. When the source shows no unit next to the number, any unit passes and the `ok` line says so: check it against the column name or label.
