# Claude Code (user scope)

Source: `~/.claude/` (`C:\Users\<user>\.claude\` on Windows). Copy back to restore.

| File | Target | Purpose |
|---|---|---|
| `settings.json` | `~/.claude/settings.json` | Permissions, model, hooks, plugins, output style |
| `CLAUDE.md` | `~/.claude/CLAUDE.md` | Global instructions: short, readable replies; imports `RTK.md` |
| `RTK.md` | `~/.claude/RTK.md` | Tells the model command output is pre-filtered by RTK |
| -- (not in repo) | `~/.claude/VAULT.md` | Optional, machine-local: vault path + rules, imported by `CLAUDE.md` (`@VAULT.md`). Missing file → no vault. Keeps local paths out of the copied `CLAUDE.md` |
| `output-styles/conversation-terse.md` | `~/.claude/output-styles/` | Output style selected in `settings.json` |
| `guard/` (`guard.py`, `taxonomy.json`), `security/` (`scan_secrets.py`, `secret-rules.json`), `hooks/guard.sh` | `~/.claude/guard/`, `~/.claude/security/`, `~/.claude/hooks/` | User-scope tool-call guard (below) |
| `hooks/rtk-wrap.py` | `~/.claude/hooks/` | PreToolUse wrapper around `rtk hook claude`: skips rewrite for git in subagents; marks RTK rewrites of plain read-only commands (incl. pipes into filters) `permissionDecision: allow` so auto mode does not deny them as "hook changed input after review". Commands that name a credential path are left to the classifier |
| `statusline.py` | `~/.claude/statusline.py` | Status line: model, context %, cache hit % + warm/cold, cost, 5h limit % |

`CLAUDE.md` holds the generic Context hygiene rules (read/grep/log handling) that
project skills reference instead of repeating them.

Never copy: `.credentials.json`, `history.jsonl`, `projects/`, `sessions/`, caches.

## Settings summary

- **Model:** `sonnet`; effort `medium` for Sonnet 5.6 and Opus 5.6 via `modelSettings` (one entry per model ID; 5.5 and newer ignore a top-level `effortLevel`). The aliases mean 5.6 from Claude Code v2.1.354.
- **Data retention:** Opus 5.6 needs 30-day data retention. An organization with [zero data retention](https://code.claude.com/docs/en/zero-data-retention#model-availability-under-zdr) that is not cleared for it sets `ANTHROPIC_DEFAULT_OPUS_MODEL=claude-opus-5-5`.
- **Permissions:** `defaultMode: auto` (classifier decides Bash/Edit/Write);
  allow only Read/Glob/Grep/WebFetch; `deny` force-push / push to main (also
  `rtk`-prefixed), `rm -rf /` and `~`, reads of `.env*`, `*.pem`, `*.key`,
  `~/.ssh`, `.credentials.json` and common credential stores (`~/.aws`, `~/.azure`, gcloud, `gh` hosts,
  `.git-credentials`, `.netrc`, `.npmrc`, `.pypirc`, Docker, kube, Codex `auth.json`, `.pgpass`, `.gnupg`);
  `disableBypassPermissionsMode: disable`.
- **WebFetch is allowed globally** (no prompt). With prompt injection in fetched or read content it is an exfiltration channel (data in the URL); remove `WebFetch` from `allow` if you prefer a prompt per fetch.
- **Tokens:** `bashOutputMaxChars 15000`, `promptSuggestionEnabled false`,
  env `CLAUDE_CODE_DISABLE_TERMINAL_TITLE=1`, env `CLAUDE_CODE_SUBAGENT_EFFORT=medium` (subagents without their own
  `effort` do not inherit a higher session level), `disableClaudeAiConnectors`
  (claude.ai Gmail/Drive/Calendar/Docs not loaded in Claude Code),
  `syncClaudeAiSkills` / `syncClaudeAiPlugins` `false` (claude.ai-synced skills and
  plugins add ~9 KB of descriptions to every session and subagent).
- **Usage limit:** `autoContinueAtUsageLimit` (user scope only) resumes after reset. Unattended sessions keep spending after each reset, which can cause unexpected usage or extra cost; set it to `false` if you want to decide.
- **Privacy:** `cleanupPeriodDays 14`.
- **Status line:** `python ~/.claude/statusline.py` (needs Python on `PATH`).
- **Attribution:** empty commit/PR trailers.
- **Hooks** (user scope states `disableAllHooks: false`: since v2.1.353 the user value beats a project's `.claude/settings.json`, so a cloned repo should not be able to switch the guard off; not tested here):
  - `PreToolUse` Bash → `rtk hook claude` (rewrites commands to filtered `rtk <cmd>`).
  - `Notification` → three system beeps (PowerShell, Windows-only). On macOS/Linux delete the `Notification` block or replace the command (e.g. `osascript -e beep` on macOS, `printf ''` or `paplay` on Linux).
  - `PreToolUse` / `PostToolUse` → `guard.sh pre|post` (post also scans Read, Grep, WebFetch, WebSearch and `mcp__*` output);
    the pre hook has `onFailure: block` (v2.1.295+): guard can't start / times out → call blocked.
- **Plugins:** marketplace `dart-flutter` (no tag for its Claude plugin, so not pinnable). Installed at project scope: `csharp-lsp`,
  `dart-flutter`, `rust-analyzer-lsp`.
- **Worktree:** `bgIsolation: none` (background jobs edit in place).
- **UI:** fullscreen TUI, terminal-bell notifications.

## Guard (user scope)

Deterministic, Llama Guard-style regex classifier of tool calls, from the dark
factory (`docs/dark-factory.md` section 6) with a generic taxonomy: G1 destructive
commands and skipped git hooks, G2 push to main (also a bare `git push`, `HEAD`, `--all`, `--mirror` or `git -C`/`-c` form that reaches it), G3 secret reads (any listed reader on a credential path) and writes, G4 pipe-to-shell / upload, G5
destructive DB statements, G6 writes into `.git/` (no workspace-root limit), G7
secrets in output (warn), G8 prompt injection in output (warn), G9 writes by the
read-only pipeline stages `review` / `intake` (hook `agent_type`) outside `.speckit/`.
Pre blocks (exit 2), post warns. Internal errors: pre fails closed (blocks the call), post fails open. It is a
tripwire against agent mistakes, not a security boundary (regexes are easy to evade); the boundaries are the
permission deny rules, the auto-mode classifier and OS sandboxes. Audit (categories only):
`~/.claude/guard/audit.jsonl`. The user-scope guard always runs, in every project; a project that wires its own `tools/guard/guard.py` gets both checks (a cloned repo cannot switch the user guard off by shipping a no-op guard).
G1 hook bypass: `--no-verify` (and `--no-veri`, `--no-verif`) on commit, merge, pull, rebase, am and push; `commit -n` / `am -n`, also combined (`-anm`); `core.hooksPath` set by `-c`, `--config-env`, `git config` or `GIT_CONFIG_*`; `PRE_COMMIT_ALLOW_NO_CONFIG`; and `SKIP=` only when it names a secret scanner (`hook_bypass.skip_hooks` in `taxonomy.json`), because skipping another hook is a normal pre-commit feature. To bypass on purpose, run the command yourself with the `!` prefix. Scripts that use `--no-verify` internally (`merge-worktree.sh`, `runner_merge.sh`) keep working: the guard sees only the outer command. Not seen: git aliases, `eval`, `cmd /c`, `pwsh -c`, wrappers such as `timeout` or `uv run`, `rebase -x` bodies, variables that expand to a flag, and edits to `.git/config` or the hook files by other tools.
Re-copy `guard.py` / `scan_secrets.py` / `secret-rules.json` from the factory
when they change; `taxonomy.json` here is the generic variant. Test:
`tests/test_guard_global.py`, `tests/test_guard_commands.py`.

## Dependencies

- RTK on `PATH` (tested 1.0.1, `rtk-oss` Apache-2.0 build; `rtk proxy` is now `rtk bypass`). Hook is
  `hooks/rtk-wrap.py` (marker `# rtk hook claude`). `rtk` prints `[rtk] /!\ No hook installed` on every call; no
  quiet option exists (`rtk config` only has recall/skip-env). Expected: never run `rtk init -g`, it replaces
  the wrapper. Without RTK, remove the hook and the `@RTK.md` line.
