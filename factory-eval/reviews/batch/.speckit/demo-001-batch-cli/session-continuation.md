# Dev: demo-001-batch-cli (S1)

## Files

- new: src/slugkit/batch.py -- slugify_many, MAX_BATCH_SIZE
- new: tests/test_batch.py -- B1-B9
- modified: src/slugkit/__init__.py -- exports
- modified: docs/limits.md -- MAX_BATCH_SIZE row

## Behaviour -> test

- B1 -> SlugifyMany.test_B1_slugs_in_order (red->green)
- B2 -> SlugifyMany.test_B2_empty_batch_and_max_length_per_item (red->green)
- B3 -> SlugifyMany.test_B3_batch_up_to_the_limit (red->green)
- B4 -> SlugifyMany.test_B4_batch_over_the_limit_is_rejected_before_any_item (red->green)
- B5 -> SlugifyMany.test_B5_bad_text_names_its_index (red->green)
- B6 -> SlugifyMany.test_B6_wrong_item_type_keeps_the_error_type (red->green)
- B7 -> SlugifyMany.test_B7_texts_must_be_list_or_tuple (red->green)
- B8 -> SlugifyMany.test_B8_item_size (red->green)
- B9 -> SlugifyMany.test_B9_max_length_is_checked_by_slugify (red->green)

## Decisions

- none

## Open / deferred

- S2 (CLI) is the next slice

## Verify

- PASS format, PASS build, PASS test, PASS limits
