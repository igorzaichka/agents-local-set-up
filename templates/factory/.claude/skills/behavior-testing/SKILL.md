---
name: behavior-testing
description: TDD/BDD rules -- Given/When/Then behaviour IDs, limit/boundary and misuse test matrix, testable-design rules (injected clock, guard clauses, fail-safe dependency boundaries), test naming per harness. Use when writing behaviours, tests or testable code, or reviewing test coverage.
---

# Behaviour-first testing (TDD/BDD)

Goal: every requirement is an executable behaviour. Code is written to make a failing behaviour test pass.

Outside the factory (no `spec.md`, `plan.md`, stages or `tools/verify.sh`) → keep behaviours and limits where the project keeps its requirements, run its own test command, do the intake, dev, qa and review parts yourself. Unfilled `<SLOT:...>` → take the value from the project's code and test setup.

## 1. Behaviours (spec.md, written by intake)

One line each, stable ID. Cover every category that applies; `none -- <why>` otherwise:

| Cat | Covers | Example |
|---|---|---|
| `happy` | golden path | B1 Given signed-in, When reward credited, Then balance +1 |
| `limit` | caps, quotas, windows, counters: n-1 / n / n+1, window edge | B2 Given 99 today, When +1, Then accepted; B3 Given 100, When +1, Then rejected; B4 Given 100 at 23:59:59Z, When credit at 00:00:00Z, Then accepted |
| `misuse` | bad input, wrong order, double call, re-entrancy, null/empty, negative/overflow | B5 When amount=0 or -1, Then rejected, balance unchanged |
| `failure` | dependency throws / times out / returns garbage | B6 Given payment API timeout, When purchase, Then no credit, error shown, state consistent |

Format: `- B<n> [cat] Given <state>, When <action>, Then <observable outcome>` (return value, state, event, HTTP status, persisted row -- never "works correctly").

### 1b. Capacity envelope (implicit limits)

`limit` behaviours are not only the caps a task states. Every new or changed **boundary** -- network fetch, external/model call, message send, DB write, config parse, any public fn fed by outside data -- has an envelope that intake must derive even when the task is silent:

| Dim | Question | Example |
|---|---|---|
| `shape` | which fields/variants/ranges are valid? | entry has title+link+date; config int > 0 |
| `size` | max bytes / elements / string length per item | response body ≤ `MAX_BODY_BYTES`; message ≤ channel limit |
| `count` | max items held/processed | ≤ 5 items per batch |
| `rate` | max ops per window | one batch per tick; retry budget |
| `cost` | per-run time/CPU/spend budget | fetch deadline, call timeout |
| `latency` / `throughput` / `memory` | p95 per op, sustained ops/s, peak memory (perf-critical paths, user-facing ops) | search p95 ≤ `SEARCH_P95_MS`; import ≤ `IMPORT_PEAK_MB` |
| `concurrency` / `retention` | parallel users/workers; data age/volume kept | ≤ `MAX_WORKERS`; logs kept `LOG_RETENTION_DAYS` |

Each envelope row = one named constant (single source, see §3), one enforcement point (parse at the boundary, not deep in core), one over-limit outcome (`reject` / `clamp` / `drop + log` / `defer`), and a `limit` behaviour tested at n-1/n/n+1 (shape: valid edge + first invalid value). "Unbounded" only with a written reason. Perf dims (`latency`/`throughput`/`memory`) → timing/benchmark assertion against the constant in the perf step, not n-1/n/n+1. On a shared or dev host an absolute threshold flaps with host state (power plan, refresh rate, background load): the perf step also runs the same probe on the base commit in the same session and gates on the median of N reps and the delta vs that baseline, not a single max; baseline itself over budget → classify host-env, log it, do not block the change. Rows live in `plan.md` `## Limits` per task and in the app register `docs/limits.md`: existing row → reuse its ID + constant; new/changed row → dev writes it to `docs/limits.md` in the same change.

## 2. TDD loop (dev)

1. Next behaviour ID: write its test; run it; confirm it fails for the right reason (assertion, not unrelated compile error). New API → minimal stub, then red.
2. Minimal code to green; run only that suite.
3. Refactor with suite green. Next ID.
4. Bug fix = regression test reproducing the bug first (red), then fix. No fix without a failing behaviour test. Failure-path tests assert state unchanged.

Test names carry the ID: `B3_DailyCapReached_RejectsCredit`. Map every ID → test in `session-continuation.md`.

### 2b. Test shape

Tests are the contract the human reads; keep them refactor-proof and hard to game.

