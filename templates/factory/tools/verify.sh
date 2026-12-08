#!/usr/bin/env bash
# Compact verification runner (template). Full output -> .verify-logs/<step>.log,
# stdout = one PASS/FAIL line per step + the failing lines only.
#
# Usage: tools/verify.sh [--no-cache] [step ...]
#   steps: format | build | test | security | limits | crap | dry | mutate | test-touched | all | shutdown
#   default: format build test.   all: + security + limits + crap + dry (mutate is opt-in, slow).
#   limits: docs/limits.md registry vs source constants, plans and tests (tools/quality/limits_check.py).
#   crap/dry: ratchet vs tools/quality/baseline/ (new/worse = FAIL). QUALITY_ALL=1 -> whole tree,
#   not only touched. QUALITY_UPDATE=1 -> shrink baseline (`--update`; implies --no-cache). Never
#   use it to admit new debt.
#   test-touched: only the suites whose paths changed vs main (dev red/green loop).
#   shutdown: stop services a step started (no-op until the stack has any; never in `all`).
#   `all` / `test-touched` expand anywhere in the list; duplicates are dropped.
# Exit: 0 all requested steps passed, 1 otherwise.
#
# Result cache: a PASS is stored per step, keyed by the git tree hash of the working tree
# (HEAD + tracked + untracked-not-ignored). Same inputs again -> "PASS <step> (cached)" without
# re-running; only PASS is cached. scope_key narrows a step to the paths it depends on, so an
# edit in one area keeps another area's PASS. Bypass reads: --no-cache or VERIFY_NO_CACHE=1.
# Tree stamp: a green run covering every `all` step records the tree hash (tools/factory/tree_stamp.py);
# merge-worktree.sh passes the steps it does not prove to tools/merge-gate.sh as MERGE_GATE_MISSING.
# The stamp lists only steps proven on the whole tree: run now, or a cached PASS keyed on the full
# tree. A scoped cache hit is left out (its scope may miss an input), so the merge gate re-runs it.
# Timing: every step appends "<iso-time> <step> <seconds>s <PASS|FAIL|CACHED>" to .verify-logs/timing.log.
#
# Fill every <SLOT:...>: commands per stack, error-line patterns, path -> suite map, scope paths.
# Split `test` into several steps (one per suite) when suites are slow; run independent suites
# in parallel background lanes if they don't share resources.

set -u
cd "$(git rev-parse --show-toplevel 2>/dev/null || pwd)" || exit 1
LOG_DIR=".verify-logs"
CACHE_DIR="$LOG_DIR/cache"
mkdir -p "$CACHE_DIR"
FAILED=0
PROVEN=() # steps that passed on exactly this tree (fresh run or full-tree cache hit); the stamp lists only these
TREE=""
NO_READ=0 # --no-cache: ignore cached PASSes but still record fresh ones
[ -n "${VERIFY_NO_CACHE:-}" ] && NO_READ=1
[ -n "${QUALITY_UPDATE:-}" ] && NO_READ=1

# Hash of the full working tree without touching the real index: copy it (keeps the stat cache,
# so only changed files are re-hashed), `add -A`, `write-tree`. Works on a repo with no commits.
tree_hash() {
    local idx="$LOG_DIR/.cache-index" real
    real="$(git rev-parse --git-path index 2>/dev/null)" || return 1
    rm -f "$idx"
    if [ -f "$real" ]; then
        cp "$real" "$idx"
    else
        GIT_INDEX_FILE="$idx" git read-tree HEAD 2>/dev/null || GIT_INDEX_FILE="$idx" git read-tree --empty 2>/dev/null || return 1
    fi
    GIT_INDEX_FILE="$idx" git add -A >/dev/null 2>&1 || { rm -f "$idx"; return 1; }
    GIT_INDEX_FILE="$idx" git write-tree 2>/dev/null
    rm -f "$idx"
}

