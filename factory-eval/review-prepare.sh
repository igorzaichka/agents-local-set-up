#!/usr/bin/env bash
# First container of a reviewer eval run: repo + worktree with the case applied, in /work (a volume).
# The change stays uncommitted, as the stages leave it. Every gate must be green: a defect that verify finds tests nothing.
# usage: review-prepare.sh <case> <task> <slug>
set -euo pipefail
name="$1" task="$2" slug="$3"
src=/src/factory-eval
repo=/work/slugkit
wt="$repo/.claude/worktrees/$slug"
python3 "$src/prepare.py" /src "$repo" "$task"
git -C "$repo" worktree add -q "$wt" -b "$slug" main
python3 "$src/review_cases.py" prepare "$name" "$wt" /work/prompt.txt
cp "$src/review-session.sh" /work/review-session.sh
cd "$wt"
tools/verify.sh all
