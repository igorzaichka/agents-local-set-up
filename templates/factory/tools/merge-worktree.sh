#!/usr/bin/env bash
# Squash-merge a pipeline worktree branch into local main and remove the worktree.
# usage: tools/merge-worktree.sh <worktree-path> <commit-msg-file>
# The target is the main checkout that owns the worktree (from its git common dir, not from
# this script's location, so a worktree's own copy of the script merges into the right repo).
# Refuses if the target is not on main, main has uncommitted changes, or the worktree is not
# based on local main. Then commits any pending work in the worktree (stage agents often
# cannot run git), runs the optional local merge gate IN THE WORKTREE and refuses on red or when
# the gate rewrites files (commit and rerun instead), and only then squash-merges. Removes the
# worktree (retries for Windows file locks) and its branch. Local-only: never pushes.
# Optional hooks, used when present in the worktree:
#   tools/merge-gate.sh         project merge gate (exit != 0 = red); log tail printed on failure. Env MERGE_GATE_MISSING =
#                               comma list of gate steps (test,crap,dry) a matching tree stamp from `verify.sh all` does not
#                               prove (tools/factory/tree_stamp.py); the gate may skip the rest. Any doubt lists all of them.
#   tools/git/check_commit_msg.py        commit-message rule (non-empty subject on main, no AI attribution)
#   tools/factory/changelog_normalize.py merges duplicate `### <group>` headings that union-merge leaves in CHANGELOG.md
# Gate files (gate_paths below: verify runner, merge scripts, quality config, hooks, agents) must equal main's: the
# gate runs from the worktree, so a change that edits them would judge itself. Refused before any worktree code
# runs; a baseline may lose lines, nothing else. A person who has read the diff sets MERGE_ALLOW_GATE_CHANGES=1.
# Exit codes: 2 precondition or commit message rejected, 3 main dirty, 4 gate red / gate dirtied the tree,
# 6 gate files changed (needs a person).
set -euo pipefail
# Add the stack's own test/lint config here (e.g. pytest.ini, .eslintrc.json).
gate_paths=(.claude .pre-commit-config.yaml tools/verify.sh tools/merge-gate.sh tools/merge-worktree.sh
  tools/runner_merge.sh tools/quality tools/factory tools/git tools/guard tools/security tools/sandbox)
baselines=tools/quality/baseline/
wt="$(cd "$1" && pwd)"; msg="$(cd "$(dirname "$2")" && pwd)/$(basename "$2")"  # absolute: used under git -C
start_dir="$PWD"
common=$(git -C "$wt" rev-parse --path-format=absolute --git-common-dir)
repo=$(dirname "$common")
# A worktree's edited copy of this script must not decide: main's copy takes over.
if [ -f "$repo/tools/merge-worktree.sh" ] && ! cmp -s "${BASH_SOURCE[0]}" "$repo/tools/merge-worktree.sh"; then
  exec bash "$repo/tools/merge-worktree.sh" "$wt" "$msg"
fi
# Leave the worktree first: a cwd inside it keeps a Windows lock on the dir and `worktree remove` fails.
cd "$repo"
br=$(git -C "$wt" branch --show-current)
[ "$br" != "main" ] || { echo "refusing: worktree is on main"; exit 2; }
[ "$(git -C "$repo" branch --show-current)" = "main" ] || { echo "refusing: $repo is not on main"; exit 2; }
[ -z "$(git -C "$repo" status --porcelain)" ] || { echo "main dirty"; git -C "$repo" status --short; exit 3; }
git -C "$wt" merge-base --is-ancestor main HEAD || { echo "base not on local main: git -C $wt merge main"; exit 2; }
# Committed, uncommitted and untracked changes to gate files, vs main.
gate_changes() {
  local f added
  {
    git -C "$wt" -c core.quotePath=false diff --name-only --no-renames main -- "${gate_paths[@]}" || echo "(git diff failed)"
    git -C "$wt" -c core.quotePath=false ls-files --others --exclude-standard -- "${gate_paths[@]}" || echo "(git ls-files failed)"
  } | sort -u | while IFS= read -r f; do
    if [[ "$f" == "$baselines"* && -f "$wt/$f" ]]; then
      added=$(git -C "$wt" diff --numstat --no-renames main -- "$f" | cut -f1)
      [ "$added" = 0 ] && continue # only removed lines: paid-down debt
    fi
    echo "$f"
  done
}
changed="$(gate_changes)"
if [ -n "$changed" ] && [ "${MERGE_ALLOW_GATE_CHANGES:-}" != 1 ]; then
  echo "[E004] gate files differ from main -- refusing, main untouched, worktree+branch kept: $wt"
  printf '%s\n' "$changed" | head -n 30
  echo "needs a person: read \`git -C $wt diff main -- <file>\`, then rerun with MERGE_ALLOW_GATE_CHANGES=1"
  exit 6