# Cache key per step: only the paths it reads; every other step keys on the whole tree.
scope_key() {
    local paths="" p h out=""
    case "$1" in
        limits) paths="docs/limits.md tools/quality/limits_check.py .speckit <SLOT:limits-source dirs, e.g. src tests>" ;;
        <SLOT:step-list, e.g. build | test>) paths="<SLOT:paths, e.g. src tests .editorconfig>" ;;
        *) echo "$TREE"; return ;;
    esac
    for p in $paths; do
        h="$(git rev-parse -q --verify "$TREE:$p" 2>/dev/null)" && out="$out$p=$h;"
    done
    printf '%s' "$out" | git hash-object --stdin
}

cache_hit() {  # prints cached summary, returns 0 when the step's inputs already passed
    local f="$CACHE_DIR/$1"
    [ "$NO_READ" -eq 0 ] && [ -n "$TREE" ] && [ -f "$f" ] || return 1
    [ "$(sed -n 1p "$f")" = "$(scope_key "$1")" ] || return 1
    sed -n 2p "$f"
}

cache_store() {
    [ -n "$TREE" ] || return 0
    printf '%s\n%s\n' "$(scope_key "$1")" "$2" >"$CACHE_DIR/$1"
}

ALL_STEPS="format build test security limits crap dry"  # what `all` expands to; a run covering all of them may certify the tree
STAMP="tools/factory/tree_stamp.py"
stamp() { [ -f "$STAMP" ] && "${PYTHON:-python}" "$STAMP" "$@" --repo . >/dev/null 2>&1; return 0; }  # never affects the exit code

log_timing() { printf '%s %s %ss %s\n' "$(date +%Y-%m-%dT%H:%M:%S)" "$1" "$2" "$3" >>"$LOG_DIR/timing.log"; }

excerpt() {  # at most N lines matching pattern, else the log tail
    local log="$1" pattern="$2" max="${3:-30}"
    if grep -qE "$pattern" "$log"; then grep -E "$pattern" "$log" | sort -u | head -n "$max"; else tail -n 15 "$log"; fi
}

report() {
    local step="$1" rc="$2" summary="$3" log="$4" pattern="$5"
    if [ "$rc" -eq 0 ]; then
        echo "PASS $step${summary:+ -- $summary}"
        cache_store "$step" "$summary"
    else
        FAILED=1
        echo "FAIL $step${summary:+ -- $summary} (log: $log)"
        excerpt "$log" "$pattern" | sed 's/^/  /'
    fi
}

ERR='<SLOT:error-line-regex, e.g. error|FAILED|Traceback>'

step_format() { local log="$LOG_DIR/format.log"; <SLOT:format-check-cmd> >"$log" 2>&1; report format $? "" "$log" "$ERR"; }
step_build()  { local log="$LOG_DIR/build.log";  <SLOT:build-cmd> >"$log" 2>&1;        report build $? "" "$log" "$ERR"; }
step_test()   { local log="$LOG_DIR/test.log";   <SLOT:test-cmd> >"$log" 2>&1;         report test $? "$(grep -E '<SLOT:test-summary-regex>' "$log" | tail -n 1)" "$log" "$ERR"; }
step_security() {
    local log="$LOG_DIR/security.log"
    { pre-commit run --all-files; } >"$log" 2>&1
    report security $? "pre-commit (secret scan)" "$log" 'Failed|\[[a-z-]+\]'
}
# Quality gates (ub-mode). Stubs: fill the command; ratchet baselines live in tools/quality/baseline/.
step_limits() {
    local log="$LOG_DIR/limits.log"
    python3 tools/quality/limits_check.py >"$log" 2>&1
    report limits $? "docs/limits.md matches constants, plans, tests" "$log" 'registered|not defined|!=|test|reason'
}
step_crap() {
    local log="$LOG_DIR/crap.log"
    <SLOT:crap-cmd, e.g. python3 tools/quality/gate.py crap> ${QUALITY_ALL:+--all} ${QUALITY_UPDATE:+--update} >"$log" 2>&1
    report crap $? "" "$log" 'NEW|WORSE|FAIL'
}
step_dry() {
    local log="$LOG_DIR/dry.log"
    <SLOT:dry-cmd, e.g. python3 tools/quality/gate.py dry> ${QUALITY_ALL:+--all} ${QUALITY_UPDATE:+--update} >"$log" 2>&1
    report dry $? "" "$log" 'NEW|WORSE|FAIL'
}
step_mutate() {  # opt-in only (not in `all`); changed files only
    local log="$LOG_DIR/mutate.log"
    <SLOT:mutate-cmd -- e.g. mutator on changed server files> >"$log" 2>&1
    report mutate $? "" "$log" 'SURVIVED|UNCOVERED|FAIL'
}
step_shutdown() { echo "PASS shutdown -- nothing to stop (no-op)"; }

