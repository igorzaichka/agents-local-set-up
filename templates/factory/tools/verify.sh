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
#   test-touched: only the suites whose paths changed vs main (dev red/green loop). With a test selector
#   (below) only the tests nearest to the change, as step `test-selected`.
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
# FAIL memo (FAIL_MEMO_STEPS): the same tree that already failed replays "FAIL <step> ... (cached FAIL)" with its
# failing lines instead of running the suite again. --no-cache runs it once more (a suspected flake); red again =
# replayed from then on. Any edit, a PASS, or FAIL_MEMO_MIN minutes end the memo.
# Step lock: a step already running in this checkout (say, after an agent's tool timeout) is not started twice. The
# second run prints WAIT, then reuses the first one's result; after VERIFY_LOCK_WAIT seconds (default 540, under the
# 600 s cap of an agent's Bash call) it prints "BUSY <step>" and exits 1. BUSY is no test result.
# Hung suite: killed after TEST_TIMEOUT_S = FAIL.
# FAIL test... lines are the red evidence of tools/factory/red_evidence.py, so "tests could not start" is ERROR, and a
# `timed out` FAIL is not accepted as red.
#
# Optional test selector, tools/factory/test_select.sh (none shipped: import graphs are stack-specific). Worth it once
# the suite takes minutes. Without it `test-touched` runs the whole `test` step.
#   test_select.sh            prints the test files to run for the diff vs main, one per line, nearest first and capped
#                             (about 20): changed tests always, then name match, import distance, shared dir. The first
#                             line may be a note `# nearest 20 of 131 affected`. Nothing = no test reaches the change.
#                             `FULL <reason>` = run the whole suite (lockfile, test config, a file it cannot place).
#                             Generated files that everything imports must not count as changed. Exit != 0 = red.
#   test_select.sh run <f>..  runs exactly these files, output and exit code like the test command.
#   TEST_FILES="a b" tools/verify.sh test-touched   runs exactly these files instead of the selection (no selector: the
#                             whole suite, which includes them).
# A selected PASS never counts as `test`: the full suite still has to pass once in the final gate and at merge.
#
# Fill every <SLOT:...>: commands per stack, error-line patterns, path -> suite map, scope paths.
# Split `test` into several steps (one per suite) when suites are slow; run independent suites
# in parallel background lanes if they don't share resources.

