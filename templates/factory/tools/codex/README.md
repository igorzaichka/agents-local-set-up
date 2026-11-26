# Optional Codex factory export

Claude's `.claude/agents/`, `.claude/skills/`, and `.claude/commands/` remain the source of truth. After copying the factory template into a project and filling its stack slots, run:

    python tools/export-codex.py --dry-run
    python tools/export-codex.py
    python tools/export-codex.py --check

`--root <project>` selects the source root; `--out <directory>` generates into another directory. The exporter uses the sibling OpenCode exporter's Claude parser and common worktree rewrites; keep both scripts together. No Codex session, model request, or verification command runs during export.

| Output | Source / purpose |
|---|---|
| `.codex/agents/*.toml` | Native project agents converted from Claude agents, including skills to read and workflow budgets |
| `.agents/skills/codex-*/` | Claude skills and their resources, plus slash commands converted to skills; prefixes avoid collisions with the OpenCode export |
| `.agents/skills/codex-dark-factory/SKILL.md` | Explicit factory entry point; delegates to the generated orchestrator |
| `.codex/hooks/factory.py`, `.codex/hooks.json` | Project formatting and dev verification hooks; preserves unrelated hook handlers |
| `.codex/factory.json` | Initial touched-verify argv and optional formatter commands; existing project settings are preserved |
| `.codex/worker.py` | Fresh CLI stage session with a timeout; intake/review use a read-only sandbox and cannot request escalation |
| `AGENTS.md` | Preserves project rules and imports non-stub `CLAUDE.md` instructions inside a managed block; never rewrites `CLAUDE.md` |
| `.codex/factory-export.json` | Owned-file hashes for staleness checks and safe removal of obsolete generated resources |

Customize model/effort defaults or exclude agents with `tools/codex/agents.json`. Other agents map Claude Haiku/Sonnet/Opus to Luna/Sol/Astra; source effort is retained when supplied. The default overlay preserves the existing Codex stage choices. Check model access for your account. Agent filenames replace hyphens with underscores. `opencode-eval` stays Claude-only by default.

Review `.codex/factory.json` before running a workflow. Commands are argv arrays, executed without a shell; `{file}` is substituted in formatter arguments. The initial verify command is `bash tools/verify.sh test-touched`; replace it if your project uses another runner. Formatting is empty until explicitly configured. Command timeouts are bounded to 1–300 seconds. A failed dev stop check requests one corrective continuation; it does not replace final verification evidence.

Start Codex from the project, inspect and trust the project hooks with `/hooks`, then invoke `$codex-dark-factory <task ID or request>`. Factory support is project-scoped; the export does not install anything under the user's Codex home or alter sandbox/approval settings. An existing global factory installation is not automatically removed; review its old agents, skill, backlog profile, worker, and hook registrations separately when migrating.

Include the generated project files in a normal reviewed setup commit before starting a workflow so new git worktrees receive them.

For enforced read-only intake or review, the orchestrator uses `python .codex/worker.py review --worktree <path> --prompt-file <file> --output <path>/.speckit/<slug>/review.md --timeout 900`. Run this from the project root; the worktree must already exist on a non-default branch. The worker uses the generated role's instructions, model, and effort, without requiring global named profiles. Prompt files contain a narrow task capsule (at most 12,000 characters), not a conversation transcript. Returned intake artifacts are saved by the orchestrator. Dev/QA can use native workers or the launcher.

Claude tool allowlists become workflow instructions, not a separate native security boundary. Native agents inherit parent permissions; source `maxTurns` and cache TTL do not become equivalent hard controls. The CLI launcher enforces read-only intake/review and wall timeouts when needed. General guard/RTK hooks come from the optional [user setup](../../../../codex/README.md); project-specific guard taxonomy and verification gates remain the project's responsibility.

Regenerate after changing Claude sources or the Codex overlay. `--check` exits 1 on drift; `--dry-run` lists changes without writing. Handwritten files that collide with generated paths cause an error before writes; obsolete managed files with local edits are retained with an error. Generated content is replaced on re-export, so put durable rules in Claude sources or the overlay.

Native formats and trust behavior: [custom agents](https://learn.chatgpt.com/docs/agent-configuration/subagents), [skills](https://learn.chatgpt.com/docs/build-skills), [hooks](https://learn.chatgpt.com/docs/hooks).
