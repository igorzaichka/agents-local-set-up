#!/usr/bin/env bash
# One-shot runner merge: result check -> wip commit -> merge main -> changelog normalise -> (gate) -> merge-worktree.sh.
# usage: tools/runner_merge.sh <worktree-path> <slug> <commit-msg-file>
# Run from the main checkout. Slice count is read from <wt>/.speckit/<slug>/plan.md (`Slices` line, S1..Sk).
# The standalone `tools/verify.sh` full run happens only when `git merge main` changed the worktree HEAD; an unchanged
# tree is not verified a second time here (merge-worktree.sh runs tools/merge-gate.sh if the project has one).
# Output is teed to <main>/.verify-logs/backlog-runner/m<id>-<n>.log (n = highest existing + 1, never overwritten;
# RUNNER_LOGDIR overrides the dir). After a successful merge the costs.md and state.md rows (short hash of main HEAD)
# are appended in that dir, then unregistered dirs under <main>/.claude/worktrees/ are pruned (non-fatal; RUNNER_RM
# overrides `rm`). RUNNER_MERGE_WORKTREE_SH overrides the merge script (test seam).
# Exit codes: 2 precondition / review not approved / bad slug, 5 merge conflict, 4 verify red (merge-worktree.sh may also exit 2/3/4, and 6 = gate files changed, needs a person).
# Env: PYTHON (default python), RUNNER_VERIFY_STEPS (default `all`, steps passed to tools/verify.sh).
set -euo pipefail
[ "$#" -eq 3 ] || { echo "usage: $0 <worktree> <slug> <msgfile>"; exit 2; }
slug="$2"; msg="$3"
# The slug becomes a log filename: refuse path separators, spaces and `..` before anything is written.
valid_slug() { [[ "$1" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ && "$1" != *..* ]]; }
valid_slug "$slug" || { echo "[E004] invalid slug '$slug'"; exit 2; }
wt="$(cd "$1" && pwd)"
here_dir="$(cd "$(dirname "$0")" && pwd)"
py="${PYTHON:-python}"
merge_sh="${RUNNER_MERGE_WORKTREE_SH:-$here_dir/merge-worktree.sh}"
main="$(dirname "$(git -C "$wt" rev-parse --path-format=absolute --git-common-dir)")"  # same derivation as merge-worktree.sh
logdir="${RUNNER_LOGDIR:-$main/.verify-logs/backlog-runner}"

# `PRJ-NNN` for slugs `prj-NNN-*` (row id), else the slug itself.
task_id() {
  if [[ "${slug,,}" =~ ^([a-z]+-[0-9]+)(-|$) ]]; then echo "${BASH_REMATCH[1]^^}"; else echo "$slug"; fi
}

