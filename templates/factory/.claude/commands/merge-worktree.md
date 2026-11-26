---
description: Squash-merge a worktree branch into main and correctly remove the worktree
---

Merge worktree branch `$ARGUMENTS` (default: the branch of the worktree at `.claude/worktrees/<name>` matching this session, if arg omitted) into `main` with a squash commit, then remove the worktree and branch cleanly. Local repo only -- do not push unless explicitly asked, and only if a remote exists. Invoking this command is the user's approval to commit/merge this branch (AGENTS.md otherwise forbids unapproved commits). Prefer `tools/merge-worktree.sh <worktree-path> <msgfile>` (validated squash + gate + cleanup); the manual steps below are the fallback.

## Steps

1. **Locate the worktree.** `git worktree list` -- find the entry for the target branch and note its path (e.g. `.claude/worktrees/<name>`).

2. **Commit any pending work in the worktree first.** `git -C <worktree-path> status --short`. If there are staged/unstaged changes, commit them there before merging -- a squash merge only picks up committed history.

3. **Gate.** In the worktree run the project gate (`tools/verify.sh`, plus `tools/merge-gate.sh` if present); never merge red. `tools/merge-worktree.sh` runs `tools/merge-gate.sh` itself when it exists and refuses on red or when the gate rewrites files. Then `git -C <worktree-path> merge main` if the branch is behind main.

4. **Check main for uncommitted local changes** that might collide with files the worktree branch touches (`git status --short` at repo root, then `git diff <touched-file>` for overlaps against `git diff main <branch> --stat`). Untracked user work (e.g. `GOAL.md`/roadmap files) must be preserved untouched. If main has uncommitted changes:
   - If it looks like real work, stop and ask the user before proceeding.
   - If it looks like tool-generated churn (formatter/cache noise), `git stash push -u -m "pre-merge: <reason>"`, proceed, then `git stash pop` after the merge and check it applied cleanly. Never stash untracked user files with `-u`; use a path-limited stash or ask.

5. **Squash-merge into main.** From the repo root (main worktree), NOT from inside the worktree being removed:

   ```bash
   git merge --squash <branch>
   git commit -m "<summary of the squashed changes>"
   ```

   `--squash` stages the changes without creating a merge commit, so you must run `git commit` yourself. Write a real summary of what the branch did (`<ID>: <outcome>`), no AI mention or trailers.

6. **Remove the worktree -- run this from the main repo root, never from inside the worktree itself.** If the operating session's shell is pinned inside the worktree being deleted (background jobs on Windows commonly are), the delete will fail with "Device or resource busy" / "Permission denied". Fixes:
   - First try: `git worktree unlock <path>` (ignore the error if it wasn't locked) then `git worktree remove <path>`.
   - If that fails with a permission/busy error but a follow-up `git worktree list` shows the entry is gone anyway, run `git worktree prune`, then try deleting the leftover directory directly (`rm -rf <path>`).
   - If directory deletion ALSO fails with "busy", the current session's cwd is the blocker. Do not loop retrying. Deregister the worktree from git and tell the user the leftover empty folder will clear when the session/job exits, or to remove it manually (`rmdir /s /q <path>` on Windows) from outside this session.

7. **Delete the branch.** Only after the squash commit exists on main: `git branch -D <branch>` (`-D`, since git does not see a squash-merged branch as merged).

8. **Verify.** `git worktree list` (target entry gone), `git branch -a` (target branch gone), `git log --oneline -3` on main (squash commit present), `git status --short` (clean, aside from expected untracked files).

9. **Report** the resulting main commit hash, whether the worktree directory itself was fully removed or is pending session-exit cleanup, and whether anything was pushed (only if a remote existed and the user asked).
