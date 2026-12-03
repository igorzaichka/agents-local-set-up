# Plan: demo-001-fix-truncate

Complexity: small
Existing solutions checked: stdlib `str.split` / `str.join` (used); `textwrap.shorten` cuts by chars and adds a placeholder -> unsuitable; no third-party code (GOAL anti-goal)
Slices: S1 (all) -- B1-B8

## Approach

- Root cause is the slice end; `words[:limit]` also covers the short-text branch, so that branch goes.
- Guard clauses at the public function; the core is split + slice + join.

## Design

- Files: `src/slugkit/words.py` (guards, fix, constant); `tests/test_words.py` (B1-B8); `docs/limits.md` (row).
- Signature unchanged: `truncate_words(text: str, limit: int) -> str`.

## Limits

| Boundary | Dim | Constant = value | Enforced at | Over limit | B |
|---|---|---|---|---|---|
| truncate_words(text) | size | MAX_TEXT_CHARS = 100000 | truncate_words | reject ValueError | B5 |

## Testability seams

- none (pure function)

## Open decisions

- none