- **Black-box**: drive the unit through its public boundary, assert the observable outcome of the Then clause. Fake only external boundaries (§3); never mock the unit's own collaborators or private fns. Call-count assertions only for boundary side effects (message sent once, row written once).
- **Cases as data**: a `limit`/`misuse` matrix is one table-driven/parameterized test -- rows `id, input, expected` kept apart from the single assertion body, row id carries `B<n>`. A missing or duplicate case then shows as a row, not a buried test.
- **Independent expected values**: from the Then clause, a cited source (RFC, API doc, regulation, vendor manual) or hand calculation. Never copied from running the code under test, never computed by calling it -- that freezes current bugs in.
- **"Unchanged" snapshots** (permissions/ACLs, schema, config before vs after an upgrade or migration): compare only the objects present in the before snapshot; new objects get their own positive assertion (e.g. a new table grants nothing to app roles unless intended). Diffing the whole set fails on the first additive change.
- **Invariants**: a rule that must hold for all inputs (balance ≥ 0, idempotence, parse(print(x)) == x, order preserved) gets a property-based test where the project already has a property-test lib; examples alone otherwise. Don't add a dependency for it.

## 3. Design for testability (dev)

- **Time**: inject a clock (<SLOT:clock-abstraction>); never read wall-clock time in logic with windows, cooldowns, resets, expiry. Tests use a fake clock at exact boundaries. A test asserting a short real-time deadline (ready within N ms, child exits within N ms; tests that spawn processes are the usual case) gets an injected clock/fake timer, or a deadline ≥10x the expected latency: the suite also runs as the last gate of a long, loaded pipeline, where one flake reruns the whole merge cycle.
- **Randomness**: inject seed / RNG.
- **Pure core**: limit/quota/business math in a framework-free module (<SLOT:core-module>); I/O layers only wire it.
- **Limits as named constants**, referenced by tests -- never duplicate the literal.
- **Bounded by construction**: outside data is parsed into validated types at the boundary (length/size checks, bounded reads); core never sees an unbounded body or unvalidated blob.
- **Guard clauses at public boundaries**; expected business rejections as result values, not exceptions.
- **Fail-safe at external boundaries only** (<SLOT:external-deps>): catch specific errors, log, return failure, keep state consistent. No catch-all in pure logic; never swallow silently.
- **Idempotence** for anything retried or synced: same op twice → one effect. Test it.
- **Secrets**: never real tokens; tests use obvious fakes and assert logs/alerts contain no token.
- **State machines**: invalid transition = explicit no-op or rejection, tested.
- **External reads** (only for a change that reads from an external source): retry only network errors, timeouts, 429 and 5xx, with bounded backoff, jitter and `Retry-After`; read all pages; move the saved cursor/watermark only after the data is committed; count and log rejected records.
- **Backfills**: a rerun gives the same result; runs in bounded chunks that can resume; never overwrites newer data.

## 4. Which harness

| Code | Harness | Run |
|---|---|---|
| <SLOT:path> | <SLOT:framework> | `tools/verify.sh <SLOT:step>` |

**Tooling changes** (`tools/`, `.claude/`, `tests/`): exactly 1 happy + 1 failure test per changed behaviour. No limit/boundary matrix, no qa stage (review covers).

Untestable native SDKs / external calls → hide behind a small interface, fake it in tests, test the logic around it. Keep the coverage floor; do not lower it.

**Test-need:** docs/prose/config-text/README changes need no test (no needle/drift tests over `.md`); mark such behaviours `test not needed -- <why>`.

## 5. qa hardening checklist

Add only what's missing: each `limit` behaviour and each `plan.md` `## Limits` row at n-1/n/n+1 + window edge (shape rows: last valid + first invalid value); each `misuse` input class; each `failure` dependency; concurrency where state is shared. Assert state unchanged after rejection. Then apply §2b: copy-paste per-case tests → one table; mocked internals → test through the public boundary; expected value derived from the code → replace with an independent one; stated invariant → property test (lib permitting).

## 6. Review traceability

Every behaviour ID → ≥1 passing test whose assertion matches the Then clause. Missing ID, or a test named for an ID but asserting something weaker = Blocking `[logic]`. Weaker includes (§2b): asserts only on mocks of the unit's own internals, or expected value produced by calling the code under test. New/changed boundary in the diff with no `## Limits` row (or an `unbounded` row without a reason), or a row whose constant is not enforced at the named point = Blocking `[logic]`. A limit is proven by the two values next to the boundary, the last accepted and the first rejected: one of them untested = Blocking `[logic]`, only the third of n-1/n/n+1 untested = Non-blocking.
