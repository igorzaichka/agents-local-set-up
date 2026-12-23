# Design decisions

Short records of the main choices: what was chosen, the alternative, and why. Details live in [dark-factory.md](dark-factory.md); numbers in [results.md](results.md).

## 1. One worktree per task, a person merges

- **Choice:** the orchestrator creates or verifies exactly one git worktree per task (based on local `main`); every stage joins it. The pipeline stops before merge. A person runs `/merge-worktree`, or opts into `backlog-runner`, which merges green work into local `main` only and never pushes.
- **Alternatives:** one worktree per stage; agents committing to `main`; auto-merge to the remote.
- **Why:** the two most frequent early failures were agents working on `main` and each stage creating its own worktree, which split the work and broke resume. One verified worktree makes every stage's input the previous stage's output. The merge is the one irreversible step, so it stays with a person (or a local-only, verify-gated runner) and the merge script refuses dirty or wrong-base states.

## 2. Model tier per stage

| Stage | Model / effort | Reason |
|---|---|---|
| orchestrator | Sonnet, low | Dispatch and bookkeeping; no code or spec |
| intake | Sonnet, medium; Opus for high-priority non-follow-up tasks | Spec quality sets the ceiling for every later stage |
| dev | Sonnet, medium (high for large tasks, low for `[style]`-only re-cycles) | Most turns and tokens; style fixes must not pay for reimplementation |
| qa | Sonnet, medium | Hardening against a known behaviour matrix |
| review | Sonnet, medium; Opus for large tasks | Fresh context, read-only; cheap per cycle |
| backlog-runner | Sonnet; Opus only for reflection and conflicts | Mechanical merging stays cheap |

- **Alternative:** one strong model for everything.
- **Why:** narrow stages need less reasoning each, and the measured cost is concentrated in dev (see results). Upgrades are explicit rules in the orchestrator, never silent: the same failure twice stops and surfaces instead of escalating the model.
- **5.6 models:** the effort levels were recalibrated and `medium` is the documented starting point, so dev moved from high to medium and only large tasks raise it. That choice follows the vendor guidance; it still has to be confirmed by the eval, with the old template on the same models as the control arm.

## 3. Test-first behaviours, independent grading

- **Choice:** intake writes Given/When/Then behaviours (happy / limit / misuse / failure); dev writes the failing test first; qa hardens; review grades in a fresh context. The fixer never grades itself.
- **Why:** behaviours turn "done" into pass/fail checks an agent cannot argue with. The local-model evals show what happens without the independence: green-first tests and self-approval of an ineffective fix.

## 4. Headroom + llama.cpp instead of LiteLLM

- **Choice:** llama-server on loopback, Headroom in front as the only LAN-facing endpoint (token auth, prompt compression, request queue with priorities).
- **Alternative:** LiteLLM proxy (or Ollama alone).
- **Why:** there is one local model, so a multi-provider router adds config and a hop without a benefit. The bottleneck on an 8 GB card is prompt size: generation speed halves from 8k to 24k context, and every input token costs prefill. Headroom cuts input tokens, which LiteLLM does not do. llama-server already speaks the OpenAI API, and llama.cpp's MoE auto-fit (experts in RAM, attention + KV on GPU) was faster than Ollama's whole-layer offload for 30-35B MoE models.

## 5. Guard in hooks, not prompts

- **Choice:** a deterministic PreToolUse/PostToolUse classifier ([`claude/guard/`](../claude/guard/)) with a Llama Guard-style taxonomy (category ids, safe/unsafe verdict) implemented as regex matchers; native `permissions.deny` rules for the worst cases underneath.
- **Alternatives:** safety rules in agent prompts; an LLM classifier per tool call.
- **Why:** a hook holds for every agent and every model and costs no tokens; a prompt rule is advisory and gets lost in long contexts. An LLM classifier per call is too slow and heavy for a local hook. Pre fails closed (call blocked on internal error), post fails open (warning only). It is a tripwire against agent mistakes, not a security boundary: deny rules, the auto-mode classifier and OS sandboxes are the boundaries. The secret regexes are shared with the pre-commit scanner, so both block the same things.

## 6. Deterministic work in scripts

- **Choice:** verify runner with a PASS cache per git tree hash, tree stamp after a green `all`, ratcheted quality gates (CRAP, duplication, mutation) against committed baselines, append-only review log, merge script.
- **Why:** an LLM is used only for judgment. Scripts make re-checks by later stages free, keep gates strict from day one without blocking on old debt, and give the metrics script a reliable record of review cycles.

## 7. Claude Code as single source, other harnesses generated

- **Choice:** agents, skills and hooks are authored once under `.claude/`; exporters generate OpenCode and Codex variants with a `--check` mode; harness-specific settings live in overlays next to the generator.
- **Why:** hand-maintained copies drift. Overlay rules are where local-model failure modes found by `opencode-eval` get fixed without touching the source agents.

## What failed and what changed

