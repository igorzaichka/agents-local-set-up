# Limits registry

Project-wide capacity envelope: every named limit enforced at a boundary that takes outside data (network handler, HTTP route, DB write, queue consumer, public fn fed by outside data) or caps a perf-critical op. Rules for deriving, enforcing and testing: `.claude/skills/behavior-testing/SKILL.md` §1b. Gate: `tools/verify.sh limits` (`tools/quality/limits_check.py`).

- Intake checks this file before inventing a value; reuses an existing constant where one fits.
- Dev adds/updates a row whenever a `.speckit/<slug>/plan.md` `## Limits` row lands in code, same change.
- Review blocks a limit in the diff missing here; architect `check` audits drift, `limits` sets app-level targets.
- Gate fails on: row with no constant in source, literal ≠ registered value, limit-named constant (`MAX_*`, `MIN_*`, `*_LIMIT`, `*_CAP`, `*_TIMEOUT*`, `*_TTL*`) not registered, `Test` file missing, plan row not registered, duplicate row, `unbounded` without `-- reason`.

Dims: `shape` · `size` · `count` · `rate` · `cost` · `latency` (p95/p99 per op) · `throughput` (ops/s) · `memory` (peak) · `concurrency` · `retention`.

Perf budgets without a source constant (SLOs, bench thresholds kept in a budget file) → bullet under `## Budgets`, not a table row (the gate maps rows to constants).

| Constant | Value | Dim | Boundary (enforced at) | Over limit | Defined in | Test | Task |
|---|---|---|---|---|---|---|---|
| <SLOT:MAX_UPLOAD_BYTES> | <SLOT:10485760> | size | <SLOT:POST /upload, upload()> | reject 413 | <SLOT:src/upload.py> | <SLOT:tests/test_upload.py::test_size_limit> | <SLOT:T-1> |

## Budgets

- <SLOT:e.g. GET /search p95 ≤ 300 ms -- bench `benches/search.py`, SLO `search-latency`>
