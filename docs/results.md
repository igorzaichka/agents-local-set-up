# Results

Numbers from real runs of the factory in three private projects, one developer. Projects are anonymized; raw snapshots stay local. Measured 2026-11-26.

| Project | Stack | Reviewed tasks |
|---|---|---|
| A | Rust workspace + Godot (GDExtension) game client | 146 |
| B | Rust/libSQL server + Flutter app | 103 |
| C | Godot C# game + .NET server, Android export | 45 |

## Pipeline metrics

Source: `python tools/factory-metrics.py --repo <project> --reviews --json` ([script](../templates/factory/tools/factory-metrics.py)). Stage numbers come from Claude Code subagent transcripts, which Claude Code prunes after a retention window, so they cover the most recent runs only. Review numbers come from the append-only `.speckit/<slug>/review.md` logs written by [`persist_review.py`](../templates/factory/tools/factory/persist_review.py); they cover every task since that log format was introduced.

### Review cycles and first-pass approval

| Project | Tasks with cycle history | Slices | Review cycles / task | Review cycles / slice | First-pass approval (slice) | First-pass approval (task) | Finally approved |
|---|---|---|---|---|---|---|---|
| A | 133 | 267 | 2.43 | 1.21 | 85.4 % | 79.7 % | 133 / 133 |

- First pass = the slice's cycle-1 review returned `approved`; a task counts when all its slices did.
- B (103 tasks) and C (45 tasks) predate the append-only log: `review.md` kept only the final verdict, so their cycle history is unknown (`legacy` in the script output).
- Cycle cap is 3 per slice. Of 323 review entries in A, 264 are cycle 1, 46 cycle 2, 4 cycle 3; one task went past the cap with a written `--override` (up to cycle 8).

### Tokens and time per task

One orchestrator run = one task. Tokens are summed over the five pipeline stages.

| Project | Tasks in transcript window | Tokens / task (input incl. cache + output) | Output tokens / task | End-to-end wall time / task (orchestrator avg) |
|---|---|---|---|---|
| A | 28 | 9.8 M | 78 k | 115 min |
| B | 67 | 4.0 M | 47 k | 32 min |

Most input is cache reads (dev stage 96-98 % cache hit), which are billed at a fraction of fresh input. That is why the 1 h cache TTL is set on every stage agent. C has no orchestrator runs left in its transcript window.

### Per stage

| Stage | Runs A / B | Turns avg A / B | Peak context avg A / B | Output tokens per run A / B | Cache hit A / B | Wall min avg A / B |
|---|---|---|---|---|---|---|
| orchestrator | 28 / 67 | 19.5 / 11.7 | 44k / 33k | 7.1k / 5.0k | 93.6 / 92.9 % | 114.6 / 31.6 |
| intake | 26 / 52 | 7.3 / 6.7 | 65k / 55k | 11.6k / 8.9k | 82.9 / 83.6 % | 1.7 / 1.4 |
| dev | 48 / 100 | 48.1 / 23.2 | 107k / 74k | 31.4k / 18.8k | 97.9 / 96.2 % | 44.3 / 11.0 |
| qa | 27 / 59 | 7.3 / 8.8 | 40k / 44k | 2.6k / 3.5k | 87.4 / 89.8 % | 6.5 / 7.0 |
| review | 43 / 98 | 6.4 / 6.9 | 45k / 47k | 2.3k / 2.9k | 84.7 / 87.5 % | 0.7 / 2.5 |

Dev dominates tokens and time: it is the only stage that writes code and runs the suites. Review stays cheap (fresh context, read-only, ~7 turns), so a review cycle costs little compared with a dev re-run.

## End-to-end eval

[`factory-eval/`](../factory-eval/README.md) runs the template on fixed tasks in Docker and grades every run: `slugify` (feature), `fix-truncate` (bug fix in existing code), `batch-cli` (two-slice feature). The committed baseline is from 2026-12-23: Claude Code 2.1.357, Sonnet 5.6, and Opus 5.6 for the `fix-truncate` intake (high priority). All 6 runs pass all 11 checks, and every slice was approved on the first review. Recording: [factory-demo.gif](factory-demo.gif) (older template).

Medians of 2 runs per task, API-equivalent cost. "Old template" is `c1ce732` on the same models and Claude Code version:

