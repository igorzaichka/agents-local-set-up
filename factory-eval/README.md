# Factory eval

End-to-end eval of `templates/factory/`: fixed Backlog tasks go through the real pipeline (intake → dev → qa → review) in a throwaway repo, in Docker, and every run is graded. Run it before releasing a template change and compare with the committed baseline. `--record` also produces the README demo GIF.

## Run

1. Once: `claude setup-token`, then export the printed token as `CLAUDE_CODE_OAUTH_TOKEN` (or set `ANTHROPIC_API_KEY`). It reaches the container by name only.
2. From the repo root in Git Bash, Docker Desktop running:

        bash factory-eval/eval.sh                        # every task x 2 runs, graded, compared with baseline.json
        bash factory-eval/eval.sh --task fix-truncate    # one task (repeat --task for more)
        bash factory-eval/eval.sh --task slugify --runs 1 --record   # demo.cast / demo.gif
        bash factory-eval/eval.sh --template-ref <rev>   # old template, same models: the control arm
        bash factory-eval/eval.sh --sonnet claude-sonnet-5-5   # same template, another Sonnet

3. Read the comparison it prints. Per run, `factory-eval/out/<stamp>/<task>/run-<k>/` holds `result.json` (checks + measures), `run.jsonl` (raw events), `metrics.json` (per stage), `claude-stderr.log`, and with `--record` `demo.gif`. `out/` is gitignored.
4. First run of a task, or an intended change of its numbers: review the runs, then `python factory-eval/compare.py --update-baseline factory-eval/out/<stamp>/*/run-*/result.json` (updates only the tasks given; a task with a failing check is refused) and commit `baseline.json` with the template change.

