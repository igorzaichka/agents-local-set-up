# Spec: demo-001-batch-cli

Task: DEMO-001

## Requirements

- AC1: slugify_many(["Hello, World!", "Crème brûlée"]) == ["hello-world", "creme-brulee"]
- AC2: slugify_many with MAX_BATCH_SIZE + 1 items raises ValueError; MAX_BATCH_SIZE items are accepted
- AC3: slugify_many(["ok", "!!!"]) raises ValueError whose message starts with 'item 1:'
- AC4: `python -m slugkit --max-length 5` turns stdin lines into slugs on stdout, skipping blank lines
- AC5: A bad stdin line makes the CLI print 'line <n>: <error>' to stderr, nothing to stdout, and exit 2

## Behaviours

S1

- B1 [happy] (AC1) Given ["Hello, World!", "Crème brûlée"], When slugify_many, Then ["hello-world", "creme-brulee"]
- B2 [happy] Given [], When slugify_many, Then []; Given max_length, Then every slug is what slugify(text, max_length) returns, cut at a '-' when there is one
- B3 [limit] (AC2) Given MAX_BATCH_SIZE - 1 / MAX_BATCH_SIZE texts, When slugify_many, Then one slug per text
- B4 [limit] (AC2) Given MAX_BATCH_SIZE + 1 texts, When slugify_many, Then ValueError about the batch size before any text is processed (a bad first text does not win)
- B5 [misuse] (AC3) Given ["ok", "!!!"], When slugify_many, Then ValueError whose message starts with "item 1: "
- B6 [misuse] Given ["ok", 5], When slugify_many, Then TypeError, the type slugify raises, with a message starting "item 1: "
- B7 [misuse] Given texts that is not a list or tuple (a bare str, None, a set), When slugify_many, Then TypeError; a tuple is accepted
- B8 [limit] Given a text of MAX_TEXT_LENGTH chars, Then accepted; MAX_TEXT_LENGTH + 1 chars, Then ValueError "item <i>: ..."
- B9 [misuse] Given max_length 0, 201 or "5" and a non-empty batch, Then the error type slugify raises
- [failure] none -- pure function, no external dependency

S2

- B10 [happy] (AC4) CLI happy path; B11 [misuse] (AC5) bad line; B12 [limit] line count; B13 [misuse] --max-length range

## Assumptions

- max_length is validated by slugify for each text; an empty batch never checks it.

## Out of scope

- File arguments, output formats, removing duplicate slugs
