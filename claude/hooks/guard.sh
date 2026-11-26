#!/usr/bin/env bash
# User-scope PreToolUse / PostToolUse guard (~/.claude/hooks/guard.sh pre|post, hook JSON on stdin).
# A project whose .claude/settings.json wires its own tools/guard/guard.py (directly or via a
# guard.sh hook) runs that one -> skip here, no double check. A repo merely shipping the file does not.
# Audit: one log for all projects (~/.claude/guard/audit.jsonl), categories only, no payloads.

[ -f tools/guard/guard.py ] && grep -qsE 'tools/guard/guard\.py|\.claude/hooks/guard\.sh' .claude/settings.json && exit 0
GUARD_AUDIT_LOG="$HOME/.claude/guard/audit.jsonl" exec python "$HOME/.claude/guard/guard.py" "$1"
