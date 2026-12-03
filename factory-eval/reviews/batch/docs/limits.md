# Limits registry

Every named limit enforced at a boundary that takes outside data. Gate: `tools/verify.sh limits` (`tools/quality/limits_check.py`). Dev adds a row in the same change as the constant.

| Constant | Value | Dim | Boundary (enforced at) | Over limit | Defined in | Test | Task |
|---|---|---|---|---|---|---|---|
| MAX_SLUG_LENGTH | 200 | size | slugify(max_length) | ValueError | src/slugkit/slug.py | tests/test_slug.py::Slugify.test_limits | - |
| MAX_TEXT_LENGTH | 10000 | size | slugify(text) | ValueError | src/slugkit/slug.py | tests/test_slug.py::Slugify.test_limits | - |
| MAX_BATCH_SIZE | 1000 | count | slugify_many(texts) | ValueError | src/slugkit/batch.py | tests/test_batch.py::SlugifyMany.test_B3_batch_up_to_the_limit | DEMO-001 |

## Budgets

- none