set -u
SCRIPT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)" # before the cd below
cd "$(git rev-parse --show-toplevel 2>/dev/null || pwd)" || exit 1
# Inherited by a test that runs `git init` in a scratch dir, these would point it at this repo.
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE
# The tree checked is the cwd's. A worktree's script called from another checkout would test that other tree and
# report its PASS for the worktree.
case "$SCRIPT_ROOT" in
    */.claude/worktrees/*)
        if ! [ "$SCRIPT_ROOT" -ef "$PWD" ]; then
            echo "FAIL wrong tree -- cwd resolves to $PWD, this script belongs to $SCRIPT_ROOT: run it with cwd in that worktree"
            exit 1
        fi
        ;;
esac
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
# Subshell body: every run has its own temp index, removed on any way out.
tree_hash() (
    real="$(git rev-parse --git-path index 2>/dev/null)" || exit 1
    dir="$(mktemp -d "$LOG_DIR/.cache-index.XXXXXX")" || exit 1
    trap 'rm -rf "$dir"' EXIT
    export GIT_INDEX_FILE="$dir/index" # a path in a new dir: git rejects an empty index file
    if [ -f "$real" ]; then
        # -p keeps the mtime. A newer copy defeats git's racy-timestamp check, and an edit of the same size made in
        # the same second hashes as unchanged: a stale cached PASS.
        cp -p "$real" "$GIT_INDEX_FILE" || exit 1
    else
        git read-tree HEAD 2>/dev/null || git read-tree --empty 2>/dev/null || exit 1
    fi
    git add -A >/dev/null 2>&1 || exit 1
    git write-tree 2>/dev/null
)

# Cache key per step: only the paths it reads; every other step keys on the whole tree.
scope_key() {
    local paths="" p h out=""
    case "$1" in
        limits) paths="docs/limits.md tools/quality/limits_check.py .speckit <SLOT:limits-source dirs, e.g. src tests>" ;;
        <SLOT:step-list, e.g. build | test>) paths="<SLOT:paths, e.g. src tests .editorconfig>" ;;
        test-selected) printf '%s\n' "$TREE" "${SELECTED[@]}" | git hash-object --stdin; return ;;
        *) echo "$TREE"; return ;;
    esac
    for p in $paths tools/verify.sh; do # the runner holds the commands: a changed command is a changed input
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
    rm -f "$CACHE_DIR/$1.fail" "$CACHE_DIR/$1.rerun"
    [ -n "$TREE" ] || return 0
    printf '%s\n%s\n' "$(scope_key "$1")" "$2" >"$CACHE_DIR/$1"
}

# FAIL memo. Only steps whose inputs are all in the tree; not one that needs a daemon or the network. Add slow suites.
FAIL_MEMO_STEPS=" test test-selected "
FAIL_MEMO_MIN=60 # a cause outside the tree after all (machine overloaded, service down) must not stay red for ever

fail_key() { [ "$1" = test-selected ] && scope_key "$1" || echo "$TREE"; } # full tree: a scope may miss the input that was fixed

fail_store() {  # <step> <verdict suffix> <excerpt>
    [[ "$FAIL_MEMO_STEPS" == *" $1 "* ]] && [ -n "$TREE" ] || return 0
    printf '%s\n%s\n%s\n' "$(fail_key "$1")" "$2" "$3" >"$CACHE_DIR/$1.fail"
}

fail_known() {  # 0 when exactly these inputs failed within FAIL_MEMO_MIN
    local f="$CACHE_DIR/$1.fail"
    [[ "$FAIL_MEMO_STEPS" == *" $1 "* ]] && [ -n "$TREE" ] && [ -f "$f" ] || return 1
    [ "$(sed -n 1p "$f")" = "$(fail_key "$1")" ] && [ -z "$(find "$f" -mmin "+$FAIL_MEMO_MIN" 2>/dev/null)" ]
}

rerun_spent() { [ "$(cat "$CACHE_DIR/$1.rerun" 2>/dev/null)" = "$(fail_key "$1")" ]; }

fail_replay() {  # prints the known FAIL, returns 0; 1 = the step has to run
    local why="these inputs already failed; fix the cause, or --no-cache for one fresh run"
    fail_known "$1" || return 1
    if [ "$NO_READ" -eq 1 ]; then
        rerun_spent "$1" || return 1
        why="also failed the fresh --no-cache run, so it is no flake; fix the cause or report it"
    fi
    echo "FAIL $1 -- $(sed -n 2p "$CACHE_DIR/$1.fail") (cached FAIL: $why)"
    sed '1,2d;/^$/d' "$CACHE_DIR/$1.fail"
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
    if [ "$rc" -eq 0 ] && head -n 1 "$log" 2>/dev/null | grep -qE "^SKIP $step\b"; then
        head -n 1 "$log" # a slot without a tool says so (`echo "SKIP dry: <why>"`): nothing was checked, so no PASS
    elif [ "$rc" -eq 0 ]; then
        echo "PASS $step${summary:+ -- $summary}"
        cache_store "$step" "$summary"
    else
        FAILED=1
        local lines
        lines="$(excerpt "$log" "$pattern" | sed 's/^/  /')"
        echo "FAIL $step${summary:+ -- $summary} (log: $log)"
        printf '%s\n' "$lines"
        fail_store "$step" "${summary:+$summary }(log: $log)" "$lines"
    fi
}

TEST_TIMEOUT_S="${VERIFY_TEST_TIMEOUT:-1800}" # a hung suite would hold the step lock; too slow = find the slow test
# shellcheck disable=SC2329 # run by `bash -c test_cmd`, so the slot may hold any shell command
test_cmd() { <SLOT:test-cmd>; }
export -f test_cmd

# Runs a command with the suite timeout (none where `timeout` is missing or is the unrelated Windows tool).
bounded() { if timeout 5 true >/dev/null 2>&1; then timeout -k 10 "$TEST_TIMEOUT_S" "$@"; else "$@"; fi; }
test_verdict() {  # <step> <rc> <summary> <log>
    case "$2" in
        126 | 127) # no such command: nothing was tested, so no FAIL line (it would count as red evidence)
            FAILED=1
            echo "ERROR $1 -- the test command could not start (exit $2, log: $4)"
            tail -n 5 "$4" | sed 's/^/  /' ;;
        124 | 137 | 143) report "$1" 1 "timed out after ${TEST_TIMEOUT_S}s" "$4" "$ERR" ;;
        *) report "$1" "$2" "$3" "$4" "$ERR" ;;
    esac
}

ERR='<SLOT:error-line-regex, e.g. error|FAILED|Traceback>'

step_format() { local log="$LOG_DIR/format.log"; <SLOT:format-check-cmd> >"$log" 2>&1; report format $? "" "$log" "$ERR"; }
step_build()  { local log="$LOG_DIR/build.log";  <SLOT:build-cmd> >"$log" 2>&1;        report build $? "" "$log" "$ERR"; }
test_summary() { grep -E '<SLOT:test-summary-regex>' "$1" | tail -n 1; }
step_test()   { local log="$LOG_DIR/test.log" rc; bounded bash -c test_cmd >"$log" 2>&1; rc=$?; test_verdict test "$rc" "$(test_summary "$log")" "$log"; }
step_test_selected() {
    local log="$LOG_DIR/test-selected.log" rc sum
    bounded bash "$SELECTOR" run "${SELECTED[@]}" >"$log" 2>&1
    rc=$?
    sum="$(test_summary "$log")"
    test_verdict test-selected "$rc" "${#SELECTED[@]} file(s)${SELECT_NOTE:+ ($SELECT_NOTE)}${sum:+, $sum}" "$log"
}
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

SELECTOR="tools/factory/test_select.sh"
SELECTED=()
SELECT_NOTE=""

# `test` part of test-touched: picks the step to add (`test`, `test-selected` or none) and fills SELECTED.
select_tests() {
    local out f
    if [ -n "${TEST_FILES+x}" ]; then
        read -r -a SELECTED <<<"$TEST_FILES"
        SELECT_NOTE="TEST_FILES"
        [ ${#SELECTED[@]} -gt 0 ] || { echo "ERROR test-touched -- TEST_FILES names no file"; FAILED=1; return; }
        for f in "${SELECTED[@]}"; do
            [ -f "$f" ] || { echo "ERROR test-touched -- TEST_FILES: no file $f"; FAILED=1; return; }
        done
        if [ -f "$SELECTOR" ]; then add_step test-selected; else echo "test-touched -> whole suite (no $SELECTOR)"; add_step test; fi
        return
    fi
    [ -f "$SELECTOR" ] || { add_step test; return; }
    if ! out="$(bash "$SELECTOR" 2>"$LOG_DIR/test-select.log")"; then
        echo "ERROR test-touched -- $SELECTOR failed (log: $LOG_DIR/test-select.log)"
        tail -n 5 "$LOG_DIR/test-select.log" | sed 's/^/  /'
        FAILED=1
        return
    fi
    out="${out//$'\r'/}" # Windows tools print CRLF
    case "$out" in
        FULL*) echo "test-touched -> whole suite (${out#FULL })"; add_step test; return ;;
        "# "*) SELECT_NOTE="${out%%$'\n'*}"; SELECT_NOTE="${SELECT_NOTE#\# }" ;;
    esac
    while IFS= read -r f; do
        [[ -z "$f" || "$f" == "# "* ]] || SELECTED+=("$f")
    done <<<"$out"
    if [ ${#SELECTED[@]} -eq 0 ]; then echo "PASS test-touched -- no test reaches the changed files"; else add_step test-selected; fi
}

HELD=""
trap '[ -z "$HELD" ] || rm -rf "$HELD"' EXIT

# Takes .verify-logs/<name>.lock, waiting while a live verify.sh holds it; 1 = still busy after VERIFY_LOCK_WAIT.
# A dead pid, or no pid file for 10 s, is a stale lock.
step_lock() {
    local s="$1" lock pid waited=0 max="${VERIFY_LOCK_WAIT:-540}"
    lock="$LOG_DIR/${s/#test-selected/test}.lock" # never two test runs in one checkout
    while ! mkdir "$lock" 2>/dev/null; do
        pid="$(cat "$lock/pid" 2>/dev/null)"
        if { [ -n "$pid" ] && ! kill -0 "$pid" 2>/dev/null; } || { [ -z "$pid" ] && [ "$waited" -ge 10 ]; }; then
            rm -rf "$lock"
            continue
        fi
        if [ "$waited" -ge "$max" ]; then
            echo "BUSY $s -- still running in pid ${pid:-?} after ${waited}s; run it again, a finished result is reused"
            return 1
        fi
        [ "$waited" -eq 0 ] && echo "WAIT $s -- already running in pid ${pid:-?}; waiting up to ${max}s"
        sleep 2
        waited=$((waited + 2))
    done
    HELD="$lock"
    echo "$$" >"$lock/pid"
    [ "$waited" -eq 0 ] || TREE="$(tree_hash)" # the tree may have changed while waiting
}
unlock() { rm -rf "$HELD"; HELD=""; }

known_result() {  # cached PASS or known FAIL -> print it, 0; 1 = the step has to run
    local s="$1" cached
    if cached="$(cache_hit "$s")"; then
        echo "PASS $s${cached:+ -- $cached} (cached)"
        log_timing "$s" 0 CACHED
        [ "$(scope_key "$s")" = "$TREE" ] && PROVEN+=("$s")
        return 0
    fi
    fail_replay "$s" || return 1
    FAILED=1
    log_timing "$s" 0 CACHED-FAIL
}

run_step() {  # known result -> print and skip; otherwise run and time it under the step lock
    local s="$1" t0 f0=$FAILED again=0
    if [ "$s" = shutdown ]; then step_shutdown; return; fi
    known_result "$s" && return
    step_lock "$s" || { FAILED=1; log_timing "$s" 0 BUSY; return; }
    if known_result "$s"; then unlock; return; fi # the run that held the lock may have just settled it
    [ "$NO_READ" -eq 1 ] && fail_known "$s" && again=1
    t0=$SECONDS
    FAILED=0 # this step's own result; an earlier red is put back below
    case "$s" in
        format) step_format ;; build) step_build ;; test) step_test ;; security) step_security ;;
        limits) step_limits ;; crap) step_crap ;; dry) step_dry ;; mutate) step_mutate ;;
        test-selected) step_test_selected ;;
        *) echo "FAIL $s -- unknown step"; FAILED=1 ;;
    esac
    unlock
    [ "$again" -eq 1 ] && fail_known "$s" && fail_key "$s" >"$CACHE_DIR/$s.rerun" # its one fresh run is used up
    if [ "$FAILED" -eq 0 ]; then
        log_timing "$s" $((SECONDS - t0)) PASS
        [ "$s" = test-selected ] || PROVEN+=("$s")
    else
        log_timing "$s" $((SECONDS - t0)) FAIL
    fi
    [ "$f0" -eq 0 ] || FAILED=1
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
            [ -n "${TEST_FILES+x}" ] && [[ " ${touched[*]-} " != *" test "* ]] && touched+=(test)
            if [ ${#touched[@]} -eq 0 ]; then
                echo "PASS test-touched -- no testable paths changed"
            else
                echo "test-touched -> ${touched[*]}"
                for x in "${touched[@]}"; do if [ "$x" = test ]; then select_tests; else add_step "$x"; fi; done
            fi
            ;;
        *) add_step "$a" ;;
    esac
done
[ ${#steps[@]} -eq 0 ] && exit $FAILED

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
