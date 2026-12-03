# Limits registry

Every named limit enforced at a boundary that takes outside data. Gate: `tools/verify.sh limits` (`tools/quality/limits_check.py`). Dev adds a row in the same change as the constant.

| Constant | Value | Dim | Boundary (enforced at) | Over limit | Defined in | Test | Task |
|---|---|---|---|---|---|---|---|
| MAX_TEXT_CHARS | 100000 | size | truncate_words(text) | ValueError | src/slugkit/words.py | tests/test_words.py::TruncateWords.test_B5_text_size | DEMO-001 |

## Budgets

- none
