#!/usr/bin/env bash
# Run the backlog-runner unattended in a container instead of with your own user's rights (README.md next to this file).
# usage: bash tools/sandbox/run.sh [--name NAME] [--check | --shell | --remove [--force]] [PROMPT...]
#   (default)  claude -p --agent backlog-runner on a clone of committed main; needs CLAUDE_CODE_OAUTH_TOKEN or ANTHROPIC_API_KEY
#   --check    no model call: build, clone, `tools/verify.sh all` inside (proves the toolchain is in the image)
#   --shell    no token: bash in the clone (interactive on a TTY, else runs the script from stdin)
#   --remove   delete the volume; refused while it holds work the host lacks, unless --force
# The code goes in as a git bundle of main on stdin (no mount, no remote, no docker socket); the agent sits on an --internal
# network whose only way out is a squid proxy with an allowlist (allowed-domains.txt). The volume keeps clone, worktrees,
# logs and HOME, so a rerun resumes. Result back: bash tools/sandbox/fetch.sh. Env (optional): SANDBOX_MEMORY, SANDBOX_CPUS,
# SANDBOX_TIMEOUT (limit for one model run, as in `timeout`: 90m, 6h; default 24h, 0 = none).
# Exit: claude's own code for a model run, 124 at the time limit, 1 when its background agents were cut off; 2 refused (precondition, running, sandbox/host diverged, unmerged work); 1 other.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
usage="usage: bash tools/sandbox/run.sh [--name NAME] [--check | --shell | --remove [--force]] [PROMPT...]"
die() { echo "refusing: $*" >&2; exit 2; }
dk() { MSYS_NO_PATHCONV=1 docker "$@"; } # container paths must not be rewritten by Git Bash
name="" mode=run force=0
while [ $# -gt 0 ]; do
  case "$1" in
    --name) [ $# -ge 2 ] || die "$usage"; name="$2"; shift 2 ;;
    --check | --shell | --remove) [ "$mode" = run ] || die "$usage"; mode="${1#--}"; shift ;;
    --force) force=1; shift ;;
    --) shift; break ;;
    -*) die "$usage" ;;
    *) break ;;
  esac