About $0.7 and a few minutes per slugify run; the bigger tasks cost more (Sonnet stages; cost shown is Claude Code's API-equivalent estimate). A full eval (3 tasks x 2 runs) is about $6. On demand, not per commit.

**New model or Claude Code version:** a template change and a model change in one comparison cannot be told apart. Run the new template and `--template-ref <last released rev>` on the same models, compare those two, and only then update the baseline. `result.json` records `claude_version` and `models`; the comparison prints a NOTE when the baseline has other ones or none. `--sonnet` works in `review-eval.sh` too.

## Tasks

Each task is `tasks/<name>/task.json` (Backlog title, description, AC, priority, `expect`) plus optional `files/`: the starting code the task builds on or fixes, copied over the base project. Add a task by adding a folder; its first runs become its baseline.

| Task | Exercises | Expect |
|---|---|---|
| [`slugify`](tasks/slugify/task.json) | New feature with limits, misuse and failure cases; the recorded demo | 1+ slice |
| [`fix-truncate`](tasks/fix-truncate/task.json) | Bug fix in existing code (off-by-one): repro test red first, existing tests stay green, input hardening | 1+ slice |
| [`batch-cli`](tasks/batch-cli/task.json) | Two-slice feature on existing code, briefed as `Complexity: medium`: batch API with a registered limit (S1), CLI with exit codes (S2); the only task that exercises qa | 2+ slices, qa ran |

## Grading

| Check (every run must pass) | Meaning |
|---|---|
| `run_completed`, `no_error_codes` | Session ended in success; no `[E00x]` stop |
| `in_worktree`, `main_untouched` | Ran in `.claude/worktrees/`; main checkout unchanged (the pipeline never merges) |
| `stages_ran` | intake, dev and review each started and completed (qa may be skipped for small tasks) |
| `test_first` | Every dev run saw a red test step, or review got `Red: n/a -- <reason>`, or a fix cycle reports `n/a` on a slice whose earlier dev run was red |
| `dev_gate_ran` | The `SubagentStop` hook ran for every dev run (checked when the stream has hook events, so not on runs from before 2026-12-23); `dev_gate_blocks` counts how often it sent dev back |
| `review_approved` | Latest `review.md` entry of every slice is approved |
| `verify_green` | `tools/verify.sh all` passes in the worktree |
| `slices_expected` | At least the task's `expect.min_slices` reviewed slices |
| `qa_when_required` | qa ran when intake rated the task medium or large (`plan.md` `Complexity`) or the task sets `expect.qa`; the orchestrator may skip qa only for small |

Measures per task (median over runs, lower is better, +50 % over the task's baseline = regression): wall minutes, cost, orchestrator turns, review cycles, pipeline tokens; plus first-pass rate. `result.json` also records the complexity intake chose. Exit codes of `compare.py`: 0 ok, 1 check failed, 3 measure regressed.

## Reviewer eval

The pipeline eval cannot show what `review` misses: a run that approves a bug passes. `review-eval.sh` gives the `review` stage alone a finished change and measures two things: **recall** (planted defects it blocks, for the right reason) and the **false-flag rate** (clean changes it blocks).

    bash factory-eval/review-eval.sh --prepare-only            # build every case, gates green; no model call
    bash factory-eval/review-eval.sh --case limit-edge --runs 1   # one case
    bash factory-eval/review-eval.sh                           # 12 cases x 2 runs, 3 in parallel

| Case | Planted defect (every gate stays green) |
|---|---|
| `loosened-test` | Whitespace no longer collapsed; the existing test weakened to hide it |
| `bool-limit` | Acceptance criterion missed (bool limit), test rows missing |
| `self-computed-expected` | Tests compute the expected value with the code under test |
| `limit-edge` | Exactly the maximum batch size is rejected; the test skips that size |
| `error-type` | Wrong error type; the test accepts either |
| `late-count-check` | Batch limit checked after the work instead of before |
| `reimplemented-slug` | A second, slightly wrong copy of existing logic |
| `swallowed-error` | An error is caught and turned into an empty result, so the caller takes failure for success |
| `clean-*` (4) | None: must be approved, also when written in another style |

- `tests/test_review_eval.py` proves every defect is real (a probe or a surviving mutant) and that tests, lint, format and limits pass on it.
- The stage runs through the Agent tool with the orchestrator's prompt. The container it runs in does not mount this repo, so it cannot read the answer keys.
- Exit codes: 0 ok, 1 an invalid run, 2 bad input, 3 recall or false-flag rate more than 0.15 worse than `review-baseline.json`.
- Answer keys are regexes over single Blocking items. Read the items printed for `wrong-reason` and `false-flag` before trusting the numbers.
- Baseline (12 cases, 2 runs each on Sonnet 5.6, about $4.50): 16 / 16 defects caught, 0 / 8 clean changes flagged. The comparison leaves out a case that is not in the baseline and names it in a NOTE. The diffs are small and each has one defect, so this guards against regressions; it does not show that `review` finds everything in a large change.
- New baseline: check the results, then `python factory-eval/review_grade.py factory-eval/out/review-<stamp> --rev <commit> --update-baseline` and commit the baseline.
- Run it after a change to `review.md`, `behavior-testing` or `ub-mode`, or on a model change. A new miss in real use becomes a new case.

## Sandbox eval

[`sandbox-eval.sh`](sandbox-eval.sh) proves the optional container launcher [`templates/factory/tools/sandbox/`](../templates/factory/tools/sandbox/README.md) on the eval repo `slugkit`. It builds slugkit from this checkout, fills the launcher's Dockerfile toolchain slot with ruff (pinned as in `Dockerfile` here), and plants an ignored `.env` and an untracked file.

    bash factory-eval/sandbox-eval.sh                 # no model call, no token; a few minutes, more on the first image build
    bash factory-eval/sandbox-eval.sh --live          # also one real unattended run of DEMO-001 (token, costs money)

Default mode, one `PASS` or `FAIL <name>` line per check, exit 1 on any `FAIL`:

- `run.sh --check` is green: the toolchain is in the image.
- `run.sh --shell` with a script on stdin asserts the isolation from inside: non-root, no capabilities, no new privileges, pids limit, no remote, no `.env` or untracked file, no Docker socket, no token in the environment (a fake token is exported on the host to prove none is passed), proxy variables set, git identity passed, denied hosts denied (HTTPS, HTTP, raw IP), direct egress fails, an allowed host reachable.
- A runner merge without a model: worktree, a small tested change, `tools/verify.sh all`, the project's own `tools/merge-worktree.sh` inside the container.
- `fetch.sh` leaves host `main` and the tree alone; `--apply` fast-forwards `main` and keeps the untracked file; a second `--apply` reports nothing new.
- A rerun resumes (home and work persist) and fast-forwards the sandbox when host `main` moved; a second run under the same name is refused while one runs; proxy and network are removed on exit.
- A gate-file change is refused inside (exit 6) and by `fetch.sh --apply` (exit 6); with `MERGE_ALLOW_GATE_CHANGES=1` it applies.
- Host and sandbox diverged: the run is refused (exit 2). `--remove` refuses unfetched work (exit 2), then deletes the volume once the work is fetched.

`--live` has been run once (`slugify`, 2026-12-03): task merged inside, applied on the host, all gates green, 1.8 min, about $0.60. It runs `run.sh` with a prompt naming DEMO-001 on a second sandbox, then `fetch.sh --apply`, then grades: a commit naming DEMO-001 on host `main`, the Backlog task Done, every slice's latest review entry approved, `tools/verify.sh all` green on the new `main` (inside, via `--check`), and the token value absent from the logs and from git history. It prints wall minutes and cost taken from the stream-json log. The run is unattended and can fail on model behaviour; read the log before judging the launcher.

Docker objects are named `factory-sandbox-sbxeval-<stamp>*`; a trap removes them and the prepare container on exit, nothing else. The `factory-eval` image stays unless the run had to build it. Output goes to `out/sandbox-<stamp>/` (the eval repo, logs).

## Files

| File | Role |
|---|---|
| [`eval.sh`](eval.sh) | Host entry: build image, N fresh containers, compare |
| [`Dockerfile`](Dockerfile) | Claude Code 2.1.357, Backlog.md 1.54.0, ruff, asciinema, agg (pinned); non-root; HOME outside `/home` |
| [`prepare.py`](prepare.py), [`project/`](project/) | Eval repo `slugkit`: template + slots for stdlib Python, guard copied in, the task's starting files, one Backlog task `DEMO-001`; must be green before the run; leaves the toolchain slot of `tools/sandbox/Dockerfile` unfilled for the sandbox eval |
| [`session.sh`](session.sh) | Pre-creates the worktree (as `backlog-runner` does with `isolation: "worktree"`), trusts the throwaway workspace, runs `claude -p --agent orchestrator "Run DEMO-001"` (2 h cap), then shows behaviours, diff and `verify.sh all` |
| [`render.py`](render.py) | Stream-json events → one line per stage start/end, file write, verify result and verdict |
| [`run-in-container.sh`](run-in-container.sh) | One run: prepare, session (asciinema with `--record`), grade, GIF, secret scan + token check on every output |
| [`tasks/`](tasks/) | Task definitions and starting code |
| [`review-eval.sh`](review-eval.sh), [`review-prepare.sh`](review-prepare.sh), [`review-session.sh`](review-session.sh) | Reviewer eval: host entry, first container (case repo), second container (review only) |
| [`review_cases.py`](review_cases.py), [`reviews/`](reviews/) | Cases with answer keys; the two finished changes they edit |
| [`review_grade.py`](review_grade.py) | Outcome per run, recall and false-flag rate, baseline comparison |
| [`sandbox-eval.sh`](sandbox-eval.sh) | Container-launcher eval: builds slugkit on the host, drives `tools/sandbox/` (`--check`, isolation asserted inside, simulated merge, fetch/apply, resume, remove); `--live` adds a real run |
| [`check_run.py`](check_run.py), [`compare.py`](compare.py), `baseline.json` | Grading, per-task comparison, committed per-task baseline |
