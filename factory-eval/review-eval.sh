#!/usr/bin/env bash
# Reviewer eval (host entry, Git Bash or Linux): the template's `review` stage on finished changes with one planted
# defect, and on clean controls. Cases and answer keys: review_cases.py, grading: review_grade.py.
#   bash factory-eval/review-eval.sh [--case NAME]... [--runs N] [--jobs N] [--sonnet MODEL_ID] [--prepare-only]
# --case NAME     one case (repeatable; default: all)
# --runs N        independent runs per case (default 2)
# --jobs N        cases in parallel (default 3)
# --sonnet ID     what the `sonnet` alias means in the review container (e.g. claude-sonnet-5-5)
# --prepare-only  build every case and check that its gates are green; no model call, no token needed
# Needs Docker and CLAUDE_CODE_OAUTH_TOKEN (from `claude setup-token`) or ANTHROPIC_API_KEY in the env.
# Two containers per run: the first prepares the repo from this checkout into a volume, the second runs the review on
# that volume only, so the reviewer cannot read the answer keys.
# Output: factory-eval/out/review-<stamp>/<case>/run-<k>/ (run.jsonl, prompt.txt, result.json).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
root="$(dirname "$here")"
runs=2
jobs=3
prepare_only=0
cases=()
sonnet=""
usage="usage: bash factory-eval/review-eval.sh [--case NAME]... [--runs N] [--jobs N] [--sonnet MODEL_ID] [--prepare-only]"
while [ $# -gt 0 ]; do
    case "$1" in
        --case) cases+=("${2:?$usage}"); shift 2 ;;
        --runs) runs="${2:?$usage}"; shift 2 ;;
        --jobs) jobs="${2:?$usage}"; shift 2 ;;
        --sonnet) sonnet="${2:?$usage}"; shift 2 ;;
        --prepare-only) prepare_only=1; runs=1; shift ;;
        *) echo "$usage" >&2; exit 2 ;;
    esac
done
all="$(python "$here/review_cases.py" list | tr -d '\r')"
[ ${#cases[@]} -gt 0 ] || mapfile -t cases < <(cut -d' ' -f1 <<<"$all")
for c in "${cases[@]}"; do
    grep -q "^$c " <<<"$all" || { echo "unknown case: $c (see: python factory-eval/review_cases.py list)" >&2; exit 2; }
done
if [ "$prepare_only" = 0 ] && [ -z "${CLAUDE_CODE_OAUTH_TOKEN:-}${ANTHROPIC_API_KEY:-}" ]; then
    echo "Set CLAUDE_CODE_OAUTH_TOKEN (run: claude setup-token) or ANTHROPIC_API_KEY first." >&2
    exit 2
fi
drun() { MSYS_NO_PATHCONV=1 docker run --rm "$@"; } # arguments hold container paths
winpath() { cygpath -w "$1" 2>/dev/null || printf '%s' "$1"; }
rev="$(git -C "$root" rev-parse --short HEAD)"
[ -n "$(git -C "$root" status --porcelain -- templates/factory factory-eval claude/guard claude/security)" ] && rev="$rev-dirty"
stamp="$(date +%Y%m%d-%H%M%S)"
base="$here/out/review-$stamp"

if ! docker build -q -t factory-eval "$(winpath "$here")" >/dev/null; then
    docker image inspect factory-eval >/dev/null 2>&1 || { echo "image build failed and no local factory-eval image" >&2; exit 1; }
    echo "WARN image build failed (registry unreachable?); using the existing factory-eval image" >&2
fi

run_case() { # <case> <k>
    local name="$1" k="$2" task slug vol out rc=0
    read -r _ task slug < <(grep "^$name " <<<"$all")
    vol="factory-review-$stamp-$name-$k"
    out="$base/$name/run-$k"
    mkdir -p "$out"
    docker volume create "$vol" >/dev/null
    if drun -v "$(winpath "$root"):/src:ro" -v "$vol:/work" factory-eval \
        bash /src/factory-eval/review-prepare.sh "$name" "$task" "$slug" >"$out/prepare.log" 2>&1; then
        if [ "$prepare_only" = 0 ]; then
            drun -e CLAUDE_CODE_OAUTH_TOKEN -e ANTHROPIC_API_KEY \
                ${sonnet:+-e "ANTHROPIC_DEFAULT_SONNET_MODEL=$sonnet"} \
                -v "$vol:/work" -v "$(winpath "$out"):/out" factory-eval bash /work/review-session.sh "$slug" || rc=$?
        fi
        [ "$rc" -eq 0 ] && echo "done $name run $k" || echo "FAILED $name run $k: session exit $rc"
    else
        rc=1
        echo "FAILED $name run $k: prepare ($out/prepare.log)"
        tail -n 5 "$out/prepare.log"
    fi
    docker volume rm -f "$vol" >/dev/null
    return "$rc"
}

echo "== ${#cases[@]} cases x $runs runs (template $rev) -> $base"
failed=0
active=0
for c in "${cases[@]}"; do
    for k in $(seq 1 "$runs"); do
        if [ "$active" -ge "$jobs" ]; then
            wait -n || failed=1
            active=$((active - 1))
        fi
        run_case "$c" "$k" &
        active=$((active + 1))
    done
done
while [ "$active" -gt 0 ]; do
    wait -n || failed=1
    active=$((active - 1))
done
if [ "$prepare_only" = 1 ]; then
    rm -rf "$base"
    [ "$failed" = 0 ] && echo "every case prepared, gates green"
    exit "$failed"
fi

# Leak check before anything is read or shared: secret rules, then the token itself.
mapfile -t outputs < <(find "$base" -type f)
python "$root/tools/scan_secrets.py" "${outputs[@]}" || echo "WARN secret scan has findings: do not share $base" >&2
for v in CLAUDE_CODE_OAUTH_TOKEN ANTHROPIC_API_KEY; do
    val="${!v:-}"
    if [ -n "$val" ] && grep -rqsF -- "$val" "$base"; then
        echo "LEAK: $v value found in the outputs; deleting them" >&2
        rm -rf "$base"
        exit 3
    fi
done
echo "== grade"
python "$here/review_grade.py" "$base" --rev "$rev"
