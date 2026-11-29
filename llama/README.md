# llama.cpp + Headroom

Shared local model server for OpenCode and other OpenAI-compatible clients. llama.cpp runs the model on loopback; Headroom compresses prompts and exposes a token-protected API locally and over the LAN. Ollama is an [alternative runtime](../ollama/README.md).

**LAN use:** Headroom defaults to plain HTTP on `0.0.0.0:8787`, so the bearer token crosses the network in cleartext. Trusted private network only; otherwise use TLS as described in [LAN.md](LAN.md#transport-security-tls).

    OpenAI-compatible client ──► Headroom :8787 (token) ──► llama-server 127.0.0.1:8090
    Local client ──► llama-server 127.0.0.1:8090 (direct, for debugging)

Tested with Headroom 0.41.0 and llama.cpp b11873 (CUDA 13.4).

## Hardware and model choice

RTX 4060, 8 GB VRAM + 32 GB RAM. The daily model is `qwen3.6-35b-a3b` (Qwen3.6-35B-A3B, Unsloth `UD-IQ4_XS`, 16.9 GB): a thinking MoE model with 3B active parameters per token. Keep agent instructions explicit; community reports include system-prompt non-compliance.

The 30–35B MoE models here exceed 8 GB VRAM. llama.cpp auto-fit keeps attention, shared weights and the KV cache on the GPU and moves expert weights to RAM. Leave `-ngl` and `--n-cpu-moe` unset so auto-fit can place the weights. Fewer input tokens (Headroom, RTK, short instructions) still mean faster turns.

Community reports on 8 GB cards: Qwen3.6-35B-A3B 4 → 33 tok/s ([WindowsForum](https://windowsforum.com/news/llama-cpp-n-cpu-moe-run-qwen3-35b-faster-on-8gb-rtx-laptop-gpus.449607/)), Qwen3-Coder-30B-A3B 13 → 32 tok/s ([dev.to](https://dev.to/upayanghosh/from-oom-to-262k-context-running-qwen3-coder-30b-locally-on-8gb-vram-1ej1)). The recorded Qwen3.6 agent-quality reference is SWE-bench Verified 73.4, with agent benchmarks run using OpenCode.

Ollama's whole-layer offload was slower in this setup; a dense 27B pipeline run took 35 minutes for a small task and built the wrong feature. Small dense models that fit fully in 8 GB (Qwen2.5-Coder 7B, Qwen3.5 4B/9B) are faster but were too weak for the multi-stage agent pipelines used here. See [Ollama models and settings](../ollama/README.md).

## Install (Windows)

| Tool | How | Path |
|---|---|---|
| llama.cpp | Release zips `llama-<build>-bin-win-cuda-13.4-x64.zip` + `cudart-llama-bin-win-cuda-13.4-x64.zip` from [ggml-org/llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases), unzipped into one folder (CUDA 13 needs NVIDIA driver ≥ 580) | `D:\llm\llama.cpp\llama-server.exe` |
| uv | Official installer | `~/.local/bin/uv.exe` |
| Headroom | `uv tool install --python 3.13 "headroom-ai[proxy,code]==0.41.0"` | `~/.local/bin/headroom.exe` |

## Files and startup

These host scripts are maintained in this repo. Run them from `llama/`, or copy them together to a host directory; no OpenCode installation or app-repository checkout is needed. Moving an existing launcher installation requires updating its Desktop shortcut or scheduled-task path.

| File | Purpose |
|---|---|
| [`start-local-lan.bat`](start-local-lan.bat) | Start llama-server on loopback and authenticated Headroom on the LAN; settings: `CTX`, `FIT_TARGET`, `THREADS` |
| [`stop-local-lan.bat`](stop-local-lan.bat) | Stop Headroom, llama-server, and Ollama |
| [`headroom-service.ps1`](headroom-service.ps1) | Manage and verify the strict proxy lifecycle |
| [`headroom_host.py`](headroom_host.py) | Require Bearer authentication for every caller except `GET /health` |
| [`LAN.md`](LAN.md) | Token, firewall, host, and client setup |
| [`tests/`](tests/) | Offline host authentication and lifecycle tests |

Runtime logs and managed process identity live under `%LOCALAPPDATA%\local-ai`; tokens stay in the environment.

## Model (llama.cpp)

    hf download unsloth/Qwen3.6-35B-A3B-GGUF --include "*UD-IQ4_XS*" --local-dir D:\llm_models\gguf

(`pip install -U "huggingface_hub[cli]"` for `hf`, or download the file from the Hugging Face page.) [`start-local-lan.bat`](start-local-lan.bat) then runs:

    llama-server -m D:\llm_models\gguf\Qwen3.6-35B-A3B-UD-IQ4_XS.gguf --alias qwen3.6-35b-a3b
      --host 127.0.0.1 --port 8090 -fitt 1024 -b 2048 -ub 2048 --load-mode none
      -fa on -ctk q8_0 -ctv q8_0 -c 131072 -np 1 -t 6 --jinja --temp 0.6 --top-p 0.95
      --top-k 20 --min-p 0 --presence-penalty 0 --no-ui

Measured (RTX 4060, 7k-token prompt): prefill 1051 tok/s, generation 24.3 tok/s, 6.6 GB VRAM. Forcing `-ngl 99 --n-cpu-moe 28` instead overflowed VRAM into shared memory: prefill 102 tok/s, generation 11 tok/s.

| Flag | Why |
|---|---|
| `-fitt 1024` (no `-ngl`, no `--n-cpu-moe`) | Auto-fit places layers and experts so 1024 MiB VRAM stays free. Forcing `-ngl` disables auto-fit (`failed to fit params` in the log). `FIT_TARGET=512` in the script: ~4% faster, but other GPU apps can then push the model into shared memory (10x slower) |
| `-b 2048 -ub 2048` | Large prompt batches: expert weights in RAM are streamed per batch, so prefill gets ~10x faster |
| `--load-mode none` | No mmap; llama.cpp warns mmap is slow with tensors overridden to CPU |
| `-fa on -ctk q8_0 -ctv q8_0` | Flash attention + 8-bit KV cache: half the KV memory, negligible quality loss |
| `-c 131072` | Model card advises ≥ 128K context to keep thinking quality. Clients must use the same context limit; see [OpenCode](../opencode/README.md#connect-to-a-local-model) |
| `-np 1` | One request slot: all KV memory goes to one context (single user) |
| `-t 6` | One thread per performance core (i5-14400F has 6 P-cores) |
| `--jinja` | Use the model's own chat template (needed for tool calls) |
| `--temp 0.6 --top-p 0.95 --top-k 20 --min-p 0 --presence-penalty 0` | Model card preset "thinking mode, precise coding" |
| `--host 127.0.0.1` | Only Headroom is exposed to the LAN. Loopback is still reachable from Docker Desktop containers and local processes, so the script also sets `LLAMA_API_KEY` (env, not argv) to the proxy token |

## Environment (user scope)

| Var | Value | Why |
|---|---|---|
| `HEADROOM_OFFLINE` | `1` | No network from Headroom |
| `HEADROOM_PROXY_TOKEN` | *Secret, set locally* | Proxy token; never commit |
| `DO_NOT_TRACK` | `1` | Disable telemetry |
| `HEADROOM_PYTHON` | Optional local path | Override the default UV tool Python path |
| `OPENAI_TARGET_API_URL` | `http://127.0.0.1:8090/v1` | Upstream API; the startup script sets this to llama-server; use the [manual Ollama procedure](../ollama/README.md#headroom-and-lan) for the fallback |

## Headroom

Headroom: OpenAI-compatible proxy that compresses tool output, logs and history before they reach the model.

    uv tool install --python 3.13 "headroom-ai[proxy,code]==0.41.0"
    powershell -NoProfile -ExecutionPolicy Bypass -File .\headroom-service.ps1 -Action Start

- Upstream is llama-server (`:8090`); for the Ollama fallback restart Headroom
  with `OPENAI_TARGET_API_URL=http://127.0.0.1:11434/v1` in the process environment.
- Skip `[ml]` / `[all]` extras: their model competes with the LLM for CPU/RAM.
- Run the proxy yourself; don't use `headroom wrap opencode` (without
  `--openai-api-url` it forwards to api.openai.com).
- Clients must select model IDs returned by authenticated `/v1/models`; all callers, including loopback, need the real token.

Headroom 0.41.0 exempts loopback peers from stock authentication; Docker Desktop also arrives as loopback. `headroom_host.py` wraps its public app factory with strict Bearer validation before Headroom sees a protected request. Only `GET /health` is public. `start-local-lan.bat` uses `headroom-service.ps1`, which checks valid, missing and invalid model-route tokens on every run. It replaces only a positively identified Headroom proxy and records PID plus process creation time; `stop-local-lan.bat` uses that identity and never kills arbitrary Python processes. Runtime tokens stay in the environment, not process arguments or logs. Headroom drops the client's `Authorization` header before calling the upstream, so `headroom_host.py` adds `Bearer <token>` to upstream requests only (llama-server runs with `LLAMA_API_KEY`; Ollama ignores the header). Tokens shorter than 32 printable characters are refused at startup; failed logins are logged by client IP and locked out per IP ([LAN.md](LAN.md#client)). No app-repository checkout is needed.

Offline host checks from the repo root: `python -m unittest discover -s llama/tests`.

## Clients

Use `http://127.0.0.1:8787/v1` on the host or `http://<host-ip>:8787/v1` over the LAN. Set the client's API key to the local `HEADROOM_PROXY_TOKEN` value and select a model returned by authenticated `/v1/models`. The configured llama.cpp alias is `qwen3.6-35b-a3b`, with context `131072` and output `32768` in OpenCode (thinking counts toward output).

See [OpenCode connection settings](../opencode/README.md#connect-to-a-local-model) for that client, or [LAN setup](LAN.md#client) for generic API checks. Direct `http://127.0.0.1:8090/v1` access is for local debugging only and needs the same token.

## KV-cache reuse (hybrid model)

Qwen3.6 is a hybrid model (Gated DeltaNet + attention). Its recurrent state can't be truncated, so when the prompt prefix changes llama-server falls back to the last context checkpoint, or re-reads the whole prompt (`forcing full prompt re-processing`, visible only at `-lv 4`). Measured with the flags above, a ~25k-token system prompt, 3 turns, assistant reasoning not re-sent (as OpenCode does):

| Case | Turn 1 prefill | Later turns |
|---|---|---|
| Append-only history | 24.8k tok, 22.9 s | 36-59 new tok, 0.7-0.9 s (24.8k cached) |
| Old tool output pruned (`compaction.prune`) | same | 59 tok, 0.9 s: checkpoint before the pruned message restored |
| Same with `-cms 2048` | same | identical |

No full re-processing seen, so no `-cms` / `preserve_thinking` change is needed and `compaction.prune` stays on. Re-check after a llama.cpp or model update: run once with `-lv 4` and grep the log for `forcing full prompt re-processing`.

## Benchmark

The shared speed check lives with the [OpenCode task benchmark](../opencode/README.md#model-ab-benchmark); its `speed` mode calls llama.cpp or Ollama directly without running OpenCode.

    python opencode/bench/ab_bench.py speed --llamacpp http://127.0.0.1:8090 qwen3.6-35b-a3b

Run this command from the repo root, with only one model loaded at a time.

## Health check

    curl http://127.0.0.1:8787/health     # "status": "healthy"
    curl http://127.0.0.1:8090/health     # {"status":"ok"} (503 while the model loads; no key needed)
    nvidia-smi                         # VRAM ~6.6 GB used by llama-server; > 7.8 GB total = overflow risk
