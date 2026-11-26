# Factory eval

End-to-end eval of `templates/factory/`: fixed Backlog tasks go through the real pipeline (intake → dev → qa → review) in a throwaway repo, in Docker, and every run is graded. Run it before releasing a template change and compare with the committed baseline. `--record` also produces the README demo GIF.

## Run

1. Once: `claude setup-token`, then export the printed token as `CLAUDE_CODE_OAUTH_TOKEN` (or set `ANTHROPIC_API_KEY`). It reaches the container by name only.
2. From the repo root in Git Bash, Docker Desktop running:

        bash factory-eval/eval.sh                        # every task x 2 runs, graded, compared with baseline.json
        bash factory-eval/eval.sh --task fix-truncate    # one task (repeat --task for more)
        bash factory-eval/eval.sh --task slugify --runs 1 --record   # demo.cast / demo.gif

3. Read the comparison it prints. Per run, `factory-eval/out/<stamp>/<task>/run-<k>/` holds `result.json` (checks + measures), `run.jsonl` (raw events), `metrics.json` (per stage), `claude-stderr.log`, and with `--record` `demo.gif`. `out/` is gitignored.
4. First run of a task, or an intended change of its numbers: review the runs, then `python factory-eval/compare.py --update-baseline factory-eval/out/<stamp>/*/run-*/result.json` (updates only the tasks given; a task with a failing check is refused) and commit `baseline.json` with the template change.

About $0.5 and a few minutes per slugify run; the bigger tasks cost more (Sonnet stages; cost shown is Claude Code's API-equivalent estimate). A full eval (3 tasks x 2 runs) is a few dollars. On demand, not per commit.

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
| `test_first` | Every dev run saw a red test step, or review got `Red: n/a -- <reason>` |
| `review_approved` | Latest `review.md` entry of every slice is approved |
| `verify_green` | `tools/verify.sh all` passes in the worktree |
| `slices_expected` | At least the task's `expect.min_slices` reviewed slices |
| `qa_when_required` | qa ran when intake rated the task medium or large (`plan.md` `Complexity`) or the task sets `expect.qa`; the orchestrator may skip qa only for small |

Measures per task (median over runs, lower is better, +50 % over the task's baseline = regression): wall minutes, cost, orchestrator turns, review cycles, pipeline tokens; plus first-pass rate. `result.json` also records the complexity intake chose. Exit codes of `compare.py`: 0 ok, 1 check failed, 3 measure regressed.

## Files

| File | Role |
|---|---|
| [`eval.sh`](eval.sh) | Host entry: build image, N fresh containers, compare |
| [`Dockerfile`](Dockerfile) | Claude Code 2.1.326, Backlog.md 1.54.0, ruff, asciinema, agg (pinned); non-root; HOME outside `/home` |
| [`prepare.py`](prepare.py), [`project/`](project/) | Eval repo `slugkit`: template + slots for stdlib Python, guard copied in, the task's starting files, one Backlog task `DEMO-001`; must be green before the run |
| [`session.sh`](session.sh) | Pre-creates the worktree (as `backlog-runner` does with `isolation: "worktree"`), trusts the throwaway workspace, runs `claude -p --agent orchestrator "Run DEMO-001"` (2 h cap), then shows behaviours, diff and `verify.sh all` |
| [`render.py`](render.py) | Stream-json events → one line per stage start/end, file write, verify result and verdict |
| [`run-in-container.sh`](run-in-container.sh) | One run: prepare, session (asciinema with `--record`), grade, GIF, secret scan + token check on every output |
| [`tasks/`](tasks/) | Task definitions and starting code |
| [`check_run.py`](check_run.py), [`compare.py`](compare.py), `baseline.json` | Grading, per-task comparison, committed per-task baseline |
