#!/usr/bin/env bash
# PostToolUse hook (Edit|Write): normalise and format the edited file so neither costs an LLM turn.
#   any text file -> LF line endings (tools/factory/to_lf.py)
#   .py           -> ruff format <file> when ruff is available (add other formatters in the case below)
# Never blocks: always exits 0. Full checks still come from `tools/verify.sh format` and pre-commit.

repo="$(cd "$(dirname "$0")/../.." && pwd)"
if [ -x "$repo/.venv/Scripts/python.exe" ]; then py="$repo/.venv/Scripts/python.exe"
elif [ -x "$repo/.venv/bin/python" ]; then py="$repo/.venv/bin/python"
else py=python; fi

payload="$(cat)"
file="$(printf '%s' "$payload" | "$py" -c 'import json,sys; print(json.load(sys.stdin).get("tool_input",{}).get("file_path",""))' 2>/dev/null)"

[ -n "$file" ] || exit 0
case "$file" in
    */.venv/* | *\.venv\* | */.git/* | *\.git\* | */__pycache__/* | */.verify-logs/* | */.mypy_cache/* | */.ruff_cache/*) exit 0 ;;
esac
[ -f "$file" ] || exit 0

[ -f "$repo/tools/factory/to_lf.py" ] && { "$py" "$repo/tools/factory/to_lf.py" "$file" --root "$repo" >/dev/null 2>&1 || true; }

case "$file" in
    *.py)
        if "$py" -m ruff --version >/dev/null 2>&1; then
            "$py" -m ruff format "$file" >/dev/null 2>&1
        fi
        ;;
esac
exit 0
