#!/usr/bin/env bash
# Container entry for one eval run: build the eval repo, check it is green, run the session
# (recorded with asciinema when EVAL_RECORD=1), grade it (result.json), leak-check every output.
set -euo pipefail
OUT=/out
SRC=/src/factory-eval
WORK=/work/slugkit
TASK="${EVAL_TASK:-slugify}" # factory-eval/tasks/<name>/
IDLE=1.5     # recording: seconds; longer pauses (model thinking) are cut to this
TARGET_S=100 # recording: GIF length to aim for

mkdir -p /work
python3 "$SRC/prepare.py" /src "$WORK" "$TASK" "${EVAL_TEMPLATE:-/src}" # eval.sh --template-ref: /template
(cd "$WORK" && tools/verify.sh all) || {
    echo "eval repo is not green before the run" >&2
    exit 1
}

if [ "${EVAL_RECORD:-0}" = 1 ]; then
    asciinema rec --overwrite -q --idle-time-limit "$IDLE" --cols 110 --rows 34 \
        -c "bash $SRC/session.sh" "$OUT/demo.cast"
else
    bash "$SRC/session.sh"
fi

# Grade. Stage transcripts live under the main checkout's session key; review logs in the worktree.
wt="$(git -C "$WORK" worktree list --porcelain | awk '/^worktree /{print $2}' | grep '/.claude/worktrees/' | head -n 1 || true)"
python3 "$WORK/tools/factory-metrics.py" --repo "$WORK" --json >"$OUT/metrics.json" 2>/dev/null || true
set +e
python3 "$SRC/check_run.py" --stream "$OUT/run.jsonl" --main "$WORK" ${wt:+--worktree "$wt"} \
    --metrics "$OUT/metrics.json" --wall-seconds "$(cat "$OUT/claude-wall-seconds" 2>/dev/null || echo 0)" \
    --task "$TASK" --task-file "$SRC/tasks/$TASK/task.json" --rev "${EVAL_REV:-unknown}" >"$OUT/result.json"
graded=$?
set -e

if [ "${EVAL_RECORD:-0}" = 1 ]; then
    # GIF pacing: the longest idle cap (1.5-5 s) that keeps playback <= TARGET_S, so short runs stay
    # readable; long runs keep 1.5 s and get sped up to TARGET_S instead.
    read -r gif_idle speed < <(
        python3 - "$OUT/demo.cast" "$IDLE" "$TARGET_S" <<'PY'
import json, sys
cast, idle, target = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
with open(cast, encoding="utf-8") as f:
    next(f)
    ts = [json.loads(line)[0] for line in f]
gaps = [b - a for a, b in zip([0.0] + ts, ts)]
length = lambda cap: sum(min(g, cap) for g in gaps)  # noqa: E731
caps = [c for c in (5, 4, 3, 2.5, 2, idle) if length(c) <= target] or [idle]
cap = caps[0]
print(cap, f"{max(1.0, length(cap) / target):.1f}")
PY
    )
    agg --speed "$speed" --idle-time-limit "$gif_idle" --font-size 14 --last-frame-duration 6 "$OUT/demo.cast" "$OUT/demo.gif"
    # Terminal frames need few colours: 32 keeps text sharp and the GIF under the repo's 500 KB file limit.
    gifsicle -O3 --colors 32 --batch "$OUT/demo.gif"
fi

# Leak check before anything leaves the container: secret rules + personal denylist + the token itself.
outputs=()
for f in demo.cast run.jsonl metrics.json result.json claude-stderr.log; do
    [ -f "$OUT/$f" ] && outputs+=("$OUT/$f")
done
[ ${#outputs[@]} -gt 0 ] && python3 /src/tools/scan_secrets.py "${outputs[@]}"
for v in CLAUDE_CODE_OAUTH_TOKEN ANTHROPIC_API_KEY; do
    val="${!v:-}"
    if [ -n "$val" ] && grep -qsF "$val" "${outputs[@]}"; then
        echo "LEAK: $v value found in outputs; deleting them" >&2
        rm -f "${outputs[@]}" "$OUT/demo.gif"
        exit 3
    fi
done
exit "$graded"
