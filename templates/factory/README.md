# Dark factory templates

Stack-agnostic starting set for the pipeline in
[`../../docs/dark-factory.md`](../../docs/dark-factory.md). Stack parts replaced by `<SLOT:...>`.

Claude Code is the source of truth. OpenCode and Codex support is generated only when requested; their global config folders contain general setup.

## Contents

| Path | Role |
|---|---|
| `.claude/agents/{orchestrator,intake,dev,qa,review}.md` | Stage agents: model/effort, `maxTurns`, 1 h cache TTL, least-privilege tools; intake writes the `## Design`; orchestrator runs the one full gate per task and owns Backlog status |
| `.claude/agents/backlog-runner.md` | Milestone autopilot (main thread: `claude --agent backlog-runner`): independent tasks (dependency + `Touches:` + hot-spot gate) run in parallel → orchestrator → `tools/runner_merge.sh` → local main; resumes via `.verify-logs/backlog-runner/state.md`; factory reflection every 10 merges. Never pushes |
| `.claude/agents/backlog-refinement.md` | Board-only agent (worktree): creates tasks for empty milestones (with `Touches:`), prioritises, grooms, archives finished milestones. Runner merges its worktree |
| `.claude/agents/triage.md` | Standalone triage (user-invoked: `claude --agent triage`; not dispatched): `bug <report>` reproduces + root-causes one defect/incident (repro-first story); `state [scope]` reviews the whole project state (board, pipeline logs, red gates, baselines, drift, open questions) and ranks every open topic. Writes only `docs/triage/`; board read-only, `backlog-refinement` turns ready stories (and the worst ratchet-baseline entries) into tasks |
| `.claude/agents/factory-maintainer.md` | Standalone factory maintenance (user-invoked: `claude --agent factory-maintainer`; not dispatched): works in the current repo: `reflect <file>` applies the reflection points of that file (e.g. from `logs/reflection/`), `new` generates the factory from this template into the repo, `sync <factory-path>` adapts applicable changes from that factory. Edits only `.claude/`, `tools/`, `.speckit/` in a worktree; ledger `logs/factory-maintainer/ledger.md`; never commits or merges |
| `.claude/agents/opencode-eval.md` | Optional: runs one task through the OpenCode orchestrator on a local model, grades it, writes `.speckit/evals/` |
| `.claude/agents/architect.md` | Standalone architect (user-invoked: `claude --agent architect`; not dispatched by orchestrator/runner): `document` / `design <topic>` / `adr <decision>` / `check` drift. Writes only `ARCHITECTURE.md`, `docs/architecture/`, `docs/adr/` |
| `.claude/skills/architecture-doc/SKILL.md` | ARCHITECTURE.md layout (purpose, C4 context/containers/components, codemap, flows, data/state, invariants, ADR index), Mermaid rules (C4-styled `flowchart`, `sequenceDiagram`, `stateDiagram-v2`, `erDiagram`, ≤ ~15 nodes), evidence from code, ADR format, drift check |
| `.claude/agents/analyst.md` | Standalone PO/BA (user-invoked: `claude --agent analyst`; not dispatched): `elicit` / `stories` / `answer` / `feedback` / `update` / `record` / `goal`. Writes only `docs/requirements/`, `docs/product/`; board read-only, hands ready stories to `backlog-refinement` |
| `.claude/skills/requirements-analysis/SKILL.md` | Discover → elicit (example mapping) → specify (R<n>, stories, AC mapped to happy/limit/misuse/failure) → NFR table → ambiguity smells → split patterns → MoSCoW/WSJF → Definition of Ready → traceability + change log |
| `.claude/skills/stakeholder-comms/SKILL.md` | Stakeholder map + decider, batched questions with defaults, sourced answers with confidence, decision log, status updates, feedback format, meeting notes → decisions/actions |
| `.claude/agents/devops.md` | Standalone devops/SRE (user-invoked: `claude --agent devops`; not dispatched): `ci` / `container` / `infra` / `deploy` / `release` / `slo` / `alerts` / `runbook` / `incident` / `postmortem` / `audit`. Non-doc changes in an `ops-<slug>` worktree; local/offline checks only, never applies, deploys or pushes |
| `.claude/skills/delivery-ops/SKILL.md` | CI (honest merge signal, SHA-pinned actions, least privilege, OIDC), build-once artifacts, containers, IaC plan review + guardrails, config/secrets by name, deploy strategies + rollback, expand/contract migrations, release, review checklist |
| `.claude/skills/reliability-ops/SKILL.md` | SLIs/SLOs + error-budget policy, observability, multi-window burn-rate alerts (page needs a runbook), runbook template, incident roles, blameless postmortems, readiness checklist |
| `.claude/agents/security.md` | Standalone AppSec (user-invoked: `claude --agent security`; not dispatched): `threat-model` / `audit` / `deps` / `secrets` / `review`. Defensive only; writes only `docs/security/`; findings → backlog stories |
| `.claude/skills/threat-modeling/SKILL.md` | Shostack 4 questions, Mermaid DFD with trust boundaries, STRIDE per element, abuse cases → `misuse` behaviours, L×I rating, mitigations as AC/limits |
| `.claude/skills/security-audit/SKILL.md` | Recon first, OWASP Top 10 / API checklist, secrets (redacted), deps with CVE reachability + supply chain, CI/container/IaC, refutation pass, severity capped at demonstrated impact, report format |
| `.claude/agents/technical-writer.md` | Standalone technical writer (user-invoked: `claude --agent technical-writer`; not dispatched): `flow <journey>` / `table <topic>` / `diagram <topic>` / `compress <file>` / `check`. Non-prose, actionable only (flows, arrows, tables, lists, Mermaid), caveman-ultra terse; every write gated by a fact ledger (`meaning: N/N`, inferences tagged) and `tools/docs/doc_lint.py` (`violations: 0`). Writes only `docs/flows/`, `docs/reference/` (+ files the user names) |
| `.claude/agents/support.md` | Standalone hands-on support (user-invoked: `claude --agent support`; not dispatched): runs what the other agents stop at with "needs user" (installs, env checks, local runs, containers, git ops on request); hands back exact CLI only for human-only steps (login, GUI, secrets); `as <agent>` impersonates another agent with its skills and tool limits; per-request `on main` override; `unblock` clears what stopped the last runner run; hard stops for prod/destructive actions. Claude-only (no OpenCode export) |
| `.claude/agents/ux-acceptance.md` | Standalone UI/UX acceptance (user-invoked: `claude --agent ux-acceptance`; not dispatched): runs the app from local main in Playwright (throwaway credentials, optional adb phone), checks the whole app against `GOAL.md`/requirements/CHANGELOG/`docs/limits.md`, measures load/interaction budgets (headless = proxy), writes accept/reject verdict + ranked findings to `docs/ux/`. Never edits code or the board |
| `.claude/skills/structured-docs/SKILL.md` | Form picker (content shape → list/table/flow/diagram), actionable rules (verb + exact object, actor, recovery per failure), caveman-ultra rules with never-drop meaning carriers (negation, modality, conditions, actor, numbers, order, exact strings), flow/table/list/arrow/Mermaid formats, meaning validation (ledger with origin → map → back-translate → ambiguity pass → lint → verdict), drift check || `tools/docs/doc_lint.py` | Water-wording lint for structured docs: filler/hedge/pleasantry/article words, banned phrases, multi-sentence lines, lines/cells > 15 words; ignores code + verbatim strings; `--source` prints compression `words: a → b (-N%)`. Exit 1 on violations |
| `.claude/skills/pipeline-stage/SKILL.md` | Shared stage rules: worktree, artifacts, compact output, stop conditions, report |
| `.claude/skills/behavior-testing/SKILL.md` | Behaviours (happy/limit/misuse/failure), TDD loop, testable design, harness map |
| `.claude/skills/ub-mode/SKILL.md` | Engineering discipline: make it work / make it right (CRAP ≤ 10, no dup ≥ 0.8, mutation survivors, premise attack) / practice; preloaded by intake/dev/qa/review |
| `.claude/hooks/dev-stop-verify.sh` | dev stop gate, registered as `SubagentStop` (matcher `dev`) in `.claude/settings.json` (blocks once): `verify.sh test-touched` must pass, and the dev run's transcript must show a red test step (`tools/factory/red_evidence.py`) or the report a `Red: n/a -- <reason>` line; review blocks a missing `Red:` line |
| `.claude/commands/merge-worktree.md` | User-triggered squash-merge + worktree cleanup |
| `.claude/settings.json` | Native `permissions.deny` (destructive git, `rm -rf` root, `.git/` edits, secret reads); `worktree.baseRef: head` (worktrees from local HEAD, not `origin`); blank commit/PR attribution; dev stop gate; short-reply reminder in remote sessions |
| `tools/verify.sh` | Summary-only verify runner skeleton: `test-touched`, PASS cache per git tree hash, timing log, `shutdown`, tree stamp after a green `all`; step lock (`WAIT`/`BUSY`), FAIL memo for test steps (`FAIL_MEMO_STEPS`: only steps whose inputs are all in the tree), suite timeout, optional test selector `tools/factory/test_select.sh` (contract in the header, none shipped); quality slots `crap`, `dry` (in `all`), `mutate` (opt-in) |
| `tools/quality/` | Slot: pinned crapper/dryer/mutator Docker image + `gate.py` ratchet vs `baseline/` (new/worse = FAIL; `QUALITY_UPDATE=1` shrinks only) |
| `tools/merge-worktree.sh` | Squash-merge a worktree branch into the repo that owns it (from git common dir); refuses target not on main, dirty main, wrong base, bad commit message; normalises changelog, commits pending work, runs the commit hooks in the worktree, runs optional `tools/merge-gate.sh` (red or rewriting files = refuse; env `MERGE_GATE_MISSING` = steps the tree stamp does not prove), retries worktree removal on Windows locks. Refuses (exit 6) a branch that edits gate files (`gate_paths`: verify runner, merge scripts, `tools/quality/`, `.claude/`, ...) unless a person sets `MERGE_ALLOW_GATE_CHANGES=1`; baselines may only lose lines |
| `tools/runner_merge.sh` | One-shot runner merge: `persist_review check` → wip commit → merge main → changelog normalise → `verify.sh all` (steps proven on this tree are cached) → `merge-worktree.sh` → state/cost rows + leftover-dir prune. Prints changed files outside the task's `Touches:` list (report only). Exit 5 conflict, 4 red gate or commit hook, 3 main dirty, 2 precondition (also no `Slices:` line in `plan.md`), 6 gate files changed |
| [`tools/sandbox/`](tools/sandbox/README.md) | Optional container launcher: runs `backlog-runner` unattended in Docker (isolated clone in a volume, egress through an allowlist proxy, no host mounts); a person fetches the result with `fetch.sh`. Nothing else depends on it |
| `tools/prune-worktrees.sh` | Prune stale `.claude/worktrees/` entries: dry-run default, `--apply`; removes only clean worktrees whose branch adds nothing to main (ancestor or squash-merged), empty orphan dirs, contained branches; `--min-age-hours` keeps live ones; lists the rest as HUMAN |
| `tools/factory/` | `persist_review.py` (append-only `review.md` log, cycle cap + `--override`), `changelog_normalize.py` (merge duplicate `###` groups), `to_lf.py` (LF on write), `tree_stamp.py` (tree-hash proof that `verify.sh all` passed; `missing` lists the gate steps still to run), `red_evidence.py` (test-first proof for one dev run, from its transcript), `touches_check.py` (changed files a task's `Touches:` list does not cover) |
| `tools/git/check_commit_msg.py` | Commit-message rule (non-empty subject on main, no AI attribution); wire as commit-msg hook |
| `.claude/hooks/guard.sh`, `format-code.sh` | Guard wrapper (project `tools/guard/guard.py`, else the user-scope guard; neither → every guarded call is blocked) and PostToolUse LF/format hook |
| `tools/export-opencode.py`, `tools/opencode-guard.js.tmpl`, `tools/opencode/` | Optional OpenCode export: `.claude/` → `.opencode/` + `.agents/skills/`; overlay `agents.json` (mode/model/`task` allowlist/`export`) + `agents/_all.md`, `<name>.md` (extra rules for local models); `--check` for staleness |
| [`tools/export-codex.py`](tools/export-codex.py), [`tools/codex/`](tools/codex/README.md) | Optional Codex export: `.claude/` → project `.codex/agents/`, factory hooks/worker, and `.agents/skills/codex-*`; model overlay, `--check`, `--dry-run`; no global installation |
| `tools/opencode-eval-summary.py` | Summarizes an `opencode run --format json` event log (stages, durations, tokens) for `opencode-eval` |
| `backlog/config.yml`, `backlog/docs/doc-001 - App-State.md` | Backlog.md board (`backlog` CLI); state doc updated when a milestone completes |
| `.gitignore` | Ignores `.verify-logs/` (else the PASS cache key changes every run) and `.claude/worktrees/` (else merge sees a dirty main); merge into an existing one |
| `.worktreeinclude` | Gitignored local files copied into each new worktree (slot; e.g. test env files verify needs) |
| `docs/limits.md` | App-wide limits registry (LIMITS approach): one row per limit constant -- value, dim (shape/size/count/rate/cost/latency/throughput/memory/concurrency/retention), boundary, over-limit outcome, defined in, test, task; `## Budgets` for perf targets without a constant. Flow: architect `limits` sets app envelope → intake reuses constants in `plan.md` `## Limits` → dev registers new rows same change → review blocks drift → `verify.sh limits` gates → architect `check` audits |
| `tools/quality/limits_check.py` | `limits` gate: registry ↔ non-test source constants (multi-language; literal values compared), limit-named constants (`MAX_*`, `*_LIMIT`, `*_TIMEOUT*`, ...) must be registered, `Test` file must exist, plan rows registered, no duplicates, `unbounded` needs `-- reason`. Source globs = `<SLOT:limits-source>` |
| `GOAL.md` | Product goal, anti-goals, decision test; backlog-runner and OpenCode agents validate decisions against it |
| `tools/factory-metrics.py` | Per-stage turns/context/cache/time from transcripts (`--json` for evals) |
| `.speckit/TEMPLATES.md`, `.speckit/LESSONS.md` | Artifact formats + caps; cross-feature lessons |

Not in this folder: the guard (`claude/guard/` + `claude/security/` of this repo). Copy both into the project's `tools/` (step 1), or install them at user scope (`claude/README.md`); with both, each call gets both checks. G9 keeps review/intake writes inside `.speckit/`. Assumed at user scope: Context hygiene rules (`claude/CLAUDE.md`, `opencode/AGENTS.md`), RTK.

**Warning:** `opencode-eval` runs `opencode run --auto`, which skips every permission prompt, and local models follow injected instructions easily (from task text, files, tool output). Run it only in a throwaway worktree or container, on a trusted backlog.

**Unattended runs:** on the host, `claude --agent backlog-runner` acts with your own user's rights; the guard and deny rules check single commands but do not limit what a command can reach. That stays the normal way. For runs you do not watch, [`tools/sandbox/`](tools/sandbox/README.md) is an option that runs it in a container; read its limits first.

**Claude Code version:** v2.1.354 or newer: from there the `sonnet` and `opus` aliases mean the 5.6 models, which the effort levels here are set for.

**Data retention:** `opus` (high-priority intake, large reviews, backlog-runner reflection) is Opus 5.6, which needs 30-day data retention. An organization with [zero data retention](https://code.claude.com/docs/en/zero-data-retention#model-availability-under-zdr) that is not cleared for it sets `ANTHROPIC_DEFAULT_OPUS_MODEL=claude-opus-5-5`; otherwise those stages are refused.

## Instantiate

1. Copy `claude/guard/` and `claude/security/` into the project's `tools/`, then `templates/factory/` into the project root (keep paths). Add the stack's own test/lint config to `gate_paths` in `tools/merge-worktree.sh`.
2. Fill every slot: `grep -rn "<SLOT:" .claude tools .speckit`.
   - `<SLOT:project>` name; `<SLOT:source-globs>`, `<SLOT:test-globs>`; `<SLOT:factory-template-path>` in `factory-maintainer.md` (local path of this `templates/factory/`).
   - `tools/verify.sh`: format/build/test commands, error regex, path → suite map.
   - `behavior-testing` §3-4: clock abstraction, core module, external deps, harness table.
   - dev/review: architecture rules, domain skills, review checklist, quality gates (or delete the line).
   - ub-mode: `<SLOT:compiler-silencing>` in `.claude/skills/ub-mode/SKILL.md`, dev, review; `<SLOT:crap-cmd>`, `<SLOT:dry-cmd>`, `<SLOT:mutate-cmd>` in `tools/verify.sh`; `tools/quality/` (pinned tools + `gate.py` + `baseline/`). No quality tooling → delete the `crap`/`dry`/`mutate` steps and the dev/qa/review gate lines.
   - Backlog: `<SLOT:task-prefix>` in `backlog/config.yml` and the orchestrator's ID regex; `GOAL.md`; `docs/limits.md` example rows; `<SLOT:limits-source>` in `tools/quality/limits_check.py` + `verify.sh` limits scope.
   - OpenCode (optional): `FORMATTERS` in `tools/export-opencode.py`, then `python tools/export-opencode.py`.
   - Codex (optional): review `tools/codex/agents.json`, then `python tools/export-codex.py`; see [setup and limits](tools/codex/README.md), configure `.codex/factory.json`, and review project hooks with `/hooks`.
   Optional: not running the backlog-runner unattended in Docker → delete `tools/sandbox/`. Using it → fill its Dockerfile toolchain slot and check with `bash tools/sandbox/run.sh --check` ([README](tools/sandbox/README.md)).
   Not using Backlog.md → delete `backlog/`, `backlog-runner.md` and the Backlog sections of orchestrator/pipeline-stage.
3. Add a short `AGENTS.md` (+ `CLAUDE.md` = `@AGENTS.md`) naming `tools/verify.sh` and the pipeline. Optional, if you keep a cross-project knowledge vault: set env `VAULT_DIR` to its root and add the pointer line `Cross-project knowledge: $VAULT_DIR/INDEX.md (read-only; propose via inbox/).` (repos where `CLAUDE.md` = `@AGENTS.md`: put it in `AGENTS.md`). No `VAULT_DIR` → skip; backlog-runner then writes no vault proposals.
4. Check: `bash tools/verify.sh` exits 0 on a clean checkout; run one small feature
   through the orchestrator (`Use the orchestrator agent to run <ID>`); `python tools/factory-metrics.py` shows the stages.
   Merge: `/merge-worktree <branch>` from a new session on `main`, or let `backlog-runner` do a whole milestone.
   Suite takes minutes → write `tools/factory/test_select.sh`, and group tests that pay a slow start each into about one entry point per core; collect coverage only for the `crap` step.
5. Size `maxTurns` from your first ~10 runs (dev ≈ 2× its average turns).

## Keep in sync

Updating an existing project: `tools/verify.sh` holds filled slots, so port its changes by hand; the rest of `tools/` can be compared file by file (`factory-maintainer sync`).

Source of truth for behaviour is the working project factory; these templates
follow it. After changing the project factory, port generic changes here.
Before releasing a template change, run the end-to-end eval (`factory-eval/` in the repo that holds this template). `tests/test_factory_templates.py` checks the invariants (stages present,
`maxTurns` + cache TTL, dev Stop gate, read-only review, stop conditions, deny rules,
Backlog writes only in the orchestrator, intake Design section).
