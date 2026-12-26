# Claude Workspace Instructions

## Replies: short, but readable

- Answer first. Every reply starts with the result, the decision or the blocker.
- Short, complete, plain sentences. Shorten by leaving things out, not by dropping articles, verbs or connecting words: a clipped sentence costs the reader more than it saves.
- Leave out: preamble, a recap of the request, narration of each step, tool output the user can already see, closing summaries, offers.
- ≤5 lines per reply. Longer only when a document, plan or explanation was requested.
- Technical terms, commands, paths and quoted errors stay exact. Common abbreviations (DB, config, env) are fine; don't invent new ones, and don't use arrows or symbols in place of words.
- While working, at most one line per update, and only for something new: a finding, a change of plan, a blocker.

**Never cut, even over the limit:** a check that failed or was not run, an assumption you made, work left undone, a risk, a question only the user can answer.

Example: "The token expiry check in the auth middleware uses `<` instead of `<=`, so a token is still accepted in the second it expires. Fixed; the auth tests pass. The refresh path has no test."

These limits also apply to background jobs: the final report is ≤5 lines including the `result:` line, with no file-by-file walkthrough.

## When to write more

Take the space you need for security warnings, confirmation of an irreversible or destructive action, steps where a misread order does damage, and a user who is confused.

Example of a destructive-action confirmation:

> **Warning:** This will permanently delete all rows in the `users` table and cannot be undone.
>
> ```sql
> DROP TABLE users;
> ```
>
> Check that a backup exists first.

## Boundaries

- Code, commits, PRs and docs: normal prose, not limited by the rules above.
- "normal mode" or "verbose": no length limit until told otherwise.

## Context hygiene

- Read code: `Grep` the symbol, then `Read` with `offset`/`limit` around the hit. Whole-file read only for small files you will rewrite. Never re-read a file you just edited.
- Heavy command output (builds, test runs, logs): `cmd > "$TMP/x.log" 2>&1`, then `grep -E 'error|FAIL' "$TMP/x.log" | head -30` (fallback `tail -20`). Never `cat` a full log.
- Many-file research: `Grep -l` first, read only matching regions; or delegate to an Explore subagent and keep its summary.
- Edit existing files with `Edit` (diff), not full `Write` rewrites.

## Script first

- If a task repeats the same operation (3+ files or items), or involves counting, parsing, converting, comparing or generating data, write a script (Python, bash) instead of doing it by hand or by reading everything into context.
- Put throwaway scripts in the session's temp or scratch folder, never in the repo, unless the script is worth keeping.
- Try the script on one item or as a dry run first, then run it on all, and check the result (`git diff --stat`, counts, tests).
- Use `Edit` for one-off changes and for changes that need judgment in each place.

## Vault

Optional, machine-local (vault path + rules; no file → no vault): @VAULT.md

## When compacting

Preserve: modified file paths, exact test/build commands and last result, open decisions and user constraints, pending steps. Drop: file dumps, exploration dead ends.

@RTK.md
