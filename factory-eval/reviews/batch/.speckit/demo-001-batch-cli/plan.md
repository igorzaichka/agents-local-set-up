# Plan: demo-001-batch-cli

Complexity: medium
Existing solutions checked: `slugkit.slugify` does the text work (reuse, no second copy of its rules); stdlib only (GOAL anti-goal: third-party dependencies)
Slices: S1: slugify_many + MAX_BATCH_SIZE -- B1-B9 ; S2: CLI -- B10-B13

## Approach

- Thin loop over `slugify`; the batch adds only the count limit and the item index in errors.

## Design

- S1 files: `src/slugkit/batch.py` (new); `src/slugkit/__init__.py` (exports); `tests/test_batch.py`; `docs/limits.md` (row).
- `slugify_many(texts: Sequence[str], max_length: int = 60) -> list[str]`: type guard, then count guard, then the loop. An item error is re-raised as the same type with `item <i>: ` in front.
- S2 files: `src/slugkit/__main__.py`, `tests/test_cli.py` (next slice).
- Mirror: `src/slugkit/slug.py` (guards, constants), `tests/test_slug.py`.

## Limits

| Boundary | Dim | Constant = value | Enforced at | Over limit | B |
|---|---|---|---|---|---|
| slugify_many(texts) | count | MAX_BATCH_SIZE = 1000 | slugify_many | reject ValueError | B3, B4 |
| slugify_many item | size | MAX_TEXT_LENGTH = 10000 | slugify | reject ValueError | B8 |

## Testability seams

- none (pure function)

## Open decisions

- none
