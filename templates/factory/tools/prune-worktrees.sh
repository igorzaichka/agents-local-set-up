#!/usr/bin/env bash
# Prune stale agent worktrees and their branches in one repo. Dry-run by default.
# usage: tools/prune-worktrees.sh <repo> [--apply] [--base <branch>] [--min-age-hours H]
# Only touches <repo>/.claude/worktrees/ and local branches; never pushes, never --force on dirty work.
#   REMOVE  registered worktree: not locked, clean (status --porcelain empty; ignored files allowed),
#           and its branch adds nothing to <base> (ancestor, or squash-merged: merge tree == base tree).
#   RMDIR   orphan dir (not registered with git) that is empty: Windows lock leftover.
#   DELETE  branch not checked out anywhere that adds nothing to <base>.
#   --min-age-hours H: worktrees/dirs younger than H hours are kept as YOUNG (live agents); default 0.
#   HUMAN   everything else (locked, dirty, unique commits, non-empty orphan, detached): listed, kept.
# Exit 0 always on success; 2 bad usage. Output is line-oriented for hq to collect.
set -euo pipefail
apply=0; base=main; repo=""; min_age=0
while [ $# -gt 0 ]; do
  case "$1" in
    --apply) apply=1 ;;
    --base) base="$2"; shift ;;
    --min-age-hours) min_age="$2"; shift ;;
    -h|--help) sed -n '2,11p' "$0"; exit 0 ;;
    *) [ -z "$repo" ] || { echo "usage: $0 <repo> [--apply] [--base <branch>] [--min-age-hours H]"; exit 2; }; repo="$1" ;;
  esac
  shift
done
[ -n "$repo" ] || { echo "usage: $0 <repo> [--apply] [--base <branch>] [--min-age-hours H]"; exit 2; }
top=$(git -C "$repo" rev-parse --show-toplevel)
cd "$top"
git rev-parse --verify -q "refs/heads/$base" >/dev/null || { echo "no branch $base in $top"; exit 2; }
wtroot="$top/.claude/worktrees"
base_tree=$(git rev-parse "$base^{tree}")
mode=$([ $apply = 1 ] && echo apply || echo dry-run)
echo "# $top ($mode, base $base)"

# True when <ref> holds nothing that <base> lacks: plain ancestor, or squash-merged (merging changes nothing).
contained() {
  git merge-base --is-ancestor "$1" "$base" && return 0
  local t; t=$(git merge-tree --write-tree "$base" "$1" 2>/dev/null | head -1) || return 1
  [ "$t" = "$base_tree" ]
}

now=$(date +%s)
young() { [ $(( (now - $(stat -c %Y "$1")) / 3600 )) -lt "$min_age" ]; }  # mtime of the dir / its .git file

remove_wt() {  # Windows holds locks briefly: retry, as merge-worktree.sh does.
  local i
  for ((i = 1; i <= ${PRUNE_REMOVE_TRIES:-5}; i++)); do
    git worktree remove --force "$1" 2>/dev/null || true
    [ -e "$1" ] || return 0
    sleep "${PRUNE_REMOVE_SLEEP:-1}"
  done
  echo "  left on disk (locked?): $1"
}

n_rm=0; n_human=0; n_br=0
declare -A registered=() checked_out=()
path=""; br=""; locked=0
flush() {
  [ -n "$path" ] || return 0
  [ -n "$br" ] && checked_out[$br]=1
  registered[$path]=1
  case "$path/" in "$wtroot"/*) ;; *) path=""; return 0 ;; esac
  local why=""
  if [ -e "$path/.git" ] && young "$path/.git"; then echo "YOUNG  $path [$br]"; path=""; return 0; fi
  if [ $locked = 1 ]; then why="locked"
  elif [ ! -d "$path" ]; then why=""  # missing dir: `worktree prune` handles it
  elif [ -n "$(git -C "$path" status --porcelain 2>/dev/null)" ]; then
    local n other
    n=$(git -C "$path" status --porcelain | wc -l)
    other=$(git -C "$path" status --porcelain | grep -cv ' \.speckit/' || true)
    why="dirty $n files ($([ "$other" = 0 ] && echo ".speckit only" || echo "$other outside .speckit"), last commit $(git -C "$path" log -1 --format=%cr))"
  elif [ -z "$br" ]; then why="detached"
  elif ! contained "$br"; then why="$(git rev-list --count "$base..$br") commits not in $base"
  fi
  if [ -n "$why" ]; then echo "HUMAN  $path [$br] $why"; n_human=$((n_human + 1))
  elif [ -d "$path" ]; then
    echo "REMOVE $path [$br]"; n_rm=$((n_rm + 1))
    if [ $apply = 1 ]; then
      remove_wt "$path"
      if [ ! -e "$path" ]; then git branch -D "$br" >/dev/null; unset "checked_out[$br]"; fi
    fi
  fi
  path=""
}
while IFS= read -r line; do
  case "$line" in
    "worktree "*) flush; path="${line#worktree }"; br=""; locked=0 ;;
    "branch refs/heads/"*) br="${line#branch refs/heads/}" ;;
    locked*) locked=1 ;;
  esac
done < <(git worktree list --porcelain)
flush

# Orphan dirs: on disk under .claude/worktrees but unknown to git.
if [ -d "$wtroot" ]; then
  for d in "$wtroot"/*/; do
    [ -d "$d" ] || continue
    d="${d%/}"
    [ -n "${registered[$d]:-}" ] && continue
    young "$d" && { echo "YOUNG  $d"; continue; }
    if [ -z "$(ls -A "$d")" ]; then
      echo "RMDIR  $d"; n_rm=$((n_rm + 1))
      [ $apply = 1 ] && { rmdir "$d" 2>/dev/null || echo "  left on disk (locked?): $d"; }
    else
      echo "HUMAN  $d orphan dir not empty"; n_human=$((n_human + 1))
    fi
  done
fi

if [ $apply = 1 ]; then git worktree prune; else git worktree prune -n -v 2>&1 | sed 's/^/PRUNE  /'; fi

# Branches no worktree uses.
while IFS= read -r b; do
  [ "$b" = "$base" ] && continue
  [ -n "${checked_out[$b]:-}" ] && continue
  if contained "$b"; then
    echo "DELETE branch $b"; n_br=$((n_br + 1))
    [ $apply = 1 ] && git branch -D "$b" >/dev/null
  else
    echo "HUMAN  branch $b $(git rev-list --count "$base..$b") commits not in $base"; n_human=$((n_human + 1))
  fi
done < <(git for-each-ref --format='%(refname:short)' refs/heads/)

echo "summary: $mode remove=$n_rm branches=$n_br human=$n_human"