| Failure seen | Evidence | Change |
|---|---|---|
| Agents worked on `main`, or each stage created its own worktree | Early runs; top two historical failures | Orchestrator Step 0 creates or verifies the ONE worktree; stages must join it (path line in every stage prompt); `baseRef: head` + ancestor check |
| Review verdicts overwritten, so a fix cycle erased the history and resume read the wrong state | Projects B and C: `review.md` kept only the last verdict (148 tasks with no cycle history) | Review stage has no Write tool; orchestrator persists each report through append-only [`persist_review.py`](../templates/factory/tools/factory/persist_review.py) with a cycle cap |
| Review loops that never converge | One task in A reached cycle 8 | Hard cap of 3 cycles per slice; going past it needs a written `--override` reason (ceiling 20) |
| Style nits paid for full re-implementation | First version had one re-cycle path for every finding, so formatting fixes re-ran dev → qa → review | Review tags blocking items `[style]` / `[logic]`; style-only cycles go to dev at low effort and skip qa |
| Local models invented features | Qwen3-Coder-30B built an unrelated feature; a dense 27B built the wrong one in 35 min | Overlay rules for local models (read the task first, artifacts only in the feature folder); Claude stays the default |
| Green-first tests and self-approval | Qwen3.6 eval: test passed before the fix, fix dead on the production DB engine, pipeline approved it | OpenCode overlay dev rule: quote the red failure before writing code; a green-first test must be rewritten or the task stops. `opencode-eval` grades every local run independently |
| Test-first was a prompt rule only; Claude dev skipped the red step too | Demo recording: dev wrote tests + code in one command, tests never ran red; the run was still approved | Deterministic gate: the dev Stop hook reads that run's transcript and blocks once unless a test step went red (or `Red: n/a -- <reason>`); review blocks a missing `Red:` line |
| A stop gate that never fired on Windows | Hook parsed its payload with Windows Python (CRLF output); the trailing `
` broke `cd`, the hook exited 1, which the harness treats as non-blocking | Strip `
`; hook tests run under Git Bash and assert exit 2 |
| The full suites ran several times per task, in dev, qa, review and at merge | Long nightly runs in a private project | One full gate per task, run by the orchestrator after its last edit; the merge reuses its tree stamp |
| Review saw an empty diff | `git diff main...HEAD` shows commits only, and stages never commit | Review diffs the working tree against the merge base and reads untracked files |
| Gates too strict to adopt on existing code | Strict thresholds (CRAP 10, similarity 0.8) fail on existing code | Ratchet against committed baselines: only new or worse debt fails |
| Forced full GPU offload on an 8 GB card | 102 tok/s prefill, 11 tok/s gen (VRAM spilled into shared memory) | Let llama.cpp auto-fit place MoE experts in RAM: 1051 tok/s prefill |

## 8. Measure, then change one thing

- **Choice:** every harness change is checked against a metrics snapshot (`factory-metrics.py --json`) before and after; a change stays only if the target metric improves and verdicts don't get worse. Every control has a reason and a removal condition.
- **How:** [`factory-eval/`](../factory-eval/README.md) runs fixed tasks (feature, bug fix, two-slice feature) through the real template in Docker and grades every run (11 checks + cost/time/tokens vs a committed per-task baseline). The test-first gap in the table above was found by its first run.
- **Why:** without numbers, prompt tweaks accumulate as superstition. Controls built for older model failures get pruned when the failure stops showing up.

## 9. A container for unattended runs

- **Choice:** an optional launcher, [`templates/factory/tools/sandbox/`](../templates/factory/tools/sandbox/README.md), runs `backlog-runner` in a plain Docker container. The code goes in as a git bundle of `main` and is cloned into a named volume. The only way out is an allowlist proxy. A person brings the result back with `fetch.sh` and applies it with `--apply`.
- **Why a container:** on the host a run acts with your own user's rights: your files, your credentials, your network. The guard, deny rules and auto mode check single commands but do not limit what a command can reach once it runs; the guard is regex-based defense in depth, not a sandbox. Running on the host stays the normal way. For unattended runs a container limits what a wrong or injected command can reach.
- **Why plain Docker, not Docker Sandboxes (`sbx`) or a dev container:** the template and its eval already use Docker, so the launcher needs nothing new, can be tested in this repo (`factory-eval/sandbox-eval.sh`) and needs no extra account. `sbx` isolates harder, but it is untested with this template. A dev container ties the setup to an editor.
- **Why a clone in a volume and a person-run fetch, not a bind mount:** a bind mount gives the agent your working tree: ignored files such as `.env`, untracked files, remotes and hooks in `.git`, with write access to all of it. The clone holds committed state only and has no remote. Fetched commits are untrusted input, so `fetch.sh` checks them, runs none of their code, and a person applies them; gate files are judged by the host's own `merge-worktree.sh`.
- **Limits:** the token and the source stay readable in the container and the allowed hosts stay reachable, so the backlog must be trusted. The sandbox README lists the rest.

## 10. Short replies in complete sentences

- **Choice:** reply rules cap length and list what to leave out; they no longer ask for dropped articles, fragments and arrows.
- **Alternative:** the earlier clipped style, which saved a few output tokens per reply.
- **Why:** Opus and Sonnet 5.6 follow such rules literally, and the text gets much harder to read. Output tokens are a small share of the pipeline's total; a misread report costs a cycle. A cap also made reports drop failed checks, so those are now exempt from it.
