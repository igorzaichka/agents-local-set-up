# Git and gh aliases

Short commands for the daily commit, push and pull-request flow. Aliases are stored in the user config, not in this repo; [`install.sh`](install.sh) writes them.

Requires Git and [GitHub CLI](https://cli.github.com) (`gh auth login` done). Tested with Git for Windows and gh 2.89.0.

## Install and restore (Windows)

    bash git/install.sh

Targets: `~/.gitconfig` (`[alias]` and settings below) and `~/.config/gh/config.yml` (`aliases:`). Safe to re-run.

## Git aliases

| Alias | Expands to | Use |
|---|---|---|
| `git cam "msg"` | `add -A` then `commit -m` | Stage and commit all, incl. untracked |
| `git pu` | `push origin HEAD` | Push current branch |
| `git pub` | `push -u origin HEAD` | First push, set upstream |
| `git acp "msg"` | `add -A`, `commit -m` then `push origin HEAD` | Commit and push |
| `git pf` | `push --force-with-lease origin HEAD` | Force-push after `undo`, rebase or amend; refuses if the remote moved |
| `git pr [base]` | `push -u origin HEAD` then `gh pr create --fill [--base <base>]` | Push and open PR; optional base branch, default repo branch otherwise |
| `git pra [base]` | `git pr [base]` plus `gh pr merge --auto --squash --delete-branch` | Push, open PR, auto-squash-merge once checks pass |
| `git undo` | `reset --soft HEAD~1` | Undo last commit, keep changes staged |
| `git ca` | `add -A` then `commit --amend --no-edit` | Stage all, incl. untracked, and fold into last commit; not after pushing a shared branch |
| `git st` / `sw` / `br` / `lg` | short `status`, `switch`, `branch`, graph `log` | Navigation |

`-a` stages tracked files only; `git add` new files first.

## gh aliases

| Alias | Expands to |
|---|---|
| `gh prc` | `pr create --fill` (title and body from commits) |
| `gh prb <base>` | `pr create --fill --base <base>` (PR against a non-default base; arg required) |
| `gh prd` | `pr create --fill --draft` |
| `gh prv` | `pr view --web` |
| `gh prs` | `pr status` |
| `gh prm` | `pr merge --squash --delete-branch` |
| `gh pra` | `pr create --fill`, then `pr merge --auto --squash --delete-branch` (create PR with auto-merge) |
| `gh prma` | `pr merge --auto --squash --delete-branch` (enable auto-merge on an existing PR) |
| `gh ship` | push current branch, then `pr create --fill` (same as `git pr`) |

`gh co` (`pr checkout`) ships with gh.

Auto-merge needs the repo setting "Allow auto-merge" (Settings → General) and a branch protection rule or ruleset with required checks; otherwise `--auto` errors or merges immediately.

## Global settings

Local client behavior only; none of these change the remote repo.

| Setting | Effect |
|---|---|
| `push.autoSetupRemote=true` | First `git push` on a new branch sets upstream |
| `fetch.prune=true` | Drops local refs to branches already deleted on the remote |
| `pull.rebase=true` | `git pull` replays unpushed local commits instead of making a merge commit |
| `rebase.autoStash=true` | Stashes and restores uncommitted changes around a rebase |
| `rerere.enabled=true` | Remembers conflict resolutions |
| `core.longpaths=true` | Lifts the Windows 260-char path limit |
| `merge.conflictStyle=zdiff3` | Conflict markers show the common ancestor |
| `core.excludesFile` | Points to `~/.gitignore_global` (copy of [`gitignore_global`](gitignore_global): `.env`, keys, `settings.local.json`, venvs) |
| `user.email` | GitHub no-reply address built from `gh api user`; also tick "Block command line pushes that expose my email" in GitHub Settings → Emails (web only) |

## Typical flow

    git sw -c feature/x
    git cam "add x"
    git pr          # push + open PR
    gh prm          # merge when approved

## Editor hotkeys

VS Code git keybindings are in [`../vscode/`](../vscode/) (`keybindings.json`, `SHORTCUTS.md`).
