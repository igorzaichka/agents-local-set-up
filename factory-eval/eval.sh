#!/usr/bin/env bash
# Factory eval (host entry, Git Bash or Linux): run the template end to end on fixed tasks in Docker,
# grade every run, compare each task with its entry in factory-eval/baseline.json.
#   bash factory-eval/eval.sh [--task NAME]... [--runs N] [--record]
# --task NAME  a task from factory-eval/tasks/ (repeatable; default: all tasks)
# --runs N     independent runs per task (fresh container each; default 2: runs vary, medians need >= 2)
# --record     also record run 1 of the slugify task as asciinema cast + GIF (the README demo)
# Needs Docker and CLAUDE_CODE_OAUTH_TOKEN (from `claude setup-token`) or ANTHROPIC_API_KEY in the env.
# Output: factory-eval/out/<stamp>/<task>/run-<k>/ (result.json, run.jsonl, metrics.json, demo.gif with --record).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
root="$(dirname "$here")"
runs=2
record=0
tasks=()
usage="usage: bash factory-eval/eval.sh [--task NAME]... [--runs N] [--record]"
while [ $# -gt 0 ]; do
    case "$1" in
        --task) tasks+=("$2"); shift 2 ;;
        --runs) runs="$2"; shift 2 ;;
        --record) record=1; shift ;;
        *) echo "$usage" >&2; exit 2 ;;
    esac
done
if [ ${#tasks[@]} -eq 0 ]; then
    for d in "$here"/tasks/*/; do tasks+=("$(basename "$d")"); done
fi
for t in "${tasks[@]}"; do
    [ -f "$here/tasks/$t/task.json" ] || { echo "unknown task: $t (see factory-eval/tasks/)" >&2; exit 2; }
done
if [ -z "${CLAUDE_CODE_OAUTH_TOKEN:-}${ANTHROPIC_API_KEY:-}" ]; then
    echo "Set CLAUDE_CODE_OAUTH_TOKEN (run: claude setup-token) or ANTHROPIC_API_KEY first." >&2
    exit 2
fi
winpath() { cygpath -w "$1" 2>/dev/null || printf '%s' "$1"; }
rev="$(git -C "$root" rev-parse --short HEAD)"
[ -n "$(git -C "$root" status --porcelain -- templates/factory factory-eval)" ] && rev="$rev-dirty"
base="$here/out/$(date +%Y%m%d-%H%M%S)"

if ! docker build -q -t factory-eval "$(winpath "$here")" >/dev/null; then
    # Rebuild needs Docker Hub; offline or a DNS hiccup -> reuse the last good image if there is one.
    docker image inspect factory-eval >/dev/null 2>&1 || { echo "image build failed and no local factory-eval image" >&2; exit 1; }
    echo "WARN image build failed (registry unreachable?); using the existing factory-eval image" >&2
fi
results=()
for t in "${tasks[@]}"; do
    for k in $(seq 1 "$runs"); do
        out="$base/$t/run-$k"
        mkdir -p "$out"
        rec=0
        [ "$record" = 1 ] && [ "$t" = slugify ] && [ "$k" = 1 ] && rec=1
        echo "== $t run $k/$runs (template $rev) -> $out"
        # Token goes in by name only (-e VAR), never on the command line.
        MSYS_NO_PATHCONV=1 docker run --rm \
            -e CLAUDE_CODE_OAUTH_TOKEN -e ANTHROPIC_API_KEY \
            -e EVAL_REV="$rev" -e EVAL_RECORD="$rec" -e EVAL_TASK="$t" \
            -v "$(winpath "$root"):/src:ro" -v "$(winpath "$out"):/out" \
            factory-eval bash /src/factory-eval/run-in-container.sh || echo "$t run $k: exit $? (graded in result.json)"
        [ -f "$out/result.json" ] && results+=("$out/result.json")
    done
done

[ ${#results[@]} -gt 0 ] || { echo "no run produced result.json" >&2; exit 1; }
echo "== compare with baseline"
python "$here/compare.py" "${results[@]}"
