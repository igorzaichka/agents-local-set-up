# Dark factory -- reference architecture

A "dark factory" is an autonomous feature pipeline: subagents, skills, scripts
and hooks that take a feature or fix description through specification,
test-first implementation, hardening and review inside one git worktree, and
stop before merge. A human merges.

Starter files: [`../templates/factory/`](../templates/factory/) (fill the `<SLOT:...>`s).
Language- and tool-agnostic. Generalized from a working Claude Code
implementation (2026-10); stack-specific parts are marked as slots to fill.

## 1. Pipeline

    user  --or--  backlog-runner (strong model, main thread): per To Do task of a milestone
     |                -> orchestrator -> own verify -> squash-merge into local main
     v
    orchestrator (cheap model)  -- Step 0: create or verify the ONE worktree (based on local main);
     |                             Backlog task -> In Progress
     +--> intake (strong model)  spec (behaviours B1..Bn, task AC), plan (slices + Design), tasks
     |
     |    per slice S1..Sk:
     +--> dev    (mid model)     failing test per behaviour -> code -> green (touched tests),
     |                           then hygiene: format, lint, naming, duplication gate
     +--> qa     (mid model)     limit / misuse / failure hardening, mutation
     |                           (skipped for small; review gap-checks instead)
     +--> review (mid model)     fresh context: traceability, spec fit, reuse
              |
              +-- approved ----------> next slice; after last: changelog, Backlog Done + AC +
              |                        follow-up tasks, ONE full gate (`verify all`), report, STOP
              |                        (gate red -> back In Progress, re-cycle as [logic])
              +-- changes-requested -> all [style]: dev (low effort) -> review
                                        any [logic]: dev -> qa -> review
                                        (max 3 cycles per slice)

    every tool call: PreToolUse guard (block) -> tool -> PostToolUse format + guard (warn)

Trivial changes (typo, rename, one-line config) skip the pipeline.

## 2. Components