| Task | Previous baseline (2026-11-26, 5.5 era) | Old template on 5.6 | Current baseline |
|---|---|---|---|
| `slugify` | 1.5 min, $0.45, 290 k tokens | 1.7 min, $0.52, 380 k | 2.4 min, $0.68, 510 k |
| `fix-truncate` | 1.7 min, $0.59, 285 k tokens | 1.5 min, $0.64, 385 k | 1.9 min, $0.75, 415 k |
| `batch-cli` | 3.8 min, $1.12, 925 k tokens | 7.3 min, $1.79, 1.97 M | 5.9 min, $1.66, 1.21 M |

- Against the old template on the same models, the two-slice task costs 8 % less and the small tasks 16-31 % more. Part of the extra cost is intended: a full gate after the last review, and a review that reads the changed and untracked files in the working tree.
- The old template on 5.6 also costs more than the previous baseline. That baseline was measured on an older template, so the difference is not a pure model effect.
- Two runs per task show direction, not size.

Reviewer eval on Sonnet 5.6 (2 runs per case, $4.06): 14 / 14 planted defects caught, 0 / 8 clean changes flagged. A run earlier the same day flagged 1 of 8, because one of three limit tests was missing; `review` now accepts a limit that is tested on both sides of its boundary.

## Local model benchmark

Host: RTX 4060 8 GB, 32 GB RAM, Windows 11. Tool: [`opencode/bench/ab_bench.py`](../opencode/bench/ab_bench.py).

### Speed

| Model (quant) | Runtime / placement | Prompt tokens | Prefill tok/s | Gen tok/s | Date |
|---|---|---|---|---|---|
| Qwen3.6-35B-A3B (UD-IQ4_XS) | llama.cpp, auto-fit (experts in RAM) | 24.0k | 1053 | 11.6 | 2026-11-26 |
| Qwen3.6-35B-A3B (UD-IQ4_XS) | llama.cpp, auto-fit | 8.5k | 1029 | 21.6 | 2026-11-26 |
| Qwen3.6-35B-A3B (UD-IQ4_XS) | llama.cpp, auto-fit | 7k | 1051 | 24.3 | earlier run ([llama/README](../llama/README.md)) |
| Qwen3.6-35B-A3B (UD-IQ4_XS) | llama.cpp, forced `-ngl 99 --n-cpu-moe 28` (VRAM overflow) | 7k | 102 | 11 | earlier run |
| Qwen3-Coder-30B-A3B (`qwen3-coder-fast`) | Ollama | 1.8k | 991 | 25.6 | earlier run ([opencode/README](../opencode/README.md)) |

Generation speed halves between 8k and 24k context; prefill stays flat. Shorter prompts (Headroom compression, RTK, terse agent files) pay off twice on this hardware.

### Task results

| Model | Harness | Task | Result | Wall time |
|---|---|---|---|---|
| Qwen3-Coder-30B-A3B | `ab_bench.py tasks` (single agent) | built-in `fix-off-by-one` | PASS | 38 s |
| Qwen3-Coder-30B-A3B | OpenCode orchestrator, full pipeline | real backlog task (small server fix, Rust) | FAIL: built an unrelated feature | 35.5 min |
| Qwen3.6-35B-A3B | OpenCode orchestrator, full pipeline, overlay rules | same task | PARTIAL: right code site, but fix ineffective on the production DB engine and test vacuous; pipeline self-approved | 27.5 min |
| dense 27B | Ollama, full pipeline | small task | FAIL: wrong feature | 35 min |
| Claude Sonnet (factory default) | Claude Code, full pipeline | project A / B tasks | 133 / 133 approved, 85 % slices first-pass (above) | 32-115 min avg |

Graded by the `opencode-eval` agent (task match, instruction following, code quality, gates, speed; 0-5 each). Qwen3.6 scored 3 / 3 / 2 / 1 / 2. Conclusion: local models are usable for single-file fixes and as a learning loop for overlay rules, not yet as an unattended pipeline. Claude stays the default; OpenCode/Codex exports are optional.

## Reproduce

    python tools/factory-metrics.py --reviews                 # in a factory repo
    python opencode/bench/ab_bench.py speed --llamacpp http://127.0.0.1:8090 qwen3.6-35b-a3b
    python opencode/bench/ab_bench.py speed --ctx 7000 --llamacpp http://127.0.0.1:8090 qwen3.6-35b-a3b
    python opencode/bench/ab_bench.py tasks headroom-ollama/qwen3.6-35b-a3b
