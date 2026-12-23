# Sandbox: run the backlog-runner in a container

Optional launcher. It runs `claude --agent backlog-runner` unattended in a Docker container instead of with your own user's rights. It is the same template with a different launcher; nothing else in the template depends on it. Not using it: delete this folder.

## When to use

On the host a run acts with your own user's rights: files, credentials, network. The guard, the deny rules and auto mode check single commands; they do not limit what a command can reach once it runs. The guard is regex-based defense in depth, not a sandbox. Running on the host stays the normal way, and it is fine for a run you watch. The container is an option for runs you do not watch: a wrong or injected command reaches only a clone of `main`, a proxy with an allowlist, and the one token you pass in. The launcher passes `bypassPermissions` to Claude Code; inside the container that is the intended setup.

## Quick start

Needs Docker, git, bash (Git Bash on Windows) and `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`) or `ANTHROPIC_API_KEY`. Run from the project root, on `main`, with the work committed: only committed `main` goes in.

1. Fill the toolchain slot in [`Dockerfile`](Dockerfile) (below), commit.
2. `bash tools/sandbox/run.sh --check`: builds the image, clones `main`, runs `tools/verify.sh all` inside. No model call, no token. Green means the toolchain is in the image.
3. `bash tools/sandbox/run.sh`: unattended run (`Run the lowest open milestone`, or pass your own prompt). The terminal shows short progress and the result; the full stream-json log stays in the volume. The exit code is Claude's. At the end it lists the hosts the proxy denied.
4. `bash tools/sandbox/fetch.sh`: shows what the sandbox did. Read it.
5. `bash tools/sandbox/fetch.sh --apply`: fast-forwards `main`.

`--shell` opens bash in the clone (no token; with no TTY it runs the script on stdin). `--name NAME` runs a second sandbox; the default is the repo folder name. A rerun resumes: the volume keeps the clone, worktrees, `.verify-logs/` and `HOME`. If host `main` moved, the sandbox fast-forwards to it; if the sandbox is ahead it keeps its work; if both moved it refuses and says how to fix it. A second run under the same name while one is running is refused.

## Toolchain slot

The agent image has Claude Code and Backlog.md (versions pinned like `factory-eval/Dockerfile` in the repo that holds this template), git, jq, python3, ripgrep and curl. Whatever `tools/verify.sh` and the tests need goes in the `<SLOT:toolchain>` block: `RUN` lines as root (`apt-get`, `npm -g`, `pip --break-system-packages`, a pinned download). The file builds unfilled; `--check` shows what is missing. A failed image build stops the run: there is no fallback to an older image.

Gates that start their own Docker image (such as `tools/quality/`) cannot run inside: there is no Docker socket and there never will be. Install the tools in the Dockerfile instead.

## Allowed domains

The agent sits on an internal Docker network. Its only way out is a squid proxy that allows HTTPS and HTTP to the hosts in [`allowed-domains.txt`](allowed-domains.txt): `api.anthropic.com` and `registry.npmjs.org`, with package registries commented out. Everything else, raw IPs included, is denied and listed at the end of each run. Add a host only if the run needs it, and only after reading the limits below. The file is baked into the proxy image, so rerun after editing.

## Getting work back

`fetch.sh` reads the sandbox's `main` as a git bundle (container without network, volume read-only), checks it with `git fsck`, and stores it as `refs/sandbox/<name>/main`. It prints the commits, the diffstat and the gate files that changed. It does not touch your working tree.

`fetch.sh --apply` fast-forwards `main`. It refuses when the checkout is not on `main` (exit 2), has uncommitted changes to tracked files (3), is not a fast-forward (2), when a fetched file would overwrite an untracked or ignored file of yours such as `.env` (2), or when gate files changed (6). Gate files and the baseline rule are read from your own `tools/merge-worktree.sh` on `main`, never from the fetched side. After reading the diff, `MERGE_ALLOW_GATE_CHANGES=1` overrides exit 6. Fetched code is never run, and nothing is pushed.

`run.sh --remove` deletes the volume. It refuses (exit 2) while the sandbox holds commits, worktrees or branches your `main` lacks; `--force` drops them.

## Limits

- The token and the source are readable inside the container, and the allowed hosts are reachable. A malicious or injected task can send both to an allowed host. Use a trusted backlog.
- It is a container, not a VM: it shares the host kernel. [Docker Sandboxes](https://docs.docker.com/ai/sandboxes/) (`sbx`) isolate harder; this template has not been tested with it.
- No Docker inside (see the toolchain slot). Windows-only builds, GPU work and device or emulator builds do not fit.
- A usage limit ends the run. Rerun to resume.
- Uncommitted work and ignored files (`.env`) are not in the sandbox; `run.sh` warns when `main` is dirty. The user-scope guard is not visible inside, so `tools/guard/guard.py` must be committed on `main`.
- `SANDBOX_TIMEOUT` ends one model run (format as in `timeout`: `90m`, `6h`; default `24h`, `0` = none; exit 124). Rerun to resume. A run whose background agents were cut off exits 1. Claude's stderr is kept as `run-<stamp>.stderr.log` and printed after the run.
- `SANDBOX_MEMORY` and `SANDBOX_CPUS` cap the container if set; the pids limit is fixed.

What it proves: `factory-eval/sandbox-eval.sh` in the repo that holds this template (see its `factory-eval/README.md`) tests the isolation from inside a container (no root, no capabilities, no remote, no `.env`, no Docker socket, no token in the shell, denied hosts denied, direct egress blocked), a simulated merge, fetch and apply, resume and remove. Its `--live` mode, one real unattended task, passed once on a small Python project (Windows 11 host, Docker Desktop). Longer runs, parallel tasks and Linux or macOS hosts have not been tested.

## Files

| File | Role |
|---|---|
| [`run.sh`](run.sh) | Host entry: build, send `main` in as a bundle, start proxy and agent, show progress, list denied hosts |
| [`fetch.sh`](fetch.sh) | Bring the sandbox's `main` back; `--apply` fast-forwards after the gate check |
| [`entry.sh`](entry.sh) | In-container entry (clone sync, run, check, shell, progress); baked into the image so the clone cannot replace it |
| [`Dockerfile`](Dockerfile) | Targets `agent` (Claude Code, Backlog.md, your toolchain) and `proxy` (squid) |
| [`squid.conf`](squid.conf), [`allowed-domains.txt`](allowed-domains.txt) | Proxy rules and the host allowlist |