| Component | Responsibility |
|---|---|
| Orchestrator agent | Worktree, sequencing, re-cycles, error routing, changelog, Backlog status. Never writes code or specs |
| Backlog runner (optional) | Main-thread autopilot over a milestone: skips needs-user tasks, runs the orchestrator per task, re-verifies itself, merges green work into local main. Never pushes or deploys |
| Task board | Backlog.md (`backlog/`, CLI `--plain`): task ID, AC, milestones, state doc. Only the orchestrator writes it |
| `GOAL.md` | Product goal, anti-goals, decision test; autonomous agents validate open decisions against it |
| Stage agents (intake, dev, qa, review) | One narrow job each; goal + control flow only |
| Shared stage skill | Worktree joining, error codes, report format, compact-output rules; preloaded by every stage |
| Engineering-discipline skill | `ub-mode` skill: make it work (one decision one place, subtract first, illegal states unrepresentable, parse at the boundary, no compiler silencing), make it right (root cause, attack the premise, behaviour tests, CRAP/dry/mutation gates), practice; preloaded by every stage |
| Behaviour-testing skill | Behaviour format, category matrix, TDD loop, testable design, traceability |
| Glossary | `docs/glossary.md`: domain terms; intake proposes (`plan.md` `Glossary:`), dev adds |
| Verify runner (`verify` script) | Steps: format / build / test-per-suite / security / crap / dry / mutate / all / `test-touched` / `shutdown`. Prints one PASS/FAIL line per step + failing lines; full logs to a file. PASS cached per git tree hash (scoped per step), so re-checks by later stages are free; a FAIL of a test step on the same tree is replayed for up to an hour instead of re-run; a step already running in the checkout is waited for (`WAIT`/`BUSY`), never started twice. An optional test selector (`tools/factory/test_select.sh`, contract in the runner's header) narrows `test-touched` to the nearest tests once the suite takes minutes. A green `all` also writes a tree stamp listing the steps proven on the whole tree (a cache hit on a narrowed scope is not proof); the merge gate gets the steps it does not prove and may skip the rest |
| Quality gates | `tools/quality/`: pinned Docker image with crapper, dryer, mutator + per-language coverage; adapters for languages without a tool; `gate.py` ratchets reports against committed baselines (section 6) (*slot: tool per language*) |
| Container launcher (optional) | `tools/sandbox/`: `run.sh` runs the backlog-runner unattended in Docker (clone of main in a volume, allowlist proxy, no host mounts, no token in the shell); `fetch.sh` brings the result back as a bundle, `--apply` fast-forwards main after a gate-file check |
| Guard hook | Deterministic classifier of tool calls (section 6) |
| Native deny rules | Harness permission deny list for the worst cases (section 6); holds when the guard fails open |
| dev stop gate | `SubagentStop` hook (matcher `dev`) in the project settings: runs `verify test-touched` and checks the run's transcript for a red test step (test-first proof); blocks the stop once on FAIL or no red |
| Metrics script | Per-stage turns, peak context, output tokens, cache hit %, wall time from harness transcripts; JSON snapshot for evals (section 6) |
| Format hook | PostToolUse formatter on edited files; never blocks |
| Secret rules + scanner | One regex rule set shared by pre-commit, guard and tests |
| Artifact templates | Format and line caps for per-feature artifacts |
| `LESSONS.md` | Cross-feature recurring mistakes, ~20 lines |
| `AGENTS.md` | Short instruction index (see [`../AGENTS.md`](../AGENTS.md)) |
| Merge command + script | User-triggered squash-merge of a finished branch; `merge-worktree.sh` commits pending worktree work, runs commit hooks and gate in the worktree (main is touched last, and a failed main commit is undone), refuses wrong base / dirty main / edited gate files, removes worktree + branch |
| Exporter (optional) | Generates other harnesses' formats from one source, plus an overlay for harness-only rules (section 8) |
| Local-model eval agent (optional) | Runs one task through the exported pipeline on a local model; grades task match, instruction following, quality, gates, speed |

## 3. Stages

| Stage | Model tier | Writes | Must not |
|---|---|---|---|
| orchestrator | cheap / low effort | final report, full gate, changelog, Backlog status/AC/follow-ups | write specs/code/tests; re-read artifacts; commit/merge/push |
| intake | strong / medium | spec (incl. task AC), plan with `## Design`, tasks | touch source; overwrite spec on a fix cycle; explore past its call cap |
| dev | mid / medium (high on `large`, low for `[style]`-only cycles) | tests first, code, docs, hygiene, continuation notes | skip red step; run unrelated suites in the loop; hand-roll what plan says to reuse; redesign what Design specifies (deviations logged); judge own spec fit |
| qa | mid / medium (medium/large only) | extra tests, findings | fix implementation (keeps failing test, reports it) |
| review | mid / medium (strong on `large`) | verdict, traced AC, follow-ups | edit code; block on style preference or speculative hardening; write the task board |

- **Design in intake:** the strong model decides files, types/signatures, logic placement, data flow and concrete UI/API values in `plan.md` `## Design` (≤15 exploration calls, ≤2 domain skills); the mid model implements it as written. Judgment moves to the stage with the model for it; dev's turns drop.
- **Complexity** (`small | medium | large`, set by intake) scales depth per stage. Only `small` skips qa (review does the gap check). Unsure → larger.
- **Slices:** a `large` spec, or a `medium` one with >~8 behaviours / >~5 files → ordered, independently green slices (`small` is always one slice: splitting it only added runs in evals); dev→qa→review per slice.
- **Reuse-first:** intake records `Existing solutions checked:` (vendor-official first); dev uses it; review treats unjustified hand-rolling as `[logic]`.
- **One full gate per task:** stages verify touched tests, format, build and duplication; the orchestrator runs `verify all` once, after the last approval and after its own changelog and board edits, so the tree stamp still matches at merge. Red → the task goes back to In Progress and the failing lines become a `[logic]` cycle within the cycle cap. Before, each stage of the last slice repeated the full suites.
- **Quality gates (ub-mode):** dev runs `verify dry` in hygiene (no new duplicate pair >= 0.8) and `crap` (CRAP <= 10 per fn) only for complexity or debt work, because it needs a coverage run; the full gate runs both; qa runs `mutate` when logic changed and kills survivors with assertions, once per set of files; review re-runs `dry` and treats `NEW`/`WORSE` as Blocking `[logic]`, plus ub-mode diff checks (compiler silencing, symptom guards, tests passing on default returns, repeated Blocking item without a `Premise:` line).
- **Attack the premise:** a review cycle re-raising an earlier Blocking item -> orchestrator tells dev to write a `Premise:` line in findings and move the misplaced responsibility before patching again.
- **Turn caps:** every stage has a max-turns limit sized from measured runs (e.g. dev ~2× its average); hitting it returns a partial, resumable result → `E003`.
- **Cache TTL:** stages request a long prompt-cache TTL (e.g. 1 h) so the cache survives gaps between stages and rate-limit waits.
- **Least privilege:** tool lists enforce "must not": review and intake get no edit tool on source.
- **Wall budget:** the orchestrator stops dispatching 4 h after its start (`E004 wall budget`); the runner resumes once.
- **Reports are short, never silent:** line caps apply to wording. A failed or skipped check, a deviation, an assumption or an untested area is always reported, also past the cap. Current models follow a cap literally and drop these first.
- **Stop conditions:** same failure 3× → stop and report; stay in slice scope; at ~80 % of the turn budget, write the artifact and report what is left.
- **Tags:** review marks each Blocking item `[style]` (mechanical) or `[logic]` (bug, missed requirement, coverage gap). Tag picks the re-cycle path.

## 4. Run invariants

- **Step 0: one worktree, before anything.** Inside a worktree on a non-main branch → reuse. Else create one from **local** main (harness `worktree.baseRef: head`; verify `merge-base --is-ancestor main HEAD`, merge main if behind). If creation fails or the worktree tool is switched off (`blockWritesOutsideWorkingDirectories` does that in a session on main) → stop and relaunch with `claude --worktree <slug> --agent orchestrator`. Running on main is never a fallback. The orchestrator never leaves or removes the worktree; the merge script does.
- **Task board is bookkeeping, not a gate.** Only the orchestrator sets In Progress / Done (Done only after the last slice is approved), checks traced AC and files follow-ups; a board failure is reported and the run continues.
- **Stages join by path only.** Every stage prompt starts with "Work in the existing worktree at `<path>`; do not create one." No path → `[E004]`.
- **No silent model upgrade.** A stage failing the same way twice stops the run and surfaces to the user.
- **Human merge by default.** "Approved" is an automated gate; merge is a separate user action. Exception: the only merge is opt-in: `backlog-runner` (or the user) runs `tools/merge-worktree.sh`, which squash-merges into local main only when verify is green, the base is local main and main is clean; nothing pushes.

Error codes (prefix of a blocked report):

| Code | Meaning | Orchestrator |
|---|---|---|
| `E001` | build/format failure | stop, surface |
| `E002` | tests failed / harness broken | from qa → continue to review; from dev → one retry, then stop |
| `E003` | timeout or turn cap (partial result) | stop, surface stage + slice for resume |
| `E004` | artifact, worktree or input problem | stop, surface |

## 5. Behaviour-driven, test-first

Behaviour: `B<n> [category] Given <state>, When <action>, Then <observable outcome>`.
Each category covered or marked `none -- <why>`:

| Category | Covers |
|---|---|
| `happy` | golden path |
| `limit` | caps, quotas, rate limits, windows: n-1 / n / n+1, window edges |
| `misuse` | bad input, wrong order, double call, re-entrancy, null/empty, overflow |
| `failure` | external dependency throws, times out, returns garbage |

- **TDD loop (dev):** per behaviour: test `B<n>_...` → run its suite, see it fail for the right reason → minimal code → green → refactor. Full suites + hygiene once at end. Bug fix starts with failing regression test.
- **Testable design:** inject clock and randomness; pure domain logic separate from I/O; limits as named constants; guard clauses at public boundaries; expected rejections as result values, not exceptions; catch only at external boundaries; idempotent retries.
- **Hardening (qa):** add what dev missed; assert state unchanged after every rejection.
- **Traceability (review):** every B-id maps to a passing test asserting its Then. Missing/weaker → Blocking `[logic]`.
- **Harness map** (*slot*): `code area -> test framework -> verify step`.

## 6. Deterministic tooling (outside the LLM)

- **Verify runner:** summary-only output, full logs on disk; every stage quotes PASS/FAIL lines as evidence.
- **Guard hook** (Llama Guard-style taxonomy, regex, no LLM, fails open):
  - Pre (shell, write, edit) → block: G1 destructive commands and skipped git hooks, G2 push to main (the branch a bare push resolves to counts), G3 credential reads and secrets in commands/writes, G4 pipe-to-shell / upload exfiltration, G5 destructive prod/DB statements, G6 writes outside workspace or into `.git/`.
  - Pre, stage-scoped (hook input `agent_type`) → block: G9 writes by read-only stages (review, intake) outside the artifact folder -- shell redirection, `tee`, in-place edits, `git checkout/restore`. Closes the "no Edit tool but has Bash" gap.
  - Post (shell, read, fetch, search, MCP tools) → warn: G7 secrets in output, G8 prompt-injection phrases and hidden Unicode in fetched/read content.
  - Pre hook sets `onFailure: block` (harness ≥2.1.295): a guard that can't start or times out blocks the call; `guard.sh` also blocks on a `guard.py` crash (exit not 0/2) in pre; post still fails open.
  - Hook commands use `${CLAUDE_PROJECT_DIR}` absolute paths (a shell `cd` into a subdir otherwise breaks every tool call).
  - A heredoc body counts as text only when every command of the call is on a short list that stores or shows text (`cat`, `tee`, `git commit`, ...); with anything else in the call it is scanned as commands.
  - G9 ignores heredoc bodies before the redirect scan (`>` in markdown quotes, comparisons, generics is text); unquoted bodies with `$(`/backticks are still scanned, and lines after the terminator are still checked.
  - Audit each verdict (no payloads) to a JSONL log. New category = taxonomy entry + bad/good test case.
  - A generic copy runs at user scope for every project (`claude/guard/`, OpenCode `plugins/guard.js`); a project shipping its own guard is skipped there.
- **Native deny rules:** harness `permissions.deny` for force-push, push to main, hard reset, `rm -rf` of root/home/repo, edits into `.git/`, reads of secret files. Add prefixed variants when a command-rewriting hook (e.g. RTK) is active.
- **dev stop gate:** `SubagentStop` hook with matcher `dev` in `.claude/settings.json` (a hook in agent frontmatter does not run in an untrusted headless session) runs `verify test-touched`; FAIL → `{"decision":"block"}` on stdout with the failing lines. Not exit 2: Claude Code takes stderr such as `No such file` for a missing hook script and lets the agent stop. Then test-first proof: the run's own transcript (`agent_transcript_path`) must contain a `FAIL test...` verify line, or the last message `Red: n/a -- <reason>`; none → block, asking dev to show the tests fail without the code. Blocks once (`stop_hook_active`), allows on main, fails open; it does not cover `claude --agent dev` started directly; dev reports `Red:`, orchestrator forwards it, review blocks when missing.
- **Metrics:** script over harness transcripts → per-stage runs, turns avg/max, peak context, output tokens, cache hit %, long-TTL share, wall time. `--json` snapshot before/after every harness change.
- **Secret scanning:** one rule file used by pre-commit (all text files incl. Markdown), verify `security` step, and guard.
- **Quality gates:** `verify crap|dry` (in `all`, not in the default set) and `mutate` (opt-in). Scope = areas changed vs main; `QUALITY_ALL=1` = whole tree. Gates run inside the pinned image in `tools/quality/`. `gate.py` compares reports with committed baselines: a new offender, or a baselined one getting worse = FAIL. `paid down:` = debt fixed; shrink the baseline with `QUALITY_UPDATE=1 verify crap dry` in the same change, never to admit new debt. Reports in `.verify-logs/quality/`.
- **Output proxies:** RTK (shell output filter, both harnesses), Headroom (prompt compression, local models). Optional; no stage depends on them.

## 7. Artifacts (per feature, `<artifacts>/<slug>/`)

Terse; every later stage re-reads them.

| File | Writer | Cap |
|---|---|---|
| spec | intake | ~35 lines |
| plan (`Complexity`, `Existing solutions checked`, `Slices`, approach, seams, `## Design`; `## Rollback` only for an irreversible change: review blocks an unplanned migration or breaking contract change) | intake | ~15 lines + Design (≤5 bullets small, ~30 medium/large) |
| tasks | all | 1 line/task |
| session-continuation (files, B→test map, decisions, verify result) | dev | ~30 lines |
| findings | dev, qa | ~15 lines/entry |
| review (verdict, tagged Blocking, Non-blocking, Follow-ups, traced AC) | review | ~25 lines/cycle |

Keep folders after merge. `LESSONS.md`: add a line only when a mistake class recurs on a different feature.

## 8. Multi-harness

- One authored source (e.g. Claude Code: `.claude/agents`, `.claude/skills`, hooks). A generator emits other formats; generated files are committed, never hand-edited, with a `--check` mode for staleness.
- `AGENTS.md` is the single instruction file; `CLAUDE.md` = `@AGENTS.md`.
- Mapping (Claude Code → OpenCode): skills → `.agents/skills/`; agents → `.opencode/agents/` (tools → deny-by-default permissions; `maxTurns` → `steps`); commands → `.opencode/commands/`; hooks → `.opencode/plugins/*.js` (`tool.execute.before` throws to block); worktree tool → `git worktree add` + workdir.
- No analog → skip: per-agent model/effort, skill preload (replace with "load skill X first"), output style, permission settings.
- **Overlay:** harness-only settings live next to the generator, never in generated files: per agent `mode` (user-invocable or subagent), `model`, dispatch allowlist (`task`), `export: false`; rules appended to every agent or to one. Local-model failure modes (invented requirements, unbacked claims, artifacts outside the feature folder, green-first tests, guessed task files) become overlay rules, found by the eval agent.
- On local models all stages run on one model; fewer stages per run and smaller slices matter more. Machine setup: [`../opencode/README.md`](../opencode/README.md).

## 9. Design factors

1. Narrow stages, cheap dispatcher, model sized per stage.
2. One worktree verified first (top historical failures: work on main; each stage making its own worktree).
3. Behaviours before code: limits, misuse, failure become pass/fail checks.
4. Implementer writes tests first; independent agent hardens; fresh-context agent grades. Fixer never grades itself.
5. Reuse before building (hand-rolled security/platform code = costliest defects).
6. Tag-driven re-cycles: style fix never pays for reimplementation.
7. Deterministic work in scripts and hooks; LLM only for judgment.
8. Context is the scarce resource: short agent files, preloaded shared skills, capped artifacts and reports, summary-only output, targeted reads (search + line ranges).
9. Slice, don't scale: long runs die on context/rate limits, not test time.
10. Guard in hooks, not prompts: holds for every agent and model, costs no tokens.
11. Learn across features via `LESSONS.md`, bounded.
12. Human merge; autonomous merge only opt-in (backlog-runner), into local main, verify green, never push.
13. Bounded stages: turn caps from measured runs; a cap hit is a reported, resumable stop.
14. Measure, then change one thing: metrics snapshot before/after; keep a change only if the target metric improves and verdicts don't get worse.
15. Every control has a reason and a removal condition (control register); prune controls built for old model failures.
16. **Ratchet, never block on history.** Quality gates fail only new or worse debt against committed baselines, so they can be strict (CRAP 10, similarity 0.8) from day one while old debt is paid down slice by slice.

## 10. Practice checklist

Use when re-validating against current best practices. Mark applied / partial / not applied.

| Practice | Factory mechanism |
|---|---|
| Plan before code; split into steps | intake spec/plan, slices |
| Skip AI for trivial tasks | trivial bypass |
| Short persistent instruction index | `AGENTS.md` ~40-60 lines |
| Skills separate from agents | agents = goal/flow, skills = how-to |
| Route models by complexity; effort per task | per-stage model/effort |
| Subagents for context isolation; fresh-context review | stage per subagent |
| Failing test first; runnable check + evidence | TDD loop, verify PASS/FAIL |
| Compact test output; logs to file | verify runner |
| Diffs, not rewrites; targeted reads | edit tool, line-range reads |
| Deterministic steps in hooks | format + guard hooks |
| Input/output safeguards on tool use | guard taxonomy |
| Secret scanning pre-commit | shared rule file |
| Save gained knowledge | `LESSONS.md` |
| Output/context proxies | RTK, Headroom |
| Code index (AST / LSP) | optional: harness code-intelligence (LSP) plugin |
| Bounded subagents | turn caps + stop conditions |
| Native deny rules besides hooks | `permissions.deny` |
| Least-privilege subagent tools | tool lists per stage |
| Prompt-cache TTL for subagents | per-stage cache TTL + `subagentPromptCacheTtl: "1h"` |
| Unattended-run controls | `permissions.denyInsteadOfPrompting` (user/managed scope only: set in `~/.claude/settings.json`, ignored in project settings), `blockWritesOutsideWorkingDirectories`, `maxTurns`, headless `claude -p --agent backlog-runner --max-budget-usd <n>` (limit hit exits with error); `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`, or `claude -p` cuts off background orchestrators after 10 idle minutes |
| Model aliases resolve to the intended generation | `sonnet` / `opus` mean 5.6 from Claude Code v2.1.354; pin that or newer in every image; the eval records version and models per run |
| Resume after usage limit, not re-run | harness auto-continue + resumable `E003` |
| Measure harness usage | metrics script |
| Evals from 20-50 real failures, one change at a time | eval case set + metrics compare |
| Handoff budget (<= ~4 per slice) | dev -> qa -> review = 3; measure before adding stages |
| Control register (reason + removal condition) | table in the project's factory doc |
| Deterministic quality gates (CRAP, duplication, mutation) | `verify crap dry mutate` ratchet |

## 11. Validation invariants

Run after any factory change.

| # | Invariant |
|---|---|
| I1 | No stage agent creates a worktree |
| I2 | Orchestrator Step 0 precedes all stages; hard-stops on main |
| I3 | Every stage preloads the shared stage skill; intake/dev/qa/review preload behaviour-testing and ub-mode |
| I4 | Agent frontmatter parses; model/effort match section 3 |
| I5 | Spec template has Behaviours with all four categories |
| I6 | Verify runner exits 0 on clean checkout, one line per step |
| I7 | Reports carry error codes + verify evidence |
| I8 | No stage or orchestrator commits, merges or pushes; only backlog-runner / `merge-worktree.sh` merge (see I21) |
| I9 | `CLAUDE.md` is only `@AGENTS.md` |
| I10 | Reuse-first appears at intake, dev, review |
| I11 | Guard blocks/warns; every secret rule has a positive and negative test |
| I12 | Generated harness exports are current (`--check`) |
| I13 | Format hook configured once and silent on non-matching files |
| I14 | Every stage has a turn cap and cache TTL; orchestrator maps a cap hit to `E003` |
| I15 | dev stop gate wired in project settings (`SubagentStop`, matcher `dev`), blocks by JSON; silent when `stop_hook_active` or on main |
| I16 | Native deny rules present (incl. `rtk` prefixed, `PowerShell(...)` and refspec `*:main*` / `*+main*` variants) |
| I17 | review/intake have no source-edit tool |
| I18 | Task board written only by the orchestrator; Done only after an approved last slice |
| I19 | Worktrees based on local main (`baseRef: head` + ancestor check) |
| I20 | intake writes `## Design`; review lists `## Follow-ups` and traced AC |
| I21 | backlog-runner and merge script never push; never merge red verify, wrong base, dirty main, or a target that is not on main |
| I22 | G9 blocks review/intake writes outside the artifact folder; pre guard hook has `onFailure: block` |
| I23 | `.gitignore` covers `.verify-logs/`, `.claude/worktrees/`, `.claude/settings.local.json` |
| I24 | Quality gates ratchet, never block on history: `QUALITY_ALL=1 verify crap dry` PASS on main; baseline keys name fns, not line numbers |
| I25 | G9 ignores heredoc bodies (quoted, or unquoted without command substitution) but scans lines after the terminator |
| I26 | A change never judges itself: `merge-worktree.sh` refuses a branch whose gate files (`gate_paths`) differ from main unless a person approves; baselines may only shrink |
| I27 | No guard installed → the factory pre hook blocks; no instruction uses the shared git stash by position |
| I28 | The container launcher mounts no host path and never the Docker socket, leaves no remote in the clone, passes the token by name to the model run only, and reaches the network only through the allowlist proxy; `fetch.sh --apply` judges gate files by main's `merge-worktree.sh`, never the fetched one, and runs no fetched code |
| I29 | Stages never run the full gate; the orchestrator runs it once, as its last step before the report; `runner_merge.sh` runs `verify all` again before every merge (cached when nothing changed), because an approved review does not prove the gate; it also lists changed files outside the task's `Touches:` (report only) |
| I30 | review reads uncommitted and untracked work (`git diff --merge-base main` + `git status`), because stages never commit |

## 12. Evals and control register

- **Evals:** collect 20-50 past runs that failed or needed a human fix (task, base commit, expected outcome). After each harness change, re-run a sample and compare metrics snapshots; revert changes that don't improve the target metric.
- **Reviewer eval:** finished changes with one planted defect each, plus clean controls, through the review stage alone: recall and false-flag rate. First-pass approval says nothing without it. See [`../factory-eval/README.md`](../factory-eval/README.md#reviewer-eval).
- **Control register:** one table row per control: control, observed failure it fixes, removal condition. Re-check on every model upgrade, with the template unchanged as the control arm (`eval.sh --template-ref <rev>`), so a model effect is not booked as a template effect. Examples: CRAP/dry ratchet (removal: baselines empty and no `NEW` fail over ~20 runs → plain thresholds); hook paths via `${CLAUDE_PROJECT_DIR}` (never remove).

## 13. Build order (new project)

1. `AGENTS.md` + `CLAUDE.md` pointer.
2. Verify runner for the stack (format, build, per-suite tests, touched-suite detection).
3. Secret rules + pre-commit + guard hook with tests.
4. Artifact templates + `LESSONS.md`.
5. Shared stage skill + behaviour-testing skill.
6. Stage agents, then orchestrator; task board (`backlog init`) + `GOAL.md`; backlog-runner once single runs are reliable.
7. Format hook; quality gates (crap/dry/mutate + baselines) + ub-mode skill; dev stop gate; native deny rules.
8. Optional: exporter for other harnesses.
9. Metrics script; record a baseline snapshot.
10. Control register; run invariants; record date and changes in a change log.

## 14. Change log

- Initial generalization.
- Backlog.md task board (orchestrator-only writes, AC trace, follow-ups, state doc, archive), Design moved to intake, qa skipped for `small`, full suites only on the last slice, cheapest-model dev for `[style]` re-cycles, worktrees from local main + `ExitWorktree keep`, verify PASS cache, `backlog-runner` + `merge-worktree.sh`, `GOAL.md`, OpenCode overlay + `opencode-eval`.
- Fixes from a periodic setup review (local log, not published): template `.gitignore`, `merge-worktree.sh` targets the owning repo and requires main, backlog-runner `Agent(orchestrator)` + JSON paging, guard G9 + `onFailure: block`, I8 merge exception, invariants I22-I23. Skipped: dev `autoCompactWindow` (peak context 119k < 150k), `blockReadsOutsideWorkingDirectories` (review cites dependency sources outside the repo).
- ub-mode skill preloaded by all stages (attack the premise, behaviour-not-implementation tests, no compiler silencing, data shape first), ratcheted quality gates `crap`/`dry` (in `all`) and `mutate` (opt-in) via `tools/quality/`, glossary, guard hook paths via `${CLAUDE_PROJECT_DIR}`, G9 ignores heredoc bodies, invariants I24-I25.

## Optional Codex export

Claude remains the factory source of truth. Run [`tools/export-codex.py`](../templates/factory/tools/export-codex.py) in an instantiated project to generate native Codex agents, skills, and project hooks. See [adapter setup and limits](../templates/factory/tools/codex/README.md); [`codex/`](../codex/README.md) contains only the general user setup.

- Parallel backlog-runner (independence gate, `Touches:`, state/cost logs, reflection), `backlog-refinement` agent, `runner_merge.sh` + gated `merge-worktree.sh` (commit-msg check, changelog normalise, lock-retry removal), append-only review log (`persist_review.py`), capacity-envelope `## Limits` (behavior-testing §1b), DEFER gates, loosened-test check, test-need rule, project guard/format hooks, settings allow/deny. Left project-specific: poetry/pre-commit gate, bump-version/pre-release skills.
- `tools/prune-worktrees.sh` (dry-run default; clean + merged/squash-merged worktrees, empty orphan dirs, contained branches; `--min-age-hours`); backlog-runner prunes at start and end. First run removed 41 empty leftover dirs (Windows lock after Claude Code agent-worktree cleanup).
- Safety fixes from a setup review: merge refuses edited gate files (exit 6), factory guard hook fails closed when no guard is installed, red-test proof uses a patch file per worktree instead of the shared stash, guard resolves implicit pushes and credential reads by any reader, RTK wrapper never auto-allows a credential path, invariants I26-I27. `[style]` re-cycles run dev on its default model at low effort instead of the cheapest model.
- Guard matches `env` / `printenv` by command position (text like `'a|env|b'` passes), guard hook timeout 30 s, `[style]` re-cycles report `Red: n/a` and review keeps the slice's earlier red proof.
- Optional container launcher `tools/sandbox/` (`run.sh`, `fetch.sh`; `tools/sandbox` is a gate path), tested by `factory-eval/sandbox-eval.sh` (default mode and one `--live` run), invariant I28. See [decisions.md](decisions.md#9-a-container-for-unattended-runs).
- Opus / Sonnet 5.6 and lessons from long unattended runs: dev effort `medium` (high on `large`); short but complete sentences instead of clipped fragments; reports never drop failures; one full gate per task in the orchestrator; review diffs the working tree; dev stop gate moved to `SubagentStop` in settings with a JSON block; verify runner with step lock, FAIL memo, suite timeout and optional test selector; commit hooks run in the worktree before main is touched; wall budget; mandatory `Slices:` line; `support` mode `unblock`; Claude Code 2.1.357 in both images, invariants I29-I30. Port `tools/verify.sh` changes by hand in existing projects: its slots are filled there. From the first eval on 5.6: a limit counts as tested when both sides of its boundary are (a missing third value no longer opens a fix cycle), stages send independent calls in one message, a step without a tool reports `SKIP` instead of `PASS`, `TEST_FILES` works without a selector, and the eval checks that the dev stop gate ran.
