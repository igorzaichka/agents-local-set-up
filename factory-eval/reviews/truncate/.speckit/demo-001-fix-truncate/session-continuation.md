# Dev: demo-001-fix-truncate

## Files

- modified: src/slugkit/words.py -- guards, size limit, slice fix
- modified: tests/test_words.py -- B1-B8
- modified: docs/limits.md -- MAX_TEXT_CHARS row

## Behaviour -> test

- B1 -> TruncateWords.test_B1_keeps_limit_words (red->green)
- B2 -> TruncateWords.test_B2_at_most_limit_words_only_collapses_whitespace
- B3 -> TruncateWords.test_B3_around_the_limit (red->green)
- B4 -> TruncateWords.test_B4_zero_limit (red->green)
- B5 -> TruncateWords.test_B5_text_size (red->green)
- B6 -> TruncateWords.test_B6_negative_limit (red->green)
- B7 -> TruncateWords.test_B7_limit_type (red->green)
- B8 -> TruncateWords.test_B8_text_type (red->green)

## Decisions

- none

## Open / deferred

- none

## Verify

- PASS format, PASS build, PASS test, PASS limits