fi
# Commit-message rule runs before any mutation.
if [ -f "$wt/tools/git/check_commit_msg.py" ]; then
  "${PYTHON:-python}" "$wt/tools/git/check_commit_msg.py" --branch main "$msg" || { echo "refusing: commit message rejected"; exit 2; }
fi
# Normalise stage notes to LF so the committed and gated tree is stable on Windows.
if [ -d "$wt/.speckit" ]; then
  find "$wt/.speckit" -type f \( -name '*.md' -o -name '*.json' -o -name '*.txt' \) -exec sed -i 's/\r$//' {} +
fi
# CHANGELOG.md is merge=union: `git merge main` can leave `### Added` twice under [Unreleased]; merge them so the gated tree is final.
if [ -f "$wt/CHANGELOG.md" ] && [ -f "$wt/tools/factory/changelog_normalize.py" ]; then
  "${PYTHON:-python}" "$wt/tools/factory/changelog_normalize.py" --fix "$wt/CHANGELOG.md" ||
    { echo "[E004] CHANGELOG normalise failed -- refusing, main untouched, worktree+branch kept: $wt"; exit 4; }
fi
# Decide by what staging would change, not by `status`: status also lists files whose working copy
# differs from the eol=lf blob only by CRLF; `add -A` stages nothing for them and an unconditional
# commit would die "nothing to commit".
git -C "$wt" add -A
if ! git -C "$wt" diff --cached --quiet; then
  git -C "$wt" commit -q -F "$msg"
fi

# Optional merge gate on the exact tree that will be merged. Full log stays in a temp dir.
if [ -f "$wt/tools/merge-gate.sh" ]; then
  logdir=$(mktemp -d)
  trap 'rm -rf "$logdir"' EXIT
  echo "gate: tools/merge-gate.sh"
  MERGE_GATE_MISSING="$("${PYTHON:-python}" "$wt/tools/factory/tree_stamp.py" missing --repo "$wt" 2>/dev/null)" || MERGE_GATE_MISSING="test,crap,dry"
  export MERGE_GATE_MISSING
  if ! (cd "$wt" && bash tools/merge-gate.sh) >"$logdir/gate.log" 2>&1; then
    echo "[E004] merge gate red -- refusing, main untouched, worktree+branch kept: $wt"
    grep -hiE 'fail|error' "$logdir/gate.log" | grep -viE '(^|[^0-9])0 (failed|failures?|errors?)' | head -30 || true
    tail -n 20 "$logdir/gate.log"
    exit 4
  fi
  git -C "$wt" add -A
  if ! git -C "$wt" diff --cached --quiet; then
    echo "[E004] gate rewrote files -- refusing; commit in worktree and rerun: $wt"
    git -C "$wt" status --short
    git -C "$wt" reset -q
    exit 4
  fi
fi

git merge --squash "$br" >/dev/null
git commit -q -F "$msg"

# Windows holds file locks briefly (editor, indexer, AV): retry `worktree remove`, then prune. The merge
# is already done; a leftover dir is reported, never fatal. MERGE_REMOVE_TRIES / MERGE_REMOVE_SLEEP are test seams.
tries="${MERGE_REMOVE_TRIES:-5}"
for ((i = 1; i <= tries; i++)); do
  git worktree remove --force "$wt" 2>/dev/null || true
  [ -e "$wt" ] || break
  [ "$i" -lt "$tries" ] && sleep "${MERGE_REMOVE_SLEEP:-1}"
done
git worktree prune
if [ -e "$wt" ]; then
  echo "worktree dir left on disk (locked? close editors/terminals using it, then delete it): $wt"
  case "$start_dir/" in "$wt"/*) echo "your shell cwd is inside it: cd $repo first" ;; esac
fi
# A still-registered worktree keeps its branch checked out: keep the branch, say so; merge is done.
git branch -D "$br" >/dev/null || echo "branch $br kept: still checked out in the leftover worktree $wt (delete both once unlocked)"
git log --oneline -1
