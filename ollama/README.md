# Ollama

Alternative local model runtime, used as a manual fallback to [llama.cpp + Headroom](../llama/README.md). Its API can serve OpenCode or another OpenAI-compatible client. Stop llama-server before loading an Ollama model; they compete for VRAM.

## Install and restore (Windows)

Install Ollama with its official installer (`%LOCALAPPDATA%\Programs\Ollama\ollama.exe`). The copied config source/restore directory is `~/.ollama/`; re-copy configuration from there when syncing this repo.

| File | Target / purpose |
|---|---|
| [`config.json`](config.json) | `~/.ollama/config.json`: app integrations, including OpenCode |
| [`server.json`](server.json) | `~/.ollama/server.json`: cloud toggle (`disable_ollama_cloud: true`) |
| [`qwen3-coder-fast.Modelfile`](qwen3-coder-fast.Modelfile) | Local model definition; use with `ollama create` |

## Models

| Model | Runtime | Use |
|---|---|---|
| `qwen3-coder-fast` (Qwen3-Coder 30B MoE, batch 2048) | Ollama | Fallback only. Weaker agent quality |
| `qwen3-coder:30b` | Ollama | Base model the `-fast` variant is built from |
| `gemma4:12b` | Ollama | Small model (8 GB); not in `opencode.json` |
| `gemma4:31b-cloud` | Ollama | Ollama **cloud** model, disabled: `~/.ollama/server.json` `disable_ollama_cloud: true` keeps the stack local-only (code never leaves the machine); removed from the OpenCode integration in `config.json` |

The `-fast` variant uses `num_batch 2048` and `num_ctx 49152`. Build from the repo root:

    ollama pull qwen3-coder:30b
    ollama create qwen3-coder-fast -f ollama/qwen3-coder-fast.Modelfile

## Environment (user scope)

| Var | Value | Why |
|---|---|---|
| `OLLAMA_CONTEXT_LENGTH` | `49152` | Match the client context limit; mismatch → silent truncation or wasted KV memory |
| `OLLAMA_FLASH_ATTENTION` | `1` | Required for quantized KV cache |
| `OLLAMA_KV_CACHE_TYPE` | `q8_0` | Halves KV memory, negligible quality loss |
| `OLLAMA_NUM_PARALLEL` | `1` | Single user; all memory to one context |
| `OLLAMA_KEEP_ALIVE` | `-1` | Keep model loaded (reload costs minutes) |
| `OLLAMA_MAX_LOADED_MODELS` | `1` | With `KEEP_ALIVE=-1`, switching models would try to keep both (19+18 GB > 32 GB RAM) |
| `OLLAMA_MODELS` | e.g. `D:\llm_models` | Model store on a large disk (optional) |

Restart Ollama after changing these variables. Keep it bound to loopback (`OLLAMA_HOST=127.0.0.1:11434`); the configured direct API has no authentication.

## Clients

The local OpenAI-compatible endpoint is `http://127.0.0.1:11434/v1`. Select a model installed in Ollama (`ollama list`); [OpenCode](../opencode/README.md#connect-to-a-local-model) already defines the `ollama` provider for the fallback models. Its limits are context `49152` and output `8192`.

    curl http://127.0.0.1:11434/v1/models

## Headroom and LAN

Reuse the shared [Headroom host files and LAN setup](../llama/LAN.md). From `llama/`, run `stop-local-lan.bat`, then start Ollama on loopback:

    $env:OLLAMA_HOST='127.0.0.1:11434'
    $env:OLLAMA_MODELS='D:\llm_models'
    ollama serve

In a second terminal in `llama/`, select Ollama as the proxy upstream and start the strict launcher:

    $env:OPENAI_TARGET_API_URL='http://127.0.0.1:11434/v1'
    powershell -NoProfile -ExecutionPolicy Bypass -File .\headroom-service.ps1 -Action Start

Set `HEADROOM_PROXY_TOKEN` as described in the LAN guide first. Clients then use the same token-protected `:8787/v1` endpoint with an Ollama model ID. `start-local-lan.bat` always selects llama.cpp and stops Ollama; use the manual commands above for this fallback.
