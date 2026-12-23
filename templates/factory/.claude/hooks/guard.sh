#!/usr/bin/env bash
# PreToolUse / PostToolUse guard of the factory: guard.sh pre|post, hook JSON on stdin.
# Guard used: tools/guard/guard.py of the project, else ~/.claude/guard/guard.py. The user-scope guard is skipped here
# when ~/.claude/settings.json already runs it. No guard at all -> pre blocks: the stages rely on it (G1-G9).
# Resolved from the directory the session started in: the cwd follows the agent into its worktree and subfolders, where
# it could edit its own rules or miss the guard.
user="$HOME/.claude"
root="${CLAUDE_PROJECT_DIR:-.}"
guard="$root/tools/guard/guard.py"
if [ ! -f "$guard" ]; then
    guard="$user/guard/guard.py"
    if [ ! -f "$guard" ]; then
        [ "$1" = pre ] || exit 0
        echo "[guard] not installed; blocking. From the repo that ships this template, copy claude/guard/ and" \
            "claude/security/ into this project's tools/ (run it in your own terminal), then retry." >&2
        exit 2
    fi
    grep -qs 'hooks/guard\.sh' "$user/settings.json" && exit 0
fi
py=python; for p in "$root/.venv/Scripts/python.exe" "$root/.venv/bin/python"; do [ -x "$p" ] && py="$p"; done
"$py" "$guard" "$1"; rc=$?
[ "$rc" -eq 0 ] && exit 0; [ "$rc" -eq 2 ] && exit 2
[ "$1" = pre ] && { echo "[guard] internal error rc=$rc; blocking (fail closed)" >&2; exit 2; }
echo "[guard] internal error rc=$rc; allowing" >&2; exit 0
