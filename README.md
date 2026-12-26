# agents-local-set-up

A test-first "dark factory" for AI-written features, plus the local tooling it runs on.

**For:** developers who run coding agents on real repos and want test-first, independently reviewed agent output instead of plausible-looking diffs.

**What I built:** a multi-agent pipeline (Claude Code subagents) that turns a backlog task into a reviewed, merge-ready branch; the guardrails around it (deterministic tool-call guard, secret scanner, permission deny rules); the evals and metrics that drive every change; and a local LLM stack for an 8 GB GPU.
**What it shows:** agent orchestration and model tiering, test-first quality gates, measuring before optimizing (tokens, cache, review cycles), and an honest comparison of hosted and local models.
**Proven on:** 3 private projects (Rust + Godot game, Rust/libSQL server + Flutter app, Godot C# game + .NET server), 290+ reviewed tasks run through the pipeline (133 of them with full review-cycle history, the basis of the numbers below).

## Results

From real runs ([docs/results.md](docs/results.md)):

- 133 tasks with full review history: 1.21 review cycles per slice, **85 % of slices approved on the first review**, 133 / 133 finally approved.
- 4-10 M tokens per task, almost all cache reads (dev stage 96-98 % cache hit); 47-78 k output tokens per task.
- RTK command-output filtering: **25.8 % fewer tokens** over 23.4 k agent commands.
- Local Qwen3.6-35B-A3B on an RTX 4060: ~1050 tok/s prefill, 12-24 tok/s generation; good enough for single-file fixes, not yet for the unattended pipeline (eval: self-approved an ineffective fix).

## The problem

AI coding agents write plausible code fast, but left alone they work on the wrong branch, write tests after the code (or tests that pass either way), approve their own work and lose the thread in long sessions. This repo is an autonomous, test-first pipeline that takes a task from a backlog through specification, implementation, hardening and an independent review inside one git worktree, with deterministic hooks and scripts doing everything that does not need judgment. It stops at a merge-ready branch; a person does the merge. It runs on Claude Code, with optional exports for OpenCode and Codex and a local-model setup for an 8 GB GPU.

## Pipeline

```mermaid
flowchart LR
    B[(Backlog task)] --> O
    O["orchestrator<br/>Sonnet · low<br/>one worktree"] --> I["intake<br/>Sonnet · medium<br/>(Opus for high priority)<br/>spec + behaviours + slices"]
    I --> D["dev<br/>Sonnet · medium<br/>(high for large)<br/>failing test → code → green"]
    D --> Q["qa<br/>Sonnet · medium<br/>limit / misuse / failure, mutation"]
    Q --> R["review<br/>Sonnet · medium<br/>(Opus for large)<br/>fresh context, read-only"]
    R -- "changes-requested<br/>[style] → dev at low effort<br/>[logic] → dev → qa<br/>max 3 cycles" --> D
    R -- "approved: next slice" --> D
    R -- "approved: last slice<br/>one full gate" --> M{{"merge-ready branch"}}
    M --> H["person: /merge-worktree<br/>(or backlog-runner → local main, never push)"]
```

![One Backlog task through intake, dev and review to a merge-ready branch: stub and tests, red, code, green, approved](docs/factory-demo.gif)

Real run on a throwaway repo, recorded by [`factory-eval/eval.sh --record`](factory-eval/README.md): dev writes a stub and the tests, `FAIL test`, then the code, then green; review approves on cycle 1. About 1.5 min and $0.47 (API-equivalent); idle time compressed.

Every tool call passes a PreToolUse guard (block) and a PostToolUse formatter and guard (warn). Trivial changes skip the pipeline. Full reference: [docs/dark-factory.md](docs/dark-factory.md); reasoning behind the choices and what failed along the way: [docs/decisions.md](docs/decisions.md).

## Main parts

| Part | Path | What it does |
|---|---|---|
| Factory template | [`templates/factory/`](templates/factory/) | Stage agents, skills, hooks, verify runner skeleton, Backlog.md board, merge scripts, metrics; stack parts are `<SLOT:...>` placeholders |
| Guard hook | [`claude/guard/`](claude/guard/), [`claude/hooks/guard.sh`](claude/hooks/guard.sh) | Deterministic tool-call classifier with a Llama Guard-style taxonomy (G1-G9): destructive commands, push to main, secret exposure, exfiltration, protected-path writes, prompt injection in tool output, writes by read-only stages |
| Local LLM serving | [`llama/`](llama/) | llama.cpp on loopback + Headroom (token auth, prompt compression, priority queue) for local and LAN clients |
| Benchmark | [`opencode/bench/`](opencode/bench/) | Speed (prefill/gen tok/s) and task pass-rate A/B for local models |
| Container launcher | [`templates/factory/tools/sandbox/`](templates/factory/tools/sandbox/README.md) | Optional: runs `backlog-runner` unattended in a Docker container with an allowlist proxy; a person fetches the result. Tested by [`factory-eval/sandbox-eval.sh`](factory-eval/README.md#sandbox-eval) |
| Codex / OpenCode exporters | [`templates/factory/tools/export-codex.py`](templates/factory/tools/export-codex.py), [`export-opencode.py`](templates/factory/tools/export-opencode.py) | Generate other-harness agents from `.claude/`, with overlays and `--check` for staleness |
| Secret scanner | [`tools/scan_secrets.py`](tools/scan_secrets.py) | Stdlib pre-commit scanner for keys, tokens, emails, home paths and personal literals; usable as a hook from any repo |
| Metrics | [`templates/factory/tools/factory-metrics.py`](templates/factory/tools/factory-metrics.py) | Per-stage turns, context, cache hit, time; review cycles and first-pass approval |
| Factory eval | [`factory-eval/`](factory-eval/README.md) | Every template change runs 3 fixed tasks (feature, bug fix, two-slice feature) end to end in Docker; 11 pass/fail checks (worktree, test-first, approved review, green verify, slicing, qa when required, ...) + cost/time/token measures vs a committed per-task baseline. A separate [reviewer eval](factory-eval/README.md#reviewer-eval) plants defects to measure what `review` misses |
| Toolkit | [`toolkit/`](toolkit/README.md) | Skills and agents for work outside the factory, installed as the `toolkit` Claude Code plugin or copied one by one into GitHub Copilot |

## Quickstart

Pick an entry point: the full [factory](templates/factory/README.md), the [guard only](claude/README.md#guard-user-scope), a [local LLM](llama/README.md) server, or [configs only](claude/README.md) (also [`codex/`](codex/), [`opencode/`](opencode/README.md)).

Toolkit skills only, inside a Claude Code session: `/plugin marketplace add <owner>/agents-local-set-up`, then in a project that needs it `claude plugin install toolkit@agents-local-set-up --scope local`. Local clone and Copilot: [toolkit/README.md](toolkit/README.md).

Factory, in an existing git repo (Git Bash):

1. Copy `templates/factory/` into the repo, and `claude/guard/` + `claude/security/` into its `tools/`. Without a guard (there or at [user scope](claude/README.md#guard-user-scope)) the factory hook blocks every tool call.
2. Fill the slots: `grep -rn "<SLOT:" .claude tools .speckit`.
3. Check that `bash tools/verify.sh` exits 0.
4. Run `claude "Use the orchestrator agent to run <TASK-ID>"`.

Details and the optional OpenCode/Codex exports: [templates/factory/README.md](templates/factory/README.md#instantiate).

Requirements: Windows 11 (Bash via Git for Windows; most parts also run on Linux/macOS), [Claude Code](https://code.claude.com/docs) ≥ 2.1.354 (from there `sonnet` / `opus` mean the 5.6 models; Opus 5.6 needs [30-day data retention](https://code.claude.com/docs/en/zero-data-retention#model-availability-under-zdr)), Python ≥ 3.11 with [uv](https://docs.astral.sh/uv/), [Backlog.md](https://github.com/MrLesk/Backlog.md). Optional: Docker (also for the [eval](factory-eval/README.md) and the unattended [container launcher](templates/factory/tools/sandbox/README.md)), [RTK](https://github.com/rtk-ai/rtk), OpenCode 1.x, Codex CLI; for local models an NVIDIA GPU with 8 GB VRAM (tested on RTX 4060) + 32 GB RAM, llama.cpp CUDA build, Headroom 0.41 ([llama/README.md](llama/README.md)).

Repo checks: `uv sync && uv run pre-commit run --all-files` (lint, format, secret scan, link check) and `uv run python -m unittest discover -s tests` (template invariants, guard, scanner, exporters, metrics).

### Use parts standalone

- Guard: copy [`claude/guard/`](claude/guard/) to `~/.claude/guard/` and [`claude/hooks/guard.sh`](claude/hooks/guard.sh) to `~/.claude/hooks/`, then add the `PreToolUse` / `PostToolUse` entries for `guard.sh pre|post` from [`claude/settings.json`](claude/settings.json) to your own settings (described in [claude/README.md](claude/README.md#guard-user-scope)).
- Secret scanner: copy [`claude/security/`](claude/security/) (`scan_secrets.py`, `secret-rules.json`) to `~/.claude/security/`, or wire [`tools/scan_secrets.py`](tools/scan_secrets.py) as a pre-commit hook in any repo (see this repo's `.pre-commit-config.yaml`).

## Safety

- Review every config and hook before copying it; they are written for one developer's machine. Copy from a commit you have read, not from a moving branch.
- Treat agent files in any cloned repo as code, this one included: read `CLAUDE.md`, `AGENTS.md`, `.claude/` (hooks above all), `.mcp.json` and `.vscode/tasks.json` before you trust the folder. Malicious repos [use exactly these files](https://www.bitdefender.com/en-us/blog/labs/how-ai-agents-become-new-targets-in-github-malware-campaign) to run code and steal credentials.
- Try the factory on a throwaway repo first; agents run unattended ([`claude/settings.json`](claude/settings.json) sets `defaultMode: auto`) and make commits in a worktree.
- The guard is regex-based defense in depth against agent mistakes, not a sandbox; the boundaries are permission deny rules, the auto-mode classifier and OS sandboxes.
- Copying the user-scope `settings.json` replaces your own; merge the keys you want instead.
- Local model servers on the LAN: trusted private network only, TLS otherwise; see [llama/LAN.md](llama/LAN.md).

## Efficiency setup

The personal configuration behind the results above, measured rather than assumed. Host: Windows 11, RTX 4060 (8 GB VRAM), 32 GB RAM.

| Lever | Where | Measured effect |
|---|---|---|
| RTK command-output filter on every agent's shell calls | [`claude/hooks/rtk-wrap.py`](claude/hooks/rtk-wrap.py), [`opencode/plugins/rtk.ts`](opencode/plugins/rtk.ts) | 25.8 % fewer tokens over 23.4 k commands (`rtk gain`) |
| 1 h prompt-cache TTL on every stage agent, short preloaded skills | [`templates/factory/.claude/agents/`](templates/factory/.claude/agents/) | 83-98 % cache hit per stage ([results](docs/results.md#per-stage)) |
| Short-reply output style + context-hygiene rules (grep then ranged reads, logs to file) | [`claude/CLAUDE.md`](claude/CLAUDE.md), [`claude/output-styles/`](claude/output-styles/) | qa / review runs: 2-4 k output tokens each |
| Model tier and effort per stage, low effort for style-only fixes | [docs/decisions.md](docs/decisions.md#2-model-tier-per-stage) | dev = 66-82 % of pipeline tokens, so cheap tiers elsewhere; Opus only for high-priority intake and large reviews |
| Status line with context %, cache hit and cost | [`claude/statusline.py`](claude/statusline.py) | Cold cache and context bloat visible per turn |
| llama.cpp MoE auto-fit instead of whole-layer offload | [`llama/README.md`](llama/README.md) | 1051 vs 102 tok/s prefill on the same model |
| Headroom prompt compression in front of the local model | [`llama/`](llama/) | Fewer prefill tokens; generation halves from 8 k to 24 k context, so prompt size is the bottleneck |
| VS Code profile for review only, 12 audited extensions | [`vscode/`](vscode/README.md) | 831 ms warm startup vs 819 ms with built-ins only ([method](vscode/PERFORMANCE.md)) |
| Git / `gh` aliases | [`git/`](git/README.md) | One-command commit, push, PR |

| Tool | Role | Model |
|---|---|---|
| Claude Code | Primary agent | Anthropic hosted (Sonnet default, Opus for high-priority intake and large reviews) |
| OpenCode | Open-source agent, local/offline | Qwen3.6-35B-A3B on llama.cpp via Headroom |
| Codex CLI | Supporting agent | profiles in [`codex/`](codex/) |
| llama.cpp / Ollama | Local model server / fallback runtime | Qwen3.6-35B-A3B / Qwen3-Coder 30B |

Copied configs under `claude/`, `codex/`, `opencode/`, `ollama/` mirror the live files (restore paths in each folder's README); `llama/` host scripts are maintained here. The knowledge-vault section in `claude/CLAUDE.md` is optional and reads `$VAULT_DIR`. No secrets: env vars that hold them are named only, and the [secret scanner](tools/scan_secrets.py) blocks keys, tokens, emails, home paths and personal literals (gitignored `.secret-denylist`; repo-only literals in `.public-denylist`) on every commit.

## Layout

| Path | What |
|---|---|
| [`AGENTS.md`](AGENTS.md), [`CLAUDE.md`](CLAUDE.md) | One instruction file for every agent tool, and how each tool loads it |
| [`docs/`](docs/) | [Reference architecture](docs/dark-factory.md), [decisions](docs/decisions.md), [results](docs/results.md) |
| [`templates/factory/`](templates/factory/) | Factory starter |
| [`claude/`](claude/), [`codex/`](codex/), [`opencode/`](opencode/), [`ollama/`](ollama/), [`vscode/`](vscode/), [`git/`](git/) | Tool configs (see Efficiency setup) |
| [`llama/`](llama/) | llama.cpp + Headroom host scripts, [LAN setup](llama/LAN.md), host tests |
| [`.claude/agents/`](.claude/agents/) | Repo agents: `setup-reviewer` (periodic best-practice review; or give it a repo or page link and it reports what is worth having here), `template-sync` (port generic changes from a working factory into the template) |
| [`tools/`](tools/), [`tests/`](tests/) | Secret scanner, Markdown link check, tests; [`setup_review_batch.py`](tools/setup_review_batch.py) runs the web part of `setup-reviewer` on the Claude Message Batches API (your own account, costs money) |
| [`tools/docs_check_batch.py`](tools/docs_check_batch.py) | Fact-checks Markdown docs against live web sources on the Claude Message Batches API: one request per file, verdicts ok / wrong / outdated / unclear, rows re-checked in code (your own account, costs money) |
| [`factory-eval/`](factory-eval/README.md) | End-to-end eval of the factory template: fixed tasks through the real pipeline in Docker, graded against a committed per-task baseline; also records the demo GIF |

`logs/` is gitignored and holds local reviews, audits and TODOs.

## Credits

- [GitHub Spec Kit](https://github.com/github/spec-kit): the spec → plan → tasks artifact set and the `.speckit/` folder name.
- [Backlog.md](https://github.com/MrLesk/Backlog.md): task board and CLI.
- [Llama Guard](https://arxiv.org/abs/2312.06674): the input/output classification design and category taxonomy the guard hook mimics with regexes.
- [AGENTS.md](https://agents.md/) and [Agent Skills](https://agentskills.io): instruction file and skill conventions.
- [llama.cpp](https://github.com/ggml-org/llama.cpp), [Headroom](https://pypi.org/project/headroom-ai/), [RTK](https://github.com/rtk-ai/rtk), [OpenCode](https://opencode.ai/): runtime pieces.
- Engineering practice: CRAP metric (Savoia and Evans), Shostack's four-question threat modeling, STRIDE, OWASP Top 10.

## License

[MIT](LICENSE)
