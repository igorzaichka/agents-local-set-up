#!/usr/bin/env bash
# One-shot runner merge: result check -> wip commit -> merge main -> changelog normalise -> (gate) -> merge-worktree.sh.
# usage: tools/runner_merge.sh <worktree-path> <slug> <commit-msg-file>
# Run from the main checkout. Slice count = highest S<k> declared in the `Slices:` block of <wt>/.speckit/<slug>/plan.md,
# or reviewed in review.md, whichever is higher.
# Files outside the task's `Touches:` list are printed (factory/touches_check.py), never refused.
# `tools/verify.sh all` always runs before the merge; steps the orchestrator's final gate proved on this tree are cached.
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

# Highest slice declared in the `Slices:` block: the text after `Slices:` and the lines below it, up to the next heading
# or `Key:` line. Slices stand at the start of an item (`S1: a ; S2: b`, `S1, S2`, `S1..S3`, `- S2: ...`, `1. S1: ...`).
# Any other S<n> (a story id, S3 storage) is not a slice.
declared_slices() {
  "$py" -I - "$plan" <<'PY'
import re, sys

lines = open(sys.argv[1], encoding="utf-8", errors="replace").read().splitlines()
item = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)?[*_`]*S\d")
block = []
for n, line in enumerate(lines):
    if m := re.match(r"^[\s*_-]*Slices[*_]*:[*_]*(.*)", line):
        block, blank = [m[1]], False
        for nxt in lines[n + 1 :]:
            if not nxt.strip():
                blank = True
            elif item.match(nxt) or not (blank or re.match(r"\s*#|[\s*_-]*[A-Z][\w ]*[*_]*:", nxt)):
                block.append(nxt)
                blank = False
            else:
                break
        break
END = r"(?=[*_`]*\s*(?:$|[:;,|(]|\.|--?|[\u2013\u2014\u2026]|->|\u2192|and\b))"
START = r"(?:^\s*(?:[-*+]\s+|\d+[.)]\s+)?|[;,|]\s*|\.\.+\s*|\s[-\u2013\u2014]\s*|[\u2013\u2014\u2026]\s*|(?:->|\u2192|\band)\s*)"
found = [int(d) for line in block for d in re.findall(START + r"[*_`]*S(\d+)" + END, line)]
found += [int(d) for line in block for d in re.findall(r"S\d+-S?(\d+)" + END, line)]
if found:
    sys.stdout.write(str(max(found)))  # no newline: on Windows it would be \r\n
PY
}
# A slice added after planning has a review entry but may be missing from the line: count it too.
reviewed_slices() { sed -nE 's/^## S([0-9]+) cycle .*/\1/p' "$wt/.speckit/$slug/review.md" 2>/dev/null || true; }
declared="$(declared_slices)"
[ -n "$declared" ] || { echo "[E004] $plan has no \`Slices:\` line (\`Slices: S1 (all)\` for one slice)"; exit 2; }
slices=$(printf '%s\n' "$declared" "$(reviewed_slices)" | sort -n | tail -1)

echo "review: persist_review check $slug --slices $slices"
(cd "$wt" && "$py" tools/factory/persist_review.py check "$slug" --slices "$slices") ||
  { echo "[E004] review not approved for $slug (slices=$slices)"; exit 2; }

# Report only, never a gate: changed files the task's `Touches:` list does not cover (before the squash removes <wt>).
{ (cd "$main" && "${RUNNER_BACKLOG:-backlog}" task "$(task_id)" --plain </dev/null 2>/dev/null) || true; } |
  "$py" "$here_dir/factory/touches_check.py" --repo "$wt" || true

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

# Always: "approved" says nothing about the full gate (it runs after the last review, and that run may be red or missing).
# Steps already proven on this exact tree print `(cached)`, so an unchanged tree costs seconds.
[ "$before" = "$after" ] || echo "main brought changes"
echo "tools/verify.sh in worktree"
# shellcheck disable=SC2086 # RUNNER_VERIFY_STEPS holds multiple steps; word splitting intended
(cd "$wt" && bash tools/verify.sh ${RUNNER_VERIFY_STEPS:-all}) ||
  { echo "[E004] verify red in $wt"; exit 4; }
wip_commit

rc=0
"$merge_sh" "$wt" "$msg" || rc=$?
[ "$rc" -eq 0 ] || exit "$rc"
append_rows "$(git -C "$main" rev-parse --short HEAD)" "$((SECONDS / 60))"
prune_leftovers
