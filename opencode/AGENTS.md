# Global rules (OpenCode, all projects)

Target: `~/.config/opencode/AGENTS.md`. Same context-hygiene rules as
`~/.claude/CLAUDE.md`. Every input token costs prefill time on local models.

## Context hygiene

- Read code: grep the symbol, then read with offset/limit around the hit. Whole-file read only for small files you will rewrite. Never re-read a file you just edited.
- Heavy command output (builds, test runs, logs): `cmd > "$TMP/x.log" 2>&1`, then `grep -E 'error|FAIL' "$TMP/x.log" | head -30` (fallback `tail -20`). Never print a full log.
- Many-file research: list matching files first, read only matching regions.
- Edit existing files with the edit tool (diff), not full rewrites.

## Script first

- If a task repeats the same operation (3+ files or items), or involves counting, parsing, converting, comparing or generating data, write a script (Python, bash) instead of doing it by hand or by reading everything into context.
- Put throwaway scripts in a temp folder, never in the repo, unless the script is worth keeping.
- Try the script on one item or as a dry run first, then run it on all, and check the result (`git diff --stat`, counts, tests).
- Use the edit tool for one-off changes and for changes that need judgment in each place.

## Output

- Terse: no preamble, recap or closing summary. Code, errors and paths exact.
