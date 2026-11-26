#!/usr/bin/env bash
# Idempotent: re-running overwrites the aliases below. Run from Git Bash.
# shellcheck disable=SC2016 # single quotes intentional: $1 is expanded later by git/gh, not this shell
set -e

g() { git config --global "alias.$1" "$2"; }

g cam '!f() { git add -A && git commit -m "$1"; }; f'
g pu  'push origin HEAD'
g pub 'push -u origin HEAD'
g pf  'push --force-with-lease origin HEAD'
g acp '!f() { git add -A && git commit -m "$1" && git push origin HEAD; }; f'
g pr  '!f() { git push -u origin HEAD && gh pr create --fill ${1:+--base "$1"}; }; f'
g pra '!f() { git push -u origin HEAD && gh pr create --fill ${1:+--base "$1"} && gh pr merge --auto --squash --delete-branch; }; f'
g st  'status -sb'
g sw  'switch'
g br  'branch'
g lg  'log --oneline --graph --decorate -20'
g ca  '!git add -A && git commit --amend --no-edit'
g undo 'reset --soft HEAD~1'

# Local client behavior only; nothing here changes the remote repo.
git config --global push.autoSetupRemote true
git config --global fetch.prune true
git config --global pull.rebase true
git config --global rebase.autoStash true
git config --global rerere.enabled true

git config --global core.longpaths true
git config --global merge.conflictStyle zdiff3

# Global ignore file.
cp "$(dirname "$0")/gitignore_global" "$HOME/.gitignore_global"
git config --global core.excludesFile "$HOME/.gitignore_global"

# GitHub no-reply email (keeps the real address out of commits). Needs gh auth.
# Also enable "Block command line pushes that expose my email" in GitHub Settings -> Emails.
login=$(gh api user --jq .login) && id=$(gh api user --jq .id) &&
  git config --global user.email "$id+$login@users.noreply.github.com"  # secret-scan: allow - built at runtime, no literal address

# gh aliases live in ~/.config/gh/config.yml; --clobber allows re-run.
gh alias set --clobber prc 'pr create --fill'
gh alias set --clobber prb 'pr create --fill --base $1'
gh alias set --clobber prd 'pr create --fill --draft'
gh alias set --clobber prv 'pr view --web'
gh alias set --clobber prs 'pr status'
gh alias set --clobber prm 'pr merge --squash --delete-branch'
gh alias set --clobber --shell pra 'gh pr create --fill && gh pr merge --auto --squash --delete-branch'
gh alias set --clobber prma 'pr merge --auto --squash --delete-branch'
gh alias set --clobber --shell ship 'git push -u origin HEAD && gh pr create --fill'

git config --global --get-regexp '^(alias|push|fetch|pull|rebase|rerere)\.|^core\.(longpaths|excludesfile)|^merge\.conflictstyle|^user\.email'
gh alias list
