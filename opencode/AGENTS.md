# Global rules (OpenCode, all projects)

Target: `~/.config/opencode/AGENTS.md`. Same context-hygiene rules as
`~/.claude/CLAUDE.md`. Every input token costs prefill time on local models.

## Context hygiene

- Read code: grep the symbol, then read with offset/limit around the hit. Whole-file read only for small files you will rewrite. Never re-read a file you just edited.
- Heavy command output (builds, test runs, logs): `cmd > "$TMP/x.log" 2>&1`, then `grep -E 'error|FAIL' "$TMP/x.log" | head -30` (fallback `tail -20`). Never print a full log.
- Many-file research: list matching files first, read only matching regions.
- Edit existing files with the edit tool (diff), not full rewrites.

## Output

- Terse: no preamble, recap or closing summary. Code, errors and paths exact.