done
[ "$force" = 0 ] || [ "$mode" = remove ] || die "$usage"  # --force only with --remove
[ "$mode" = run ] || [ $# -eq 0 ] || die "$usage"         # a prompt only for a model run
prompt="${*:-Run the lowest open milestone}"

repo="$(git -C "$here" rev-parse --show-toplevel 2>/dev/null)" || die "not a git repo: the sandbox clones the committed main of this project"
name="$(printf '%s' "${name:-$(basename "$repo")}" | tr '[:upper:]' '[:lower:]' | sed 's/[^a-z0-9_.-]/-/g; s/^[^a-z0-9]*//')"
[ -n "$name" ] || die "--name needs letters or digits"
base="factory-sandbox-$name"
vol="$base" net="$base" img="$base" agent="$base-agent" proxy="$base-proxy"
hard=(--cap-drop ALL --security-opt no-new-privileges --pids-limit 2048)
git -C "$repo" rev-parse --verify -q refs/heads/main >/dev/null || die "no local branch main: the sandbox clones it (git branch -m main)"
if [ "$mode" != remove ]; then
  git -C "$repo" cat-file -e main:tools/guard/guard.py 2>/dev/null ||
    die "tools/guard/guard.py is not committed on main: your user-scope guard is not visible in the container, so the pre hook would block every call (copy claude/guard/ into tools/guard/ and commit)"
  [ "$mode" != run ] || [ -n "${CLAUDE_CODE_OAUTH_TOKEN:-}${ANTHROPIC_API_KEY:-}" ] ||
    die "set CLAUDE_CODE_OAUTH_TOKEN (claude setup-token) or ANTHROPIC_API_KEY for a model run"
fi
{ command -v docker >/dev/null && dk info >/dev/null 2>&1; } || die "no Docker daemon: install or start Docker, then rerun"
# Checked again after the build and after the clone (minutes pass): a second start must change nothing of the first.
busy() { [ -z "$(dk ps -q --filter "name=^/$agent\$" --filter "name=^/$proxy\$")" ] || die "already running: $agent (one run per name; --name NAME for a second sandbox)"; }
busy
cleanup() { dk rm -f "$agent" "$proxy" >/dev/null 2>&1 || true; dk network rm "$net" >/dev/null 2>&1 || true; }

if [ "$mode" = remove ]; then
  dk volume inspect "$vol" >/dev/null 2>&1 || { cleanup; echo "no volume $vol: nothing to remove"; exit 0; }
  if [ "$force" = 0 ]; then
    dk image inspect "$img:agent" >/dev/null 2>&1 || die "image $img:agent is gone, so the volume cannot be inspected: --check rebuilds it, or --remove --force"
    st="$(dk run --rm --network none "${hard[@]}" -v "$vol:/work:ro" "$img:agent" sandbox-entry status | tr -d '\r')"
    sb="$(sed -n 's/^main //p' <<<"$st")"
    lost="$(grep -E '^(branch|worktree) ' <<<"$st" || true)"
    if [ -n "$sb" ] && ! git -C "$repo" merge-base --is-ancestor "$sb" main 2>/dev/null; then
      lost="sandbox main $sb has commits host main lacks${lost:+$'\n'}$lost"
    fi
    [ -z "$lost" ] || {
      printf 'the sandbox holds work the host does not have:\n%s\n' "$lost" >&2
      die "bring it back: bash tools/sandbox/fetch.sh --name $name --apply; or drop it: --remove --force"
    }
  fi
  dk volume rm "$vol" >/dev/null
  cleanup
  echo "removed volume $vol (images $img:agent and $img:proxy stay: docker rmi)"
  exit 0
fi

ctx="$(cygpath -w "$here" 2>/dev/null || printf '%s' "$here")"
for t in agent proxy; do # no fallback to an old image: a stale allowlist or toolchain must not run unattended
  if ! out="$(dk build -q -t "$img:$t" --target "$t" "$ctx" 2>&1)"; then
    printf '%s\n' "$out" | tail -n 20 >&2
    echo "image $img:$t did not build" >&2
    exit 1
  fi
done

[ -z "$(git -C "$repo" status --porcelain)" ] || echo "WARN main has uncommitted or untracked changes: the sandbox gets committed main only" >&2
busy
git -C "$repo" bundle create - main | dk run --rm -i --network none "${hard[@]}" -v "$vol:/work" "$img:agent" sandbox-entry sync

busy # last check; the traps come after it, so a refusal here removes nothing of the other run
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
cleanup # leftovers of a killed earlier run; nothing runs under this name (checked just above)
dk network create --internal "$net" >/dev/null
dk create --name "$proxy" --network "$net" --network-alias proxy "${hard[@]}" "$img:proxy" >/dev/null
dk network connect bridge "$proxy" # the proxy's way out; the agent has none
dk start "$proxy" >/dev/null
ready=0
for _ in {1..40}; do
  if dk exec "$proxy" bash -c ': </dev/tcp/127.0.0.1/3128' 2>/dev/null; then ready=1; break; fi
  sleep 0.5
done
[ "$ready" = 1 ] || { dk logs "$proxy" >&2 || true; echo "proxy did not start" >&2; exit 1; }

px=http://proxy:3128
args=(--rm --init --name "$agent" --network "$net" "${hard[@]}" -v "$vol:/work" -e HOME=/work/home
  -e "HTTP_PROXY=$px" -e "HTTPS_PROXY=$px" -e "http_proxy=$px" -e "https_proxy=$px"
  -e "NO_PROXY=localhost,127.0.0.1" -e "no_proxy=localhost,127.0.0.1")
[ -z "${SANDBOX_MEMORY:-}" ] || args+=(--memory "$SANDBOX_MEMORY")
[ -z "${SANDBOX_CPUS:-}" ] || args+=(--cpus "$SANDBOX_CPUS")
gname="$(git -C "$repo" config user.name || true)" gmail="$(git -C "$repo" config user.email || true)"
for w in AUTHOR COMMITTER; do
  [ -z "$gname" ] || args+=(-e "GIT_${w}_NAME=$gname")
  [ -z "$gmail" ] || args+=(-e "GIT_${w}_EMAIL=$gmail")
done
case "$mode" in
  run) [ -z "${SANDBOX_TIMEOUT:-}" ] || args+=(-e "SANDBOX_TIMEOUT=$SANDBOX_TIMEOUT")
       for v in CLAUDE_CODE_OAUTH_TOKEN ANTHROPIC_API_KEY; do [ -z "${!v:-}" ] || args+=(-e "$v"); done # by name, never the value
       cmd=(run "$prompt") ;;
  check) cmd=(check) ;;
  shell) args+=(-i); { [ -t 0 ] && [ -t 1 ]; } && args+=(-t); cmd=(shell) ;;
esac
# In the background + wait: a signal runs the trap at once (cleanup kills the container) instead of after the run ends.
set +e
dk run "${args[@]}" "$img:agent" sandbox-entry "${cmd[@]}" <&0 &
wait $!
rc=$?
set -e

denied="$(dk exec "$proxy" cat /var/log/squid/access.log 2>/dev/null | awk '$1 ~ /DENIED/ {print $3}' | tr -d '\r' |
  sed -E 's#^[a-z]+://##; s#/.*$##; s#:[0-9]+$##' | sort -u || true)"
if [ -n "$denied" ]; then
  echo "the proxy denied (add to tools/sandbox/allowed-domains.txt only if the run needs it):"
  awk '{print "  " $0}' <<<"$denied"
fi
echo "bring the result back: bash tools/sandbox/fetch.sh --name $name"
exit "$rc"
