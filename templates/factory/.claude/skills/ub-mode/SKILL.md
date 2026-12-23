---
name: ub-mode
description: Engineering discipline for every code change -- make it work, then make it right (CRAP/duplication/mutation gates), then practice. Gates -- crapper, dryer, mutator, wired to the factory's verify.sh and ratchet baselines. Preloaded by intake/dev/qa/review.
---

# ub-mode

TDD details live in `behavior-testing`; this skill adds what that one does not cover. Order per change: **work → right → practice**.

## 1. Make it work

- **One decision, one place.** Rule, limit, mapping, format lives in one fn/constant; callers reuse it. Copied block = second place to forget (`dry` gate catches it).
- **Smallest edit that solves it.** No speculative abstraction; no drive-by rewrites outside the slice.
- **Subtract before adding.** Remove dead branches, flags, wrappers the change makes obsolete first.
- **Data shape first.** Types/records/enums/JSON fields before logic; wrong shape → every later fn complex.
- **Illegal states unrepresentable.** Sum types, enums, newtypes, non-null fields, validating constructors. Prefer over runtime checks scattered through logic.
- **Parse outside data once, at the boundary** (JSON, config, HTTP, DB rows, IPC) into domain types; inside, trust them. Don't re-validate in the core.
- **Never silence the compiler/analyzer** to get green: `<SLOT:compiler-silencing -- e.g. // ignore:, #[allow], unwrap>`. Justified exception carries a why-comment.
- **Idempotent, single-writer.** Retried/synced op: twice or after a mid-way crash = same end state. Shared mutable state → one writer, enforced by structure, not convention.
- **Redesign instead of bolting on.** Requirement fights design → ask what you'd have built knowing it up front; deliver in slices (intake records it in `plan.md` `## Design`).
- **Build the lever.** Repetitive mechanical edits across many files → do one by hand, script the rest (`tools/`).
- **Honest tests only.** Untestable behaviour (native SDK, external service) → hide behind an interface, test the logic around it. Never a test that asserts nothing.

## 2. Make it right (gates: `dry` in every stage, `crap` in the final gate, `mutate` in qa)

- **Root cause, not symptom.** Reproduce with a failing test, fix the cause. Null check / catch / early return that only stops the crash is not a fix.
- **Attack the premise.** Two fixes sharing an assumption fail the same gate (same review Blocking item, same red test) → stop. Write the assumption in one sentence (`Premise:` line in `findings.md`), name the component holding the wrong responsibility, move it, then fix. No third patch on the same premise.
- **Small verifiable units.** One behaviour/slice green, then next (`behavior-testing` §2, `plan.md` `Slices:`).
- **Test behaviour, not implementation.** Call code like its user; assert what the user sees. Smell test: if every fn under test returned a default (`null`, `0`, `""`, empty, `Ok(Default)`) and the test still passed, delete or rewrite it.
- **CRAP ≤ 10 per function** (`CRAP = CC² × (1 − cov)³ + CC`). Over → split (guard clauses, extract decisions, table instead of long branch chain), test, or both.
- **No duplicate pair ≥ 0.8** (structural similarity). Extract shared fn/helper; keep a copy only when the two will evolve apart, and say so in the report.
- **Mutation (`tools/verify.sh mutate`, qa)**: each survivor = missing assertion (add it) or dead code (delete it); uncovered sites get a test.
- **Refactor safely.** Pin behaviour with tests, change structure, same tests pass unchanged.

Gates are ratchets: `tools/quality/baseline/` lists debt that predates them. New offender or baselined one getting worse = FAIL. Paying debt down → `QUALITY_UPDATE=1 tools/verify.sh crap dry` in the same change (shrinks baseline). Never update a baseline to admit new debt.

## 3. Practice

- **Log as you go.** `session-continuation.md` `Decisions` + `findings.md`: each non-obvious action and why.
- **Guard the context window.** Grep → read the region; heavy output to `.verify-logs/`; bulk research to a subagent, keep the summary.
- **Worktrees.** One per run; uncommitted work in a worktree waits for a human decision.
- **Commits.** Stages never commit. Main moves only through the verified merge script; nothing pushes automatically.