# Claim the next free m<id>-<n>.log (noclobber: a concurrent run takes the following n); prints its path.
next_log() {
  local id n=0 f num
  id="$(task_id | tr '[:upper:]' '[:lower:]')"
  for f in "$logdir"/m"$id"-*.log; do
    [[ "$f" =~ /m"$id"-([0-9]+)\.log$ ]] || continue
    num=$((10#${BASH_REMATCH[1]}))
    [ "$num" -gt "$n" ] && n=$num
  done
  n=$((n + 1))
  while ! (set -C; : > "$logdir/m$id-$n.log") 2>/dev/null; do n=$((n + 1)); done
  echo "$logdir/m$id-$n.log"
}

# Rows for the finished merge, formats as in .claude/agents/backlog-runner.md.
append_rows() {
  local id hash="$1" minutes="$2"
  id="$(task_id)"
  printf '%s | claude | merged | %sm | - | merged %s\n' "$id" "$minutes" "$hash" >> "$logdir/costs.md"
  printf '%s | claude | %s | merged %s\n' "$id" "$wt" "$hash" >> "$logdir/state.md"
}

# Physical paths of all registered worktrees (git prints `C:/x`, bash `pwd` prints `/c/x`: resolve both through `cd`).
registered_dirs() {
  local line
  { git -C "$main" worktree list --porcelain || true; } | while IFS= read -r line; do
    if [[ "$line" == "worktree "* ]]; then (cd "${line#worktree }" 2>/dev/null && pwd -P) || true; fi
  done
}

# Remove dirs under <main>/.claude/worktrees/ that no worktree registration owns (leftovers of removed worktrees).
# Registered worktrees (including the current one while still registered) are never touched; failures only warn.
prune_leftovers() {
  local root="$main/.claude/worktrees" rm_bin="${RUNNER_RM:-rm}" reg d real
  git -C "$main" worktree prune || echo "WARN: git worktree prune failed"
  [ -d "$root" ] || return 0
  reg="$(registered_dirs)"
  for d in "$root"/*/; do
    [ -d "$d" ] || continue
    real="$(cd "$d" && pwd -P)"
    if grep -qxF -- "$real" <<<"$reg"; then continue; fi
    echo "prune: removing leftover worktree dir $real"
    "$rm_bin" -rf -- "$real" || echo "WARN: could not remove $real"
  done
}

mkdir -p "$logdir"
exec > >(tee "$(next_log)") 2>&1
plan="$wt/.speckit/$slug/plan.md"
[ -f "$plan" ] || { echo "[E004] missing $plan"; exit 2; }
# Runner has no Write tool: a missing msgfile for a `prj-NNN-*` slug becomes `PRJ-NNN: <slug words>`.
if [ ! -f "$msg" ] && [[ "${slug,,}" =~ ^([a-z]+-[0-9]+)-(.+)$ ]]; then
  mkdir -p "$(dirname "$msg")"
  printf '%s: %s
' "${BASH_REMATCH[1]^^}" "${BASH_REMATCH[2]//-/ }" > "$msg"
fi
[ -f "$msg" ] || { echo "[E004] missing msgfile $msg"; exit 2; }

# Slice count = highest S<k> id named in plan.md (a one-slice spec has S1 only).
slices=$(grep -oE '\bS[0-9]+\b' "$plan" | tr -d S | sort -n | tail -1 || true)
slices="${slices:-1}"

echo "review: persist_review check $slug --slices $slices"
(cd "$wt" && "$py" tools/factory/persist_review.py check "$slug" --slices "$slices") ||
  { echo "[E004] review not approved for $slug (slices=$slices)"; exit 2; }

# wip commits skip hooks (--no-verify): the merge gate lints/tests the final tree. Squash and message commits keep them.
wip_commit() {
  git -C "$wt" add -A
  git -C "$wt" diff --cached --quiet || git -C "$wt" commit -q --no-verify -m wip
}

wip_commit

before=$(git -C "$wt" rev-parse HEAD)
git -C "$wt" merge main -m "merge main" >/dev/null ||
  { echo "[E004] merge main conflict in $wt -- resume orchestrator to resolve:"; git -C "$wt" status --short | head -20; exit 5; }
after=$(git -C "$wt" rev-parse HEAD)

[ -f "$wt/CHANGELOG.md" ] && "$py" "$here_dir/factory/changelog_normalize.py" --fix "$wt/CHANGELOG.md"

if [ "$before" != "$after" ]; then
  echo "main brought changes: tools/verify.sh in worktree"
  # shellcheck disable=SC2086 # RUNNER_VERIFY_STEPS holds multiple steps; word splitting intended
  (cd "$wt" && bash tools/verify.sh ${RUNNER_VERIFY_STEPS:-all}) ||
    { echo "[E004] verify red in $wt"; exit 4; }
  wip_commit
else
  echo "main unchanged vs worktree base: skip standalone verify (merge gate covers it)"
fi

rc=0
"$merge_sh" "$wt" "$msg" || rc=$?
[ "$rc" -eq 0 ] || exit "$rc"
append_rows "$(git -C "$main" rev-parse --short HEAD)" "$((SECONDS / 60))"
prune_leftovers
