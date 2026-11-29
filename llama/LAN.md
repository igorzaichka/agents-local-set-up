# LAN setup: model server on loopback, only Headroom exposed

One host runs the model; OpenCode and other OpenAI-compatible clients use it through Headroom with a bearer token. llama-server (and the Ollama fallback) stays on loopback.

    API client ──LAN──► host Headroom 0.0.0.0:8787 (token) ──► llama-server 127.0.0.1:8090

> **Warning:** never bind llama-server to `0.0.0.0` and never set
> `OLLAMA_HOST=0.0.0.0`. Neither has authentication; anyone on the network
> could use the model.
>
> **Warning:** by default Headroom serves plain HTTP on `0.0.0.0:8787`, so the bearer token and prompts cross the LAN in cleartext. Use it on a trusted private network only; otherwise enable [TLS](#transport-security-tls).

`<host-ip>` = the host's LAN IP (`ipconfig`); replace it everywhere below.

Host commands below run from this folder (`llama/`), with Headroom installed as described in [README.md](README.md#install-windows).

## Host (Windows, PowerShell)

1. Generate token once (saved to User env; printed for client use):

       $t = -join ((1..32) | % { '{0:x2}' -f (Get-Random -Max 256) }); [Environment]::SetEnvironmentVariable('HEADROOM_PROXY_TOKEN',$t,'User'); $t

2. Start llama-server on loopback only, keyed with the proxy token (flags explained in [`README.md`](README.md#model-llamacpp)):

       $env:LLAMA_API_KEY = [Environment]::GetEnvironmentVariable('HEADROOM_PROXY_TOKEN','User')
       D:\llm\llama.cpp\llama-server.exe -m D:\llm_models\gguf\Qwen3.6-35B-A3B-UD-IQ4_XS.gguf --alias qwen3.6-35b-a3b --host 127.0.0.1 --port 8090 -fitt 1024 -b 2048 -ub 2048 --load-mode none -fa on -ctk q8_0 -ctv q8_0 -c 131072 -np 1 -t 6 --jinja --temp 0.6 --top-p 0.95 --top-k 20 --min-p 0 --presence-penalty 0 --no-ui

3. Start Headroom on LAN (new terminal; token read from env):

       powershell -NoProfile -ExecutionPolicy Bypass -File .\headroom-service.ps1 -Action Start

4. Firewall rule once (admin), Private networks and your client devices only (give them DHCP reservations too):

       New-NetFirewallRule -DisplayName "Headroom 8787 LAN" -Direction Inbound -Protocol TCP -LocalPort 8787 -RemoteAddress <client-ip-1>,<client-ip-2> -Action Allow -Profile Private

   The home network must be categorized Private (`Get-NetConnectionProfile`; change with `Set-NetConnectionProfile -InterfaceAlias <name> -NetworkCategory Private`). Do not use `-Profile Any` (includes Public networks such as cafés) or `-RemoteAddress LocalSubnet` (admits every device on the network). Add a device later with `Set-NetFirewallRule -DisplayName "Headroom 8787 LAN" -RemoteAddress <old IPs>,<new IP>`. [`start-local-lan.bat`](start-local-lan.bat) warns when the rule is missing, not Private-only, or uses an address keyword instead of explicit IPs.

5. Router: DHCP reservation for host IP.

Steps 2-3 stop on reboot. After each boot run [`start-local-lan.bat`](start-local-lan.bat)
(create a Desktop shortcut; keep its companion files together): stops Ollama if it runs (frees VRAM), starts llama-server on
loopback + Headroom on LAN hidden (logs in `%LOCALAPPDATA%\local-ai`), waits until
the model is loaded (1-3 min), verifies valid/missing/invalid token behavior and the firewall rule, prints the LAN URL,
closes itself. Re-run is safe. Stop: [`stop-local-lan.bat`](stop-local-lan.bat)
(Headroom, llama-server, Ollama). Tune VRAM margin with `FIT_TARGET` and context with
`CTX` at the top of the script.

For the Ollama fallback, follow [Ollama's Headroom and LAN procedure](../ollama/README.md#headroom-and-lan); it reuses these host files with Ollama as the upstream.

The strict host launcher requires authentication for loopback callers too: Docker
Desktop traffic may appear as `127.0.0.1`. A stock `headroom proxy` command bypasses
that boundary; use this repo's startup script instead. Re-runs migrate an identified
old proxy to the strict launcher; an unknown port owner causes a nonzero failure
without terminating it. A managed PID record under `%LOCALAPPDATA%\local-ai` includes
process creation time so stopping cannot target a reused PID. All clients must use the real token, not a dummy key.

Docker Desktop containers and local processes also reach ports bound to `127.0.0.1` (verified with `host.docker.internal`), so llama-server gets the proxy token as its API key (`LLAMA_API_KEY` env, set by `start-local-lan.bat`; never in process arguments) and `headroom_host.py` sends it upstream. Only llama-server's `/health` stays public. The script warns when a llama-server started without a key is still running. Ollama has no API key: run the fallback only while you need it. `HEADROOM_PYTHON` may override the default UV tool Python path if your installation is elsewhere.

## Client

1. Test:

       curl -H "Authorization: Bearer <token>" http://<host-ip>:8787/v1/models

2. In any OpenAI-compatible client, set the base URL to `http://<host-ip>:8787/v1`, the API key to the proxy token, and the model to an ID returned above (`qwen3.6-35b-a3b` for llama.cpp). For OpenCode, see [provider configuration](../opencode/README.md#connect-to-a-local-model) and the copied [`opencode.json`](../opencode/opencode.json). Every OpenCode model needs a `limit` (`qwen3.6-35b-a3b`: `{"context": 131072, "output": 32768}`); without it, tool calls break.

Token is a secret: keep it in the client's local config only, never commit it.

Failed logins: Headroom logs each 401 as `auth failure client=<ip>` (IP only, never the header or token) to its log under `%LOCALAPPDATA%\local-ai`. After 10 failures within 60 s an IP gets `429` with `Retry-After` for every protected route, even with the right token, until the window clears. Tune with `HEADROOM_AUTH_MAX_FAILURES` (`0` disables) and `HEADROOM_AUTH_WINDOW_S`.

## Transport security (TLS)

Plain HTTP lets anyone on the same network segment read the bearer token and prompts. That is acceptable only on a trusted home network with WPA2 or better and no untrusted devices. Otherwise turn on Headroom's built-in HTTPS: with `HEADROOM_TLS_CERT` and `HEADROOM_TLS_KEY` set, Headroom serves HTTPS to the LAN on `8443` and plain HTTP on `127.0.0.1:8787` only (local tools and Docker Desktop keep working unchanged; that traffic never leaves the host). Per-IP lockout and queue fairness still see each client's real IP.

Host, once (PowerShell):

1. Certificate from a local CA ([mkcert](https://github.com/FiloSottile/mkcert)):

       winget install FiloSottile.mkcert
       $tls = "$env:LOCALAPPDATA\local-ai\tls"; New-Item -ItemType Directory -Force $tls | Out-Null
       mkcert -cert-file "$tls\headroom.pem" -key-file "$tls\headroom-key.pem" <host-ip> localhost 127.0.0.1

2. Point Headroom at it (User env) and move the firewall rule to `8443` (admin):

       [Environment]::SetEnvironmentVariable('HEADROOM_TLS_CERT', "$tls\headroom.pem", 'User')
       [Environment]::SetEnvironmentVariable('HEADROOM_TLS_KEY', "$tls\headroom-key.pem", 'User')
       Set-NetFirewallRule -DisplayName "Headroom 8787 LAN" -LocalPort 8443

3. Run `stop-local-lan.bat`, then `start-local-lan.bat`. It prints `https://<host-ip>:8443/v1` and warns if the firewall rule does not open that port.

Each client, once: trust the mkcert root CA. Copy `rootCA.pem` from the folder `mkcert -CAROOT` prints on the host. Never copy `rootCA-key.pem`: anyone holding it can impersonate any HTTPS site to devices that trust this CA, so keep it on the host only.

- Windows: `certutil -user -addstore Root rootCA.pem`
- macOS: `sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain rootCA.pem`
- Linux: copy to `/usr/local/share/ca-certificates/mkcert-root.crt`, then `sudo update-ca-certificates`
- Node-based clients (OpenCode): also set `NODE_EXTRA_CA_CERTS` to the file's path.

Then use `https://<host-ip>:8443/v1`. Test: `curl -H "Authorization: Bearer <token>" https://<host-ip>:8443/v1/models` (Windows `curl.exe` also needs `--ssl-no-revoke`: mkcert certificates have no revocation endpoint). The host itself needs no `mkcert -install`: local tools use `http://127.0.0.1:8787`, and the CA files stay in the folder `mkcert -CAROOT` prints. A bad or unreadable certificate stops Headroom at startup with `HEADROOM_TLS_CERT/HEADROOM_TLS_KEY cannot be loaded`. To go back to HTTP: clear both variables, set the rule to `-LocalPort 8787`, restart. If the host IP changes, re-run the `mkcert -cert-file` line.

## Request queue

llama-server runs one slot (`-np 1`), so concurrent LAN clients would otherwise pile up and time out. Headroom runs an admission queue (`AdmissionQueue` in [`headroom_host.py`](headroom_host.py)) for inference POSTs (`…/v1/chat/completions`, `/completions`, `/responses`, `/messages`). Other routes bypass it; websocket `/v1/responses` is refused (it would bypass the gate), so use HTTP.

- **Priority:** optional request header `X-Priority: high|normal|low` (default `normal`). Advisory on a trusted LAN. Use `high` for interactive chat, `low` for batch or background jobs. Low requests wait behind high ones but are not starved (60 s of age per priority level).
- **Fairness:** one client's burst interleaves with others. Clients are keyed by IP plus optional `X-Client-Id`; Docker Desktop containers share one IP, so give each app its own `X-Client-Id`.
- **Limits:** at most 5 waiting (503 `queue_full`), 2 waiting per client (429 `client_queue_limit`), 150 s max wait (503 `queue_timeout`), 8 MiB body (413). Rejections carry `Retry-After` from the measured service time; OpenAI SDKs retry 429/503 automatically.
- **Disconnects:** a client that leaves while queued, or mid-stream, frees its slot and aborts generation in llama-server.
- **Visibility:** `X-Queue-Wait-Ms` on every admitted response; `GET /queue/status` (token required) shows active, queued by priority, served, rejected, timed-out and abandoned counts. Rejections are logged as warnings.
- **Client timeouts:** queue wait counts against the client's timeout and no bytes are sent while waiting. Set client timeouts to at least 180 s.

Tuning (environment variables read by Headroom at start): `HEADROOM_QUEUE_SLOTS` (default 1), `HEADROOM_QUEUE_DEPTH` (5), `HEADROOM_QUEUE_PER_CLIENT` (2), `HEADROOM_QUEUE_MAX_WAIT_S` (150), `HEADROOM_QUEUE_MAX_BODY_MIB` (8). `start-local-lan.bat` sets `PARALLEL=1` and uses it for both llama `-np` and `HEADROOM_QUEUE_SLOTS`; keep the two equal. More llama slots (`-np 2`) split the context window and VRAM; measure before raising it.

KV cache: with one slot, alternating clients evict each other's prompt prefix. llama.cpp keeps evicted prompts in a host-RAM cache (`--cache-ram`, default 8192 MiB, already on), so a returning client re-prefills less. Prefill is ~1000 tok/s here, so a 50k-token context still costs about a minute on a miss; avoid mixing many large contexts on one slot.
