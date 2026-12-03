# Spec: demo-001-fix-truncate

Task: DEMO-001

## Requirements

- Bug: `truncate_words("one two three four", 2)` returns `"one two three"`; cause: `src/slugkit/words.py` slices `[: limit + 1]`.
- AC1: truncate_words("one two three four", 2) == "one two"
- AC2: Texts with at most limit words come back unchanged apart from collapsing whitespace (existing tests stay green)
- AC3: truncate_words(text, 0) == ""
- AC4: Negative limit raises ValueError; non-int limit (incl. bool) raises TypeError; non-str text raises TypeError
- Text size gets a registered limit (GOAL: Bounded).

## Behaviours

- B1 [happy] (AC1) Given "one two three four", When truncate_words(text, 2), Then "one two"
- B2 [happy] (AC2) Given a text with at most limit words, also with leading, trailing or repeated whitespace, When truncated, Then its words joined by single spaces ("" for empty or blank text)
- B3 [limit] (AC1, AC2) Given limit 3 and texts of 2 / 3 / 4 words, When truncated, Then 2 / 3 / 3 words
- B4 [limit] (AC3) Given limit 0, When truncated, Then ""
- B5 [limit] Given a text of MAX_TEXT_CHARS - 1 / MAX_TEXT_CHARS chars, When truncated, Then accepted; MAX_TEXT_CHARS + 1 chars, Then ValueError
- B6 [misuse] (AC4) Given limit -1 or -100, When called, Then ValueError
- B7 [misuse] (AC4) Given limit True, False, 2.0, "2" or None, When called, Then TypeError
- B8 [misuse] (AC4) Given text None, bytes, int or list, When called, Then TypeError
- [failure] none -- pure function, no external dependency

## Assumptions

- The order of checks when several arguments are invalid is not specified.
- `limit` has no upper bound: the output never has more words than the input, which MAX_TEXT_CHARS bounds.

## Out of scope

- Other helpers, slug generation