touched_steps() {  # changed paths (vs main + uncommitted + staged + untracked) -> steps
    local files out=""
    files="$( { git diff --name-only main...HEAD; git diff --name-only; git diff --name-only --cached; git ls-files --others --exclude-standard; } 2>/dev/null | sort -u)"
    echo "$files" | grep -qE '<SLOT:source-and-test-path-regex>' && out="$out test"
    echo "$files" | grep -qE '^(\.pre-commit-config\.yaml|.*\.md$)' && out="$out security"
    echo "$out"
}

run_step() {  # cache hit -> print and skip; otherwise run and time it
    local s="$1" cached t0=$SECONDS f0=$FAILED
    if [ "$s" != shutdown ] && cached="$(cache_hit "$s")"; then
        echo "PASS $s${cached:+ -- $cached} (cached)"
        log_timing "$s" 0 CACHED
        [ "$(scope_key "$s")" = "$TREE" ] && PROVEN+=("$s")
        return
    fi
    case "$s" in
        format) step_format ;; build) step_build ;; test) step_test ;; security) step_security ;;
        limits) step_limits ;; crap) step_crap ;; dry) step_dry ;; mutate) step_mutate ;;
        shutdown) step_shutdown ;;
        *) echo "FAIL $s -- unknown step"; FAILED=1 ;;
    esac
    if [ "$FAILED" -eq "$f0" ]; then
        log_timing "$s" $((SECONDS - t0)) PASS
        PROVEN+=("$s")
    else
        log_timing "$s" $((SECONDS - t0)) FAIL
    fi
}

args=()
for a in "$@"; do
    if [ "$a" = "--no-cache" ]; then NO_READ=1; else args+=("$a"); fi
done
[ ${#args[@]} -eq 0 ] && args=(format build test)

steps=()
add_step() {
    local x
    for x in ${steps[@]+"${steps[@]}"}; do [ "$x" = "$1" ] && return; done
    steps+=("$1")
}
for a in "${args[@]}"; do
    case "$a" in
        all) for x in $ALL_STEPS; do add_step "$x"; done ;;
        test-touched)
            # shellcheck disable=SC2207
            touched=($(touched_steps))
            if [ ${#touched[@]} -eq 0 ]; then
                echo "PASS test-touched -- no testable paths changed"
            else
                echo "test-touched -> ${touched[*]}"
                for x in "${touched[@]}"; do add_step "$x"; done
            fi
            ;;
        *) add_step "$a" ;;
    esac
done
[ ${#steps[@]} -eq 0 ] && exit 0

TREE="$(tree_hash)"
certify=0
if [ -z "${QUALITY_UPDATE:-}" ]; then
    certify=1
    for x in $ALL_STEPS; do [[ " ${steps[*]} " == *" $x "* ]] || certify=0; done
fi
[ "$certify" -eq 1 ] && stamp begin
for s in "${steps[@]}"; do run_step "$s"; done
[ "$certify" -eq 1 ] && [ "$FAILED" -eq 0 ] && stamp commit --steps "$(IFS=,; echo "${PROVEN[*]+"${PROVEN[*]}"}")"
exit $FAILED
