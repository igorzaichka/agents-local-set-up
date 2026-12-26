# Speckit artifact templates

All `.speckit/<slug>/*.md` files are pipeline artifacts, not prose docs -- write them **short**: bullets in plain, complete wording, `file:line` refs, no restating what a prior stage already confirmed, no multi-paragraph rationale. These files exist to hand context between agents cheaply, and every later stage re-reads all of them in full, so verbosity here compounds.

Hard caps (soft-fail if you must exceed, but justify why in one line -- if you exceed by more than ~50%, you almost certainly restated something a prior stage/round already said; trim it, don't justify it):

| File | Cap |
|---|---|
| `spec.md` | ~35 lines (Behaviours list included) |
| `plan.md` | ~15 lines + `Design` (≤5 bullets small, ~30 lines medium/large) + `Rollback` when required |
| `tasks.md` | 1 line/task |
| `session-continuation.md` | ~30 lines |
| `findings.md` (per stage entry) | ~15 lines |
| `review.md` (per cycle) | ~25 lines |

## Error codes (all stages)

`[E001]` build · `[E002]` tests · `[E003]` timeout · `[E004]` artifact/worktree/input -- prefix the stage report. Full rules: `.claude/skills/pipeline-stage/SKILL.md`.

## spec.md (written by `intake`)

```markdown
# Spec: <slug>

Task: <ID> | none

## Requirements
- <bullet requirement>
- AC<n>: <Backlog acceptance criterion, verbatim>
- Supersedes: <ID> Bn -- <why> (only when loosening another task's test; orchestrator updates that AC)

## Behaviours (Given/When/Then -- see .claude/skills/behavior-testing)
- B1 [happy] Given <state>, When <action>, Then <observable outcome>
- B2 [limit] Given <n-1 / n / n+1 / window edge> ...
- B3 [misuse] Given ..., When <bad input / wrong order / double call>, Then <rejected, state unchanged>
- B4 [failure] Given <dependency throws/times out>, When ..., Then <fail-safe outcome>
- <category with nothing to test: `[limit] none -- <why>`>

## Out of scope
- <bullet, or "none stated">
```

## plan.md (written by `intake`)

```markdown
# Plan: <slug>

Complexity: small | medium | large
Existing solutions checked: <libraries/plugins found (official first) -> use X | none suitable because Y>
Slices: S1 (all) | S1: <scope> -- B1,B2 ; S2: <scope> -- B3,B4 (small: always S1 (all); else each ≤ ~8 behaviours, ≤ ~5 files, independently green)

## Approach
- <bullet: key design/architecture decisions>

## Design (dev implements as written)
- Files: <path -- role, per slice>
- Types: <Type.member(signature) -- purpose; logic location pure core / I/O / UI layer>
- State/data flow: <owner -> callback/event/stream -> listener>
- <SLOT:stack-areas -- e.g. UI: component tree + keys, layout/theme values; API: METHOD /route, req/res fields, err -> status, trait + fake, additive columns>
- Mirror: <existing file pattern to copy>
- Glossary: <term> -- <meaning> (optional; dev copies it to the project glossary)

## Limits (capacity envelope -- behavior-testing §1b; or `Limits: none -- <why>`)
| Boundary | Dim | Constant = value | Enforced at | Over limit | B |
|---|---|---|---|---|---|
| <fetch/call/send/write/fn fed by outside data, or perf-critical op> | shape/size/count/rate/cost/latency/throughput/memory/concurrency/retention | <MAX_X = n, or unbounded -- why> | <fn> | reject/clamp/drop+log/defer | B<n> |

## Rollback (only for an irreversible or hard-to-undo change: data migration or backfill, public interface/contract change, auth, deployment order; otherwise delete the whole section)
- Deploy order: <steps> ; compatibility window: <which old and new versions must work together, how long>
- Data recovery: <backup or reverse step for changed data>
- Rollback command: <exact command or revert step>
- Point of no return: <step after which rollback no longer works, or none>

## Testability seams
- <clock/random injection, pure-core extraction, fakes for external deps -- or "none">

## Open decisions
- <bullet: ambiguity dev must resolve and record, or "none">
```

## tasks.md (created by `intake`, checked off by later stages)

```markdown
# Tasks: <slug>

- [ ] intake
- [ ] dev
- [ ] qa
- [ ] review
```

## session-continuation.md (written by `dev`)

```markdown
# Dev: <slug>

## Files
- new: <path> -- <one clause>
- modified: <path> -- <one clause>
- removed: <path> -- <one clause>

## Behaviour -> test
- B1 -> <TestClass.B1_Name> (red->green)
- <ID not covered -> why>

## Decisions
- <bullet: only non-obvious calls a reviewer needs to know>

## Open / deferred
- <bullet, or "none">

## Verify
- <tools/verify.sh PASS/FAIL lines>
```

## findings.md (appended by `dev`, `qa` -- newest entry on top, separated by `---`)

**Cycle 1 (first pass through dev/qa):**

```markdown
## <stage> -- cycle 1

Fixed:
- file:line -- issue -> fix

Flagged (not fixed):
- file:line -- issue

Traceability (qa only): B<n> -> test added/strengthened

Status: build/format clean|issues; tests X/Y pass
```

**Cycle 2+ (re-runs after changes-requested):**
After cycle 1, add a Summary section at the top of findings.md (before any Cycle 2 entries). This allows subsequent stages to read a compressed view instead of re-reading all prior findings.

```markdown
## Summary (cycles 1+N)

Fixed (all cycles): N style issues, M logic issues
- <brief list of key items, OR "see cycle entries below">

Remaining: P blocking issues
- <prioritized list of unresolved items>

Retry reason: [style|logic|coverage]
Notes: <any context helpful for re-run decision>
```

Then append cycle entries as before:

```markdown
## dev -- cycle 2

Fixed:
- file:line -- issue -> fix

Flagged (not fixed):
- file:line -- issue

Status: build/format clean|issues; tests X/Y pass

---
```

**Format guidance:**

- Do not restate "verified clean" for things that simply had no findings -- omit the section instead
- Absence of a section means stage found no issues
- Summary section **optional for cycle 1**, **required on any cycle 2+** (saves 30-50 lines per re-read on downstream stages)

## LESSONS.md (repo-wide, appended by `dev`/`review`, read by `intake`/`dev`)

Rolling cross-feature memory, capped at ~20 lines total -- not per-feature. Only add a line when the *same class* of mistake gets flagged a second time across different features; first occurrence is normal, not a pattern. When adding past the cap, prune the oldest/least-relevant line rather than growing unbounded.

```markdown
# Lessons

- <one line: recurring mistake -> the rule that avoids it>
```

## review.md (appended per slice + cycle by the orchestrator via `tools/factory/persist_review.py add`, never overwritten; `review` only returns the report body)

File = `# Review log: <slug>`, then per entry `---` + `## S<k> cycle <n> -- Verdict: <v>` + the report below (cycle 1..3, body <= 16384 bytes).

```markdown
# Review: <slug> -- S<k> cycle <n>

Verdict: approved | changes-requested

## Blocking
- file:line -- issue -> required fix [style|logic]

## Non-blocking
- file:line -- note

## Follow-ups
- <title> -- <1 line why> (orchestrator makes a Backlog task; omit section if none)

## Checked
- <1 line: e.g. "B1-B9 traced to passing tests; AC1,AC2 traced; verify.sh PASS lines; not checked: ...">
```
