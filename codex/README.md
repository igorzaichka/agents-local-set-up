# Codex (user scope)

General user setup for Codex as a supporting coding client. Validated against CLI 0.166.0. Source/restore: `~/.codex/`. Install only the managed files below; never copy auth, caches, databases or sessions.

```powershell
python -m pip install -r codex/requirements.txt
python codex/install.py
codex features list
codex -p cheap
codex -p dev
codex -p design
codex -p review
```

Installer merges defaults, preserves existing approval/sandbox choices, project
trust, providers and unrelated settings. It backs up replaced files under
`~/.codex/setup-backups/<timestamp>/`; restore those files to roll back. It also
repairs approval keys accidentally placed under `[windows]`. Comments in existing
TOML are lost; values are preserved except managed defaults. Restart Codex to load.
`--target <directory>` supports an isolated installation for validation.

| File | Global target / purpose |
|---|---|
| config.toml | Base config; installer expands notification path |
| AGENTS.md | Terse replies, engineering and context hygiene |
| *.config.toml | Native CLI named model profiles |
| rules/default.rules | Approval for direct push/hard-reset/clean commands |
| notify.ps1 | Two Windows sounds after turn completion |
| metrics.py | Local JSONL token/cache/turn/runtime summary |
| hooks/ | General guard, RTK adapter, and terse prompt reminder |

Model equivalents are task roles, not quality guarantees: Haiku -> Luna/low
(cheap); Sonnet -> Sol/medium, Sol/high for implementation; Opus -> Astra/medium
(design/large review). Sol/medium is the normal quality/token balance. Availability
was checked in the local account catalog; no automatic upgrades. Measure actual
task pass rates before raising reasoning or adding agents. No fast/priority tier
or maximum reasoning default. Terse instructions reduce output; reasoning summaries
set to none hide summaries but do not eliminate internal reasoning tokens.

Notifications: external script handles completion, TUI BEL handles completion and
approval requests (always, including focused terminal). Sound requires an audible
Windows session; terminals decide how BEL is rendered. Native footer shows model,
remaining context and usage limits; no invented API dollar-cost estimate.

Telemetry: local transcript persistence retained, input history capped at 10 MiB
(not a session retention policy). `python codex/metrics.py --help` lists usage;
SQLite-only history needs JSONL export. Vendor analytics and OTel exporters are
disabled; no collector exists in the Claude setup. To export OTel, configure your
real collector using official guidance; never commit credentials or raw prompts.
No claim of Claude's 14-day session cleanup or cache/cost statusline parity.

Workspace sandbox, network disabled for shell, cached web search and automatic
approval review are the baseline. Existing permission choices win on install.
Automatic review can still reject requests. Prefix rules are limited to direct
argv: shell wrappers and file reads require other enforcement. Native hooks adapt the shared Claude guard and RTK rewrite command. Project secrets still need pre-commit scanning and appropriate runtime permissions.

Re-copy managed live files to refresh this snapshot; replace the machine-specific
notification path with `__CODEX_HOME__`, omit project trust/onboarding/personal paths.

Sources: [CLI](https://learn.chatgpt.com/docs/codex/cli),
[config reference](https://learn.chatgpt.com/docs/config-file/config-reference),
[advanced config](https://learn.chatgpt.com/docs/config-file/config-advanced),
[subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents).

## Hooks

Restart Codex, run `/hooks`, review and trust the installed hook definitions. Installing files alone does not activate new or changed non-managed hooks.

RTK rewriting uses installed `rtk rewrite`. Rewrite only when RTK returns an allow-covered command; otherwise the original command retains host approval checks. Explicit `rtk git status` etc. remain available. Hosted web tools bypass local tool hooks; sandbox/native permissions and secret scanning remain necessary.

Project workflows are opt-in. The Claude-first factory template provides an optional [Codex exporter](../templates/factory/tools/codex/README.md); this folder installs no factory agents, skills, formatter, or stage gates. [Native hook behavior and trust](https://learn.chatgpt.com/docs/hooks).
