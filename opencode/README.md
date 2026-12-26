# OpenCode (local models)

OpenCode is the agent client. Start a server using [llama.cpp + Headroom](../llama/README.md) (daily setup) or [Ollama](../ollama/README.md) (manual fallback), then connect with the providers in this folder. Either runtime can also serve other clients.

Tested with OpenCode 1.19.4 and RTK 1.0.1.

    OpenCode ──► provider "headroom-ollama" ──► Headroom :8787 ──► llama-server :8090
             ├─► provider "llamacpp" ──────────────────────────► llama-server :8090
             └─► provider "ollama" (manual fallback) ───────────► Ollama :11434

## Install and restore (Windows)

Install OpenCode with `npm i -g opencode-ai@1.19.4` (exact version; stay on 1.x, see below; `%APPDATA%\npm\opencode`). Install RTK's release binary at `~/.local/bin/rtk.exe`; see [RTK setup](../claude/RTK.md).

Copied config source/restore: `~/.config/opencode/`. Re-copy live configuration from that directory when syncing this repo.

## Files

| File | Target |
|---|---|
| `opencode.json` | `~/.config/opencode/opencode.json` |
| `package.json`, `.gitignore` | `~/.config/opencode/` (then `npm install` there) |
| `plugins/rtk.ts` | `~/.config/opencode/plugins/rtk.ts` (RTK rewrite of bash commands) |
| `plugins/guard.js` | `~/.config/opencode/plugins/guard.js`: same user-scope guard as Claude Code (`~/.claude/guard/`, see `../claude/README.md`); always runs, also in projects with their own guard (both check) |
| `AGENTS.md` | `~/.config/opencode/AGENTS.md`: global Context hygiene, script-first + terse output rules (Claude's `CLAUDE.md` is disabled for OpenCode) |

## Connect to a local model

| Provider | Base URL on the host | Setup |
|---|---|---|
| `headroom-ollama` (default) | `http://127.0.0.1:8787/v1` | [llama.cpp + Headroom](../llama/README.md); real `HEADROOM_PROXY_TOKEN` required, including loopback |
| `llamacpp` | `http://127.0.0.1:8090/v1` | Same llama-server directly, for debugging Headroom; same token (llama-server `LLAMA_API_KEY`) |
| `ollama` | `http://localhost:11434/v1` | [Ollama](../ollama/README.md); start manually after stopping llama-server |

`opencode.json` defaults to `headroom-ollama/qwen3.6-35b-a3b`. The legacy provider ID `headroom-ollama` is retained for existing clients; Headroom forwards to llama-server in the daily setup.

Use only model IDs returned by the selected server's `/v1/models` endpoint. `qwen3.6-35b-a3b` has `limit.context 131072` / `output 32768` (thinking counts toward output); match the context limit to the server's `CTX`. The Ollama models use `49152` / `8192`.

For another machine, follow the [LAN host setup](../llama/LAN.md), then set the provider's `options.baseURL` to `http://<host-ip>:8787/v1` and its API key to the real proxy token. The copied config reads it as `{env:HEADROOM_PROXY_TOKEN}`, so set that variable on each client instead of pasting the token. Keep tokens in local config or environment only. With [LAN HTTPS](../llama/LAN.md#transport-security-tls) use `https://<host-ip>:8443/v1` and set `NODE_EXTRA_CA_CERTS` to the mkcert `rootCA.pem`. Preserve each model's `limit`; without it, tool calls break.

### Example: client on another PC

Save as `opencode.json` on the client (or merge the `lan-headroom` provider into an existing file). Replace `<host-ip>` with the host's IP (`ipconfig` on the host; reserve it in the router so it stays fixed). Set `HEADROOM_PROXY_TOKEN` in the client's user environment to the real token; an empty `apiKey` returns 401.

```json
{
  "$schema": "https://opencode.ai/config.json",
  "provider": {
    "lan-headroom": {
      "npm": "@ai-sdk/openai-compatible",
      "name": "llama.cpp via Headroom (LAN)",
      "options": {
        "baseURL": "http://<host-ip>:8787/v1",
        "apiKey": "{env:HEADROOM_PROXY_TOKEN}",
        "timeout": 600000,
        "headers": { "X-Client-Id": "my-pc", "X-Priority": "normal" }
      },
      "models": {
        "qwen3.6-35b-a3b": {
          "name": "qwen3.6-35b-a3b (LAN)",
          "limit": { "context": 131072, "output": 32768 }
        }
      }
    }
  },
  "model": "lan-headroom/qwen3.6-35b-a3b"
}
```

`X-Client-Id` and `X-Priority` (`high|normal|low`) feed the host's [request queue](../llama/LAN.md#request-queue); both are optional. Check the connection with `curl -H "Authorization: Bearer <token>" http://<host-ip>:8787/v1/models`.

## Client settings

- `compaction.prune: true`: drops old tool outputs → smaller prefill.
- `autoupdate: notify`: no surprise upgrades (session sharing was removed in 1.19.1, so no `share` key).
- **Stay on OpenCode 1.x.** OpenCode 2 (`@opencode/cli`) doesn't run V1 plugins (`plugins/rtk.ts`, `plugins/guard.js`,
  the factory's generated guard) and replaces `permission` with an ordered `permissions` list (`bash` → `shell`,
  `task` → `subagent`). No `/update` or `opencode upgrade --major` until the plugins and `export-opencode.py` are ported.
