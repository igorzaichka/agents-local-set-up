# AGENTS.md

One instruction file for every coding agent. Write project rules here once;
each tool is wired to read it (see [Wiring](#wiring-per-tool)). This file is
also the instruction file for this repo.

## How to use it in a project

1. Put `AGENTS.md` at the repo root. Keep it a short index (~40-60 lines):
   build/test commands, conventions, boundaries, pointers to deeper docs.
2. Add `CLAUDE.md` containing only `@AGENTS.md` (Claude Code does not read
   `AGENTS.md` natively; the `@` import pulls it in).
3. Optional: nested `AGENTS.md` in sub-packages. The nearest file to the edited
   path wins; root rules still apply.
4. Never create per-tool copies (`.cursorrules`, `GEMINI.md`,
   `copilot-instructions.md`) with duplicated content. If a tool needs its own
   file, make it a pointer to `AGENTS.md`.
5. Tool-specific settings (permissions, hooks, models) stay in each tool's
   config, not here. `AGENTS.md` holds rules any agent can follow.

## Wiring per tool

| Tool | Project file | Global (user) file | Notes |
|---|---|---|---|
| Claude Code | `CLAUDE.md` → `@AGENTS.md` | `~/.claude/CLAUDE.md` | `@path` imports another file |
| OpenCode | `AGENTS.md` | `~/.config/opencode/AGENTS.md` | Falls back to `CLAUDE.md`; disable with `OPENCODE_DISABLE_CLAUDE_CODE=1` to avoid double-loading |
| OpenAI Codex CLI | `AGENTS.md` | `~/.codex/AGENTS.md` | Concatenates root → cwd |
| Cursor | `AGENTS.md` | User Rules (settings) | `.cursor/rules/` only for path-scoped rules |
| GitHub Copilot | `AGENTS.md` | -- | Also reads `.github/copilot-instructions.md`; don't duplicate |
| Gemini CLI | `AGENTS.md` | `~/.gemini/GEMINI.md` | Set `"context": {"fileName": ["AGENTS.md"]}` in `settings.json` |

Skills: shared skills go in `.agents/skills/<name>/SKILL.md`
([Agent Skills](https://agentskills.io) standard). Claude Code reads
`.claude/skills/`; generate or symlink one from the other rather than
maintaining two copies.

## Template

    # <Project>
    <one line: what it is>

    ## Commands
    - build: `<cmd>`   test: `<cmd>`   lint/format: `<cmd>`
    - single test: `<cmd>`

    ## Conventions
    - <language/style rules not enforced by tooling>

    ## Workflow
    - Write a failing test first, then code. Run the touched suite, then all.
    - Small diffs; edit, don't rewrite. Reuse existing libs before writing new code.
    - Show evidence (command output) before claiming done.

    ## Boundaries
    - Never commit secrets, push to main, or run destructive commands without asking.
    - Do not edit generated files: <paths>.

    ## Docs
    - <path>: <when to read it>

## Rules for this repo

- Reference repo: Markdown and copied config only, no build.
- Quality gates: `uv sync && uv run pre-commit install`; check with `uv run pre-commit run --all-files`; JSON schema checks run on demand with `--hook-stage manual` via `tools/check_schema.py`; keys the upstream schema lags on are `--ignore`d with a reason in the hook config. Tool configs live in `pyproject.toml`, hook wiring in `.pre-commit-config.yaml`.
- Keep docs concise and language-agnostic.
- Write Markdown prose as one source line per paragraph; do not hard-wrap at a fixed column width.
- Never commit secrets (tokens, `.credentials.json`, API keys). Env vars with
  secret values are documented by name only.
- Config under `claude/`, `codex/`, `opencode/`, `ollama/` mirrors live files; re-copy
  from the source path given in each folder's README.
- Toolkit changes (`toolkit/`): generic content, stdlib-only scripts, tests first; a new skill follows the steps in `toolkit/README.md` and keeps `.claude-plugin/marketplace.json` and the README table in step.
- Shared llama.cpp + Headroom host scripts and docs live in `llama/`; OpenCode is a client. Host scripts are maintained here.
- Template changes (`templates/factory/`): unit tests first, then before release `bash factory-eval/eval.sh` (needs Docker + `CLAUDE_CODE_OAUTH_TOKEN`); every check must pass, and a measure regression or a baseline update is called out in the change. After changing `templates/factory/tools/sandbox/`, run `bash factory-eval/sandbox-eval.sh` (needs Docker; no token). See `factory-eval/README.md`.
