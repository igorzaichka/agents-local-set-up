---
description: Squash-merge a worktree branch into main and correctly remove the worktree
---

Merge worktree branch `$ARGUMENTS` (default: the branch of the worktree at `.claude/worktrees/<name>` matching this session, if arg omitted) into `main` with a squash commit, then remove the worktree and branch cleanly. Local repo only -- do not push unless explicitly asked, and only if a remote exists. Invoking this command is the user's approval to commit/merge this branch (AGENTS.md otherwise forbids unapproved commits). Prefer `tools/merge-worktree.sh <worktree-path> <msgfile>` (validated squash + gate + cleanup); the manual steps below are the fallback.

## Steps

1. **Locate the worktree.** `git worktree list` -- find the entry for the target branch and note its path (e.g. `.claude/worktrees/<name>`).

2. **Commit any pending work in the worktree first.** `git -C <worktree-path> status --short`. If there are staged/unstaged changes, commit them there before merging -- a squash merge only picks up committed history.

3. **Gate.** In the worktree run the project gate (`tools/verify.sh all`, `timeout: 600000`; steps already proved on this tree print `(cached)`; plus `tools/merge-gate.sh` if present); never merge red. `tools/merge-worktree.sh` runs `tools/merge-gate.sh` itself when it exists and refuses on red or when the gate rewrites files. Its commit hooks and gate run inside the worktree, so main stays untouched until everything is green. Exit 2 = precondition, bad commit message or nothing to merge. Exit 3 = main is dirty, or an ignored file on main is in the way: show the user the path, never delete it. Exit 4 = a commit hook or the gate is red: fix it in the worktree and rerun. Exit 6 = the branch edits gate files (verify runner, quality config, hooks, agents): show the user that diff and ask; only after a yes rerun with `MERGE_ALLOW_GATE_CHANGES=1`. Then `git -C <worktree-path> merge main` if the branch is behind main.

4. **Check main for uncommitted local changes** that might collide with files the worktree branch touches (`git status --short` at repo root, then `git diff <touched-file>` for overlaps against `git diff main <branch> --stat`). Untracked user work (e.g. `GOAL.md`/roadmap files) must be preserved untouched. If main has uncommitted changes:
   - If it looks like real work, stop and ask the user before proceeding.
   - If it looks like tool-generated churn (formatter/cache noise), `git stash push -m "pre-merge: <branch>" -- <paths>` and proceed. All worktrees share the stash, so after the merge restore by SHA, never by position: find the entry with `git stash list --format='%H %gd %gs'`, `git stash apply <sha>`, check it applied cleanly, look up its current `stash@{n}` again and drop that one. Never stash untracked user files; ask.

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