- `permission.bash`: `*` ask; read-only commands (`ls`, `cat`, `grep`, `git status/diff/log/show`, `rtk` equivalents) allow;
  deny force-push, push to main, `rm -rf /*`, `rm -rf ~*` (plain and `rtk`-prefixed; last match wins). Local models
  follow injected instructions easily, so other shell commands need your approval; `opencode run --auto` skips prompts.
- `watcher.ignore`: build/output dirs.

## Environment (user scope)

| Var | Value | Why |
|---|---|---|
| `DO_NOT_TRACK` | `1` | Disable telemetry |
| `OPENCODE_DISABLE_CLAUDE_CODE` | `1` | Don't load `CLAUDE.md`/`.claude/` (avoids double instructions) |
| `OPENCODE_DISABLE_CLAUDE_CODE_SKILLS` | `1` | Don't load `.claude/skills/` (use `.agents/skills/`) |
| `HEADROOM_PROXY_TOKEN` | *Secret, set locally* | Authenticate to Headroom |

Server variables belong in [llama/](../llama/README.md#environment-user-scope) and [ollama/](../ollama/README.md#environment-user-scope).

## Model A/B benchmark

`bench/ab_bench.py` (stdlib only), run on the model host:

    python opencode/bench/ab_bench.py speed --llamacpp http://127.0.0.1:8090 qwen3.6-35b-a3b
    python opencode/bench/ab_bench.py speed qwen3-coder-fast        # Ollama fallback (stop llama-server first)
    python opencode/bench/ab_bench.py tasks headroom-ollama/qwen3.6-35b-a3b

- `speed`: ~20k-token prompt (OpenCode-sized), warm-up + 2 runs; prefill/gen tok/s.
- `tasks`: 3 built-in red-test repos (bug fix, feature with limits, multi-file change) or
  `--tasks file.json` (`{id, repo, base, prompt, check}`); `opencode run --auto`, then the
  check command decides pass/fail. One warm-up run per model first.
- Results: `bench/results/<date>-<mode>.json`. Run each mode twice; one model loaded at a time.
- A new model must be in `opencode.json` (both providers) and `/v1/models` before `tasks`.
- Reference (`qwen3-coder-fast`): 1.8k-token prompt → prefill 991 tok/s, gen 25.6 tok/s; `fix-off-by-one` PASS in 38 s.

## Dark factory on the local model

Projects export their Claude Code factory with `python tools/export-opencode.py`
(template: [`../templates/factory/`](../templates/factory/)). Local-model fixes go in
the project overlay `tools/opencode/` (`agents.json`: mode, model, `task` allowlist;
`agents/_all.md`, `agents/<name>.md`: extra rules), never in `.opencode/`. Grade a
model on one backlog task with the `opencode-eval` agent; reports land in
`.speckit/evals/`. Run it with:

    opencode run --agent orchestrator --auto -m headroom-ollama/qwen3.6-35b-a3b "<task ID>"

**Warning:** `--auto` skips every permission prompt, and local models follow injected instructions easily (from task text, files, tool output). Run it only in a throwaway worktree or container, on a trusted backlog.

## Health check

Check the [llama.cpp host](../llama/README.md#health-check) or [Ollama API](../ollama/README.md#clients), then run `opencode` (default model: `headroom-ollama/qwen3.6-35b-a3b`).
