#!/usr/bin/env bash
# User-scope PreToolUse / PostToolUse guard (~/.claude/hooks/guard.sh pre|post, hook JSON on stdin).
# Always runs, also in projects that wire their own tools/guard/guard.py (both check): any skip
# condition is repo-controlled, so a cloned repo could ship a no-op guard to switch this one off.
# Audit: one log for all projects (~/.claude/guard/audit.jsonl), categories only, no payloads.

GUARD_AUDIT_LOG="$HOME/.claude/guard/audit.jsonl" exec python "$HOME/.claude/guard/guard.py" "$1"
