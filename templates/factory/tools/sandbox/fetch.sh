#!/usr/bin/env bash
# Bring the sandbox's main back as a git bundle into ref refs/sandbox/<name>/main, show it, optionally fast-forward main.
# usage: bash tools/sandbox/fetch.sh [--name NAME] [--apply]
# Without --apply the working tree and main are never touched. The fetched side is untrusted: read in a --network none
# container with the volume read-only, fsck'd in a scratch repo, merged with hooks off, none of its code run. The gate
# paths and the baseline rule come from tools/merge-worktree.sh on HOST main, never from the fetched side.
# Never pushes. Exit: 2 refused (not on main, not a fast-forward, gate list unreadable), 3 main dirty, 6 gate files changed
# (a person who has read the diff sets MERGE_ALLOW_GATE_CHANGES=1).
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
usage="usage: bash tools/sandbox/fetch.sh [--name NAME] [--apply]"
die() { echo "refusing: $1" >&2; exit "${2:-2}"; }
dk() { MSYS_NO_PATHCONV=1 docker "$@"; }
name="" apply=0
while [ $# -gt 0 ]; do
  case "$1" in
    --name) [ $# -ge 2 ] || die "$usage"; name="$2"; shift 2 ;;
    --apply) apply=1; shift ;;
    *) die "$usage" ;;
  esac
done
repo="$(git -C "$here" rev-parse --show-toplevel 2>/dev/null)" || die "not a git repo"
name="$(printf '%s' "${name:-$(basename "$repo")}" | tr '[:upper:]' '[:lower:]' | sed 's/[^a-z0-9_.-]/-/g; s/^[^a-z0-9]*//')"
[ -n "$name" ] || die "--name needs letters or digits"
vol="factory-sandbox-$name" img="factory-sandbox-$name:agent" ref="refs/sandbox/$name/main"
g() { git -C "$repo" -c core.hooksPath=/dev/null "$@"; }
g rev-parse --verify -q refs/heads/main >/dev/null || die "no local branch main"
{ command -v docker >/dev/null && dk info >/dev/null 2>&1; } || die "no Docker daemon: install or start Docker, then rerun"
dk volume inspect "$vol" >/dev/null 2>&1 || die "no volume $vol: run bash tools/sandbox/run.sh first (--name?)"
dk image inspect "$img" >/dev/null 2>&1 || die "no image $img: run bash tools/sandbox/run.sh --check first"

# The gate: two assignments in host main's merge-worktree.sh, read as text (never sourced).
src="$(g show main:tools/merge-worktree.sh 2>/dev/null)" || die "tools/merge-worktree.sh is not on host main, so the gate paths are unknown"
paths="$(awk '/^gate_paths=\(/{f=1} f{print} f && /\)/{exit}' <<<"$src" | sed 's/^gate_paths=(//; s/).*//; s/#.*//' | tr -d "'\"\r")"
baselines="$(sed -n 's/^baselines=//p' <<<"$src" | head -n 1 | sed 's/[ #].*//' | tr -d "'\"\r")"
read -ra gate_paths <<<"$(tr '\n' ' ' <<<"$paths")"
{ [ ${#gate_paths[@]} -gt 0 ] && [ -n "$baselines" ]; } || die "cannot read gate_paths and baselines from tools/merge-worktree.sh on host main"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
dk run --rm --network none --cap-drop ALL --security-opt no-new-privileges --pids-limit 256 -v "$vol:/work:ro" "$img" \
  sandbox-entry bundle >"$tmp/sb.bundle" || die "could not read the bundle from the volume" 1
git init -q --bare "$tmp/chk"
{ git -C "$tmp/chk" -c fetch.fsckObjects=true fetch -q "$tmp/sb.bundle" +refs/heads/main:refs/heads/main &&
  git -C "$tmp/chk" fsck --no-dangling >/dev/null; } || die "the bundle is damaged or fails fsck; nothing was fetched"
g fetch -q "$tmp/chk" "+refs/heads/main:$ref"

mb="$(g merge-base main "$ref")" || die "sandbox main shares no history with host main (wrong --name?); fetched into $ref"
new="$(g rev-list --count "main..$ref")" back="$(g rev-list --count "$ref..main")"
[ "$new" != 0 ] || { echo "nothing new: sandbox main has no commits beyond host main"; exit 0; }
echo "$new commit(s) in the sandbox that host main lacks:"
g log --oneline "main..$ref" | head -n 30
g diff --stat "$mb" "$ref" | tail -n 15
changed="$(g -c core.quotePath=false diff --name-only --no-renames "$mb" "$ref" -- "${gate_paths[@]}" | while IFS= read -r f; do
  if [[ "$f" == "$baselines"* ]] && g cat-file -e "$ref:$f" 2>/dev/null; then
    [ "$(g diff --numstat --no-renames "$mb" "$ref" -- "$f" | cut -f1)" = 0 ] && continue # only removed lines: paid-down debt
  fi
  echo "$f"
done)"
if [ -n "$changed" ]; then
  echo "gate files changed vs host main (a person must read them):"
  printf '%s\n' "$changed" | head -n 30 | awk '{print "  " $0}'
else
  echo "gate files changed vs host main: none"
fi
[ "$back" = 0 ] || echo "host main has $back commit(s) the sandbox lacks: not a fast-forward"
[ "$apply" = 1 ] || { echo "read it: git log -p main..$ref; bring it in: bash tools/sandbox/fetch.sh --name $name --apply"; exit 0; }

[ "$(g branch --show-current)" = main ] || die "the host checkout is not on main (git switch main)"
[ -z "$(g status --porcelain --untracked-files=no)" ] || { g status --short; die "main has uncommitted changes" 3; }
[ "$back" = 0 ] || die "not a fast-forward: merge or rebase $ref on host main yourself"
# A fast-forward silently replaces an ignored file (.env) with the committed one: refuse when a path the sandbox adds exists on the host.
clash="$(g -c core.quotePath=false diff --name-only --no-renames --diff-filter=A main "$ref" | while IFS= read -r f; do
  if [ -e "$repo/$f" ] || [ -L "$repo/$f" ]; then echo "$f"; fi
done)"
if [ -n "$clash" ]; then
  echo "the sandbox adds files that already exist on the host, untracked or ignored (a merge would overwrite them):" >&2
  printf '%s\n' "$clash" | head -n 30 | awk '{print "  " $0}' >&2
  die "move them away or rename them in the sandbox, then rerun; main and those files are untouched"
fi
if [ -n "$changed" ] && [ "${MERGE_ALLOW_GATE_CHANGES:-}" != 1 ]; then
  echo "[E004] gate files differ from host main -- refusing, main untouched ($ref kept)" >&2
  die "read \`git diff main $ref -- <file>\`, then rerun with MERGE_ALLOW_GATE_CHANGES=1" 6
fi
g merge -q --ff-only --no-overwrite-ignore "$ref"
g log --oneline -1
