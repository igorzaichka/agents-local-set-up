"""Host-only Headroom with strict Bearer auth, including Docker Desktop loopback."""

import asyncio
import hmac
import json
import logging
import math
import os
import ssl
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from importlib import import_module
from ipaddress import ip_address
from typing import Any
from urllib.parse import urlsplit

log = logging.getLogger("headroom_host.queue")
auth_log = logging.getLogger("headroom_host.auth")

# Intentional Docker/LAN listener; StrictProxyAuth authenticates every protected request.
HOST = "0.0.0.0"  # nosec B104
LOOPBACK = "127.0.0.1"
HTTP_PORT = 8787
TLS_PORT = 8443

Message = dict[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
Application = Callable[[Message, Receive, Send], Awaitable[None]]


MIN_TOKEN_LENGTH = 32


def validate_token(token: str) -> str:
    if len(token) < MIN_TOKEN_LENGTH or any(not 33 <= ord(char) <= 126 for char in token):
        raise ValueError(f"HEADROOM_PROXY_TOKEN must be supplied at runtime ({MIN_TOKEN_LENGTH}+ printable chars)")
    return token


class StrictProxyAuth:
    """Bearer gate. Failed attempts are logged by client IP (never header/token); an IP with
    `max_failures` failures inside `window` seconds gets 429 for every protected request until
    the window clears, so a wrong-token loop cannot keep probing. `max_failures=0` disables lockout."""

    def __init__(
        self,
        app: Application,
        token: str,
        *,
        max_failures: int = 10,
        window: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.app = app
        self._token = validate_token(token).encode("ascii")  # secret-scan: allow - runtime argument
        self.max_failures, self.window, self._clock = max_failures, window, clock
        self.failed_total = 0
        self._failures: dict[str, deque[float]] = {}

    async def __call__(self, scope: Message, receive: Receive, send: Send) -> None:
        kind = scope["type"]
        public = kind == "http" and scope.get("method") == "GET" and scope.get("path") == "/health"
        if kind not in {"http", "websocket"} or public:
            await self.app(scope, receive, send)
            return
        client = _client_ip(scope)
        recent = self._recent(client)
        if self.max_failures and recent is not None and len(recent) >= self.max_failures:
            retry = max(1, math.ceil(recent[0] + self.window - self._clock()))
            await _deny(kind, send, 429, b'{"error":"too_many_auth_failures"}', [(b"retry-after", str(retry).encode())])
            return
        if self._authorized(scope):
            await self.app(scope, receive, send)
            return
        self._record_failure(client)
        await _deny(kind, send, 401, b'{"error":"unauthorized"}', [(b"www-authenticate", b"Bearer")])

    def _recent(self, client: str) -> "deque[float] | None":
        stamps = self._failures.get(client)
        if stamps is None:
            return None
        cutoff = self._clock() - self.window
        while stamps and stamps[0] <= cutoff:
            stamps.popleft()
        if not stamps:
            del self._failures[client]
            return None
        return stamps

    def _record_failure(self, client: str) -> None:
        if len(self._failures) >= 4096:  # bound memory: drop IPs whose window has cleared
            for stale in list(self._failures):
                self._recent(stale)
        stamps = self._failures.setdefault(client, deque())
        stamps.append(self._clock())
        self.failed_total += 1
        auth_log.warning(
            "auth failure client=%s recent=%d/%d total=%d", client, len(stamps), self.max_failures, self.failed_total
        )
        if len(stamps) == self.max_failures:
            auth_log.warning("auth lockout client=%s for %.0fs", client, self.window)

    def _authorized(self, scope: Message) -> bool:
        values = [value for key, value in scope.get("headers", []) if key.lower() == b"authorization"]
        if len(values) != 1:
            return False
        scheme, separator, token = values[0].partition(b" ")
        return bool(separator) and scheme.lower() == b"bearer" and hmac.compare_digest(token, self._token)


def _client_ip(scope: Message) -> str:
    client = scope.get("client")
    return str(client[0]) if client else "unknown"


async def _deny(kind: str, send: Send, status: int, body: bytes, extra: list[tuple[bytes, bytes]]) -> None:
    if kind == "websocket":
        await send({"type": "websocket.close", "code": 4000 + status})
        return
    headers = [(b"content-type", b"application/json"), *extra]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


INFERENCE_SUFFIXES = ("/v1/chat/completions", "/v1/completions", "/v1/responses", "/v1/messages")
PRIORITIES = {b"high": 0, b"normal": 1, b"low": 2}


class Rejected(Exception):
    def __init__(self, status: int, code: str, retry_after: int) -> None:
        super().__init__(code)
        self.status, self.code, self.retry_after = status, code, retry_after


@dataclass(eq=False)
class _Waiter:
    client: str
    priority: int
    key: float
    future: "asyncio.Future[None]"


class _Lease:
    def __init__(self, queue: "AdmissionQueue", started: float) -> None:
        self._queue, self._started, self._open = queue, started, True

    def release(self) -> None:
        if self._open:
            self._open = False
            self._queue.release(self._started)


class AdmissionQueue:
    """Priority admission gate for inference POSTs; StrictProxyAuth must wrap it.

    Slots mirror llama-server `-np`. A slot is held until the response is complete or the client
    disconnects (which cancels the inner app, so Headroom closes the upstream stream and llama aborts).
    Waiters sort by a static key `enqueue_time + priority * aging + per-client spacing`: low priority
    yields without starving, and one client's burst interleaves with other clients.
    """

    def __init__(
        self,
        app: Application,
        *,
        slots: int = 1,
        max_depth: int = 5,
        per_client: int = 2,
        max_wait: float = 150.0,
        max_body: int = 8 * 1024 * 1024,
        aging: float = 60.0,
        spacing: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if min(slots, max_depth, per_client, max_body) < 1 or max_wait <= 0:
            raise ValueError("Queue limits must be positive")
        self.app, self.slots, self.max_depth, self.per_client = app, slots, max_depth, per_client
        self.max_wait, self.max_body = max_wait, max_body
        self.aging, self.spacing = aging, spacing
        self._clock = clock
        self.active = 0
        self.waiters: list[_Waiter] = []
        self.service_ewma = 20.0
        self.counters = {"served": 0, "rejected": 0, "timed_out": 0, "abandoned": 0}
        self._tails: dict[str, float] = {}

    def _retry_after(self) -> int:
        turns = math.ceil((self.active + len(self.waiters) + 1) / self.slots)
        return max(1, min(300, round(self.service_ewma * turns)))

    def _dispatch(self) -> None:
        while self.active < self.slots and self.waiters:
            waiter = min(self.waiters, key=lambda candidate: candidate.key)
            self.waiters.remove(waiter)
            if not waiter.future.done():
                self.active += 1
                waiter.future.set_result(None)

    def release(self, started: float | None) -> None:
        self.active -= 1
        if started is not None:
            self.service_ewma = 0.7 * self.service_ewma + 0.3 * max(0.0, self._clock() - started)
            self.counters["served"] += 1
        self._dispatch()

    async def acquire(self, client: str, priority: int) -> _Lease:
        now = self._clock()
        if self.active < self.slots and not self.waiters:
            self.active += 1
            return _Lease(self, now)
        if len(self.waiters) >= self.max_depth:
            raise Rejected(503, "queue_full", self._retry_after())
        if sum(w.client == client for w in self.waiters) >= self.per_client:
            raise Rejected(429, "client_queue_limit", self._retry_after())
        tail = max(now, self._tails.get(client, 0.0))
        self._tails[client] = tail + self.spacing
        if len(self._tails) > 256:
            self._tails = {name: value for name, value in self._tails.items() if value > now}
        waiter = _Waiter(client, priority, tail + priority * self.aging, asyncio.get_running_loop().create_future())
        self.waiters.append(waiter)
        try:
            await asyncio.wait_for(waiter.future, self.max_wait)
        except BaseException as error:
            if waiter in self.waiters:
                self.waiters.remove(waiter)
            elif waiter.future.done() and not waiter.future.cancelled():
                self.release(None)  # slot granted while being cancelled: hand it back
            if isinstance(error, TimeoutError):
                self.counters["timed_out"] += 1
                raise Rejected(503, "queue_timeout", self._retry_after()) from None
            raise
        return _Lease(self, self._clock())

    def status(self) -> dict[str, Any]:
        return {
            "slots": self.slots,
            "active": self.active,
            "queued": len(self.waiters),
            "queued_by_priority": {
                n.decode(): sum(w.priority == r for w in self.waiters) for n, r in PRIORITIES.items()
            },
            "service_ewma_s": round(self.service_ewma, 1),
            **self.counters,
        }

    async def __call__(self, scope: Message, receive: Receive, send: Send) -> None:
        kind, path = scope["type"], str(scope.get("path", "")).rstrip("/")
        if kind == "http" and scope.get("method") == "GET" and path == "/queue/status":
            await _json(send, 200, self.status())
        elif kind not in {"http", "websocket"} or not path.endswith(INFERENCE_SUFFIXES):
            await self.app(scope, receive, send)
        elif kind == "websocket":
            await send({"type": "websocket.close", "code": 4403})  # a socket would bypass the gate
        elif scope.get("method") != "POST":
            await self.app(scope, receive, send)
        else:
            await self._gated(scope, receive, send)

    async def _gated(self, scope: Message, receive: Receive, send: Send) -> None:  # noqa: C901
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] != "http.request":
                return
            body += message.get("body", b"")
            if len(body) > self.max_body:
                await _json(send, 413, _error("request_too_large", "Request body exceeds queue limit"))
                return
            if not message.get("more_body"):
                break
        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        priority = PRIORITIES.get(headers.get(b"x-priority", b"").strip().lower(), PRIORITIES[b"normal"])
        label = headers.get(b"x-client-id", b"")[:64].decode("ascii", "replace")
        client = f"{(scope.get('client') or ('?',))[0]}|{label}"

        inbox: asyncio.Queue[Message] = asyncio.Queue()
        gone = asyncio.Event()
        replayed = False

        async def pump() -> None:  # sole reader of the real receive()
            while True:
                event = await receive()
                inbox.put_nowait(event)
                if event["type"] == "http.disconnect":
                    gone.set()
                    return

        async def inner_receive() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            if gone.is_set() and inbox.empty():
                return {"type": "http.disconnect"}
            return await inbox.get()

        queued_at = self._clock()
        lease: _Lease | None = None
        app_task: asyncio.Task[None] | None = None
        pumper = asyncio.create_task(pump())
        watcher = asyncio.create_task(gone.wait())
        acquiring = asyncio.create_task(self.acquire(client, priority))
        try:
            await asyncio.wait({acquiring, watcher}, return_when=asyncio.FIRST_COMPLETED)
            if not acquiring.done():
                acquiring.cancel()
                await asyncio.gather(acquiring, return_exceptions=True)
                self.counters["abandoned"] += 1
                return
            try:
                lease = acquiring.result()
            except Rejected as rejected:
                self.counters["rejected"] += 1
                log.warning("queue reject %s client=%s", rejected.code, client)
                retry = [(b"retry-after", str(rejected.retry_after).encode())]
                await _json(send, rejected.status, _error(rejected.code, "Local model is busy; retry later"), retry)
                return
            if gone.is_set():
                self.counters["abandoned"] += 1
                return
            waited = str(round((self._clock() - queued_at) * 1000)).encode()
            finished = asyncio.Event()
            held = lease

            async def tracked_send(event: Message) -> None:
                if event["type"] == "http.response.start":
                    event = {**event, "headers": [*event.get("headers", []), (b"x-queue-wait-ms", waited)]}
                final = event["type"] == "http.response.body" and not event.get("more_body")
                if final:
                    finished.set()  # before send: uvicorn reports disconnect once the response completes
                await send(event)
                if final:
                    held.release()

            app_task = asyncio.create_task(self.app(scope, inner_receive, tracked_send))
            done = asyncio.create_task(finished.wait())
            try:
                await asyncio.wait({app_task, watcher, done}, return_when=asyncio.FIRST_COMPLETED)
            finally:
                done.cancel()
            if not app_task.done() and not finished.is_set():
                app_task.cancel()  # client left mid-request: abort upstream generation
                self.counters["abandoned"] += 1
            await asyncio.gather(app_task, return_exceptions=True)
            if not app_task.cancelled() and app_task.exception() is not None:
                raise app_task.exception()  # type: ignore[misc]
        finally:
            for task in (acquiring, watcher, pumper, app_task):
                if task is not None and not task.done():
                    task.cancel()
            if lease is not None:
                lease.release()


def _error(code: str, message: str) -> dict[str, Any]:
    return {"error": {"message": message, "type": "server_error", "code": code}}


async def _json(
    send: Send, status: int, payload: dict[str, Any], extra: list[tuple[bytes, bytes]] | None = None
) -> None:
    headers = [(b"content-type", b"application/json"), *(extra or [])]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": json.dumps(payload).encode()})


def _env_number(name: str, default: Any, cast: Callable[[str], Any] = float) -> Any:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return cast(raw)
    except ValueError:
        raise ValueError(f"{name} must be a number") from None


def local_upstream(url: str) -> str:
    if any(ord(char) <= 32 or ord(char) == 127 for char in url):
        raise ValueError("Upstream cannot contain whitespace or control characters")
    try:
        parts = urlsplit(url)
        port = parts.port
        local = parts.hostname == "localhost" or ip_address(parts.hostname or "").is_loopback
    except ValueError:
        raise ValueError("Upstream requires a loopback endpoint") from None
    if not local or parts.scheme not in {"http", "https"}:
        raise ValueError("Upstream must stay on host loopback")
    if any((parts.username, parts.password, parts.query, parts.fragment)):
        raise ValueError("Upstream cannot contain credentials, query or fragment")
    if parts.path.rstrip("/") != "/v1" or port == 0:
        raise ValueError("Upstream requires a valid /v1 endpoint")
    return url.rstrip("/")


def upstream_auth_hook(upstream: str, token: str) -> Callable[[Any], Awaitable[None]]:
    """httpx request hook: `Authorization: Bearer <token>` on requests to the upstream origin only.

    Headroom drops the client's Authorization header (and ignores OPENAI_API_KEY for HTTP), so a
    llama-server started with LLAMA_API_KEY would reject it. Ollama ignores the header."""
    parts = urlsplit(upstream)
    origin = (parts.scheme, parts.hostname, parts.port)
    value = f"Bearer {token}"

    async def add_auth(request: Any) -> None:
        url = request.url
        if (url.scheme, url.host, url.port) == origin:
            request.headers["Authorization"] = value

    return add_auth


def install_upstream_auth(upstream: str, token: str) -> None:
    """Attach upstream_auth_hook to every httpx.AsyncClient Headroom creates (pinned headroom-ai 0.41.0)."""
    httpx = import_module("httpx")
    hook = upstream_auth_hook(upstream, token)
    original = httpx.AsyncClient.__init__

    def init(self: Any, *args: Any, **kwargs: Any) -> None:
        hooks = dict(kwargs.pop("event_hooks", None) or {})
        hooks["request"] = [*hooks.get("request", []), hook]
        original(self, *args, event_hooks=hooks, **kwargs)

    httpx.AsyncClient.__init__ = init


def listeners(env: "os._Environ[str] | dict[str, str]") -> list[tuple[str, int, dict[str, str]]]:
    """Plain HTTP on all interfaces by default. With HEADROOM_TLS_CERT + HEADROOM_TLS_KEY: HTTPS for
    the LAN on TLS_PORT and plain HTTP on loopback only (local tools, Docker Desktop)."""
    cert = env.get("HEADROOM_TLS_CERT", "").strip()
    key = env.get("HEADROOM_TLS_KEY", "").strip()
    if not cert and not key:
        return [(HOST, HTTP_PORT, {})]
    if not (cert and key):
        raise ValueError("Set both HEADROOM_TLS_CERT and HEADROOM_TLS_KEY, or neither")
    try:
        ssl.create_default_context(ssl.Purpose.CLIENT_AUTH).load_cert_chain(cert, key)
    except (OSError, ssl.SSLError):
        raise ValueError("HEADROOM_TLS_CERT/HEADROOM_TLS_KEY cannot be loaded") from None
    return [(LOOPBACK, HTTP_PORT, {}), (HOST, TLS_PORT, {"ssl_certfile": cert, "ssl_keyfile": key})]


async def serve_all(servers: list[Any]) -> None:
    """Run uvicorn servers together; when one stops (signal, error), stop the rest."""
    tasks = [asyncio.create_task(server.serve()) for server in servers]
    done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    for server in servers:
        server.should_exit = True
    await asyncio.gather(*pending, return_exceptions=True)
    for task in done:
        task.result()


def create_app() -> StrictProxyAuth:
    token = validate_token(os.environ.get("HEADROOM_PROXY_TOKEN", ""))  # secret-scan: allow - runtime environment
    os.environ["OPENAI_TARGET_API_URL"] = local_upstream(
        os.environ.get("OPENAI_TARGET_API_URL", "http://127.0.0.1:8090/v1")
    )
    install_upstream_auth(os.environ["OPENAI_TARGET_API_URL"], token)
    os.environ["HEADROOM_HOST"] = HOST
    os.environ["HEADROOM_PORT"] = str(HTTP_PORT)
    os.environ.setdefault("HEADROOM_OFFLINE", "1")
    os.environ.setdefault("DO_NOT_TRACK", "1")
    headroom = import_module("headroom.proxy.server").create_app_from_env()
    gate = AdmissionQueue(
        headroom,
        slots=_env_number("HEADROOM_QUEUE_SLOTS", 1, int),  # keep equal to llama-server -np
        max_depth=_env_number("HEADROOM_QUEUE_DEPTH", 5, int),
        per_client=_env_number("HEADROOM_QUEUE_PER_CLIENT", 2, int),
        max_wait=_env_number("HEADROOM_QUEUE_MAX_WAIT_S", 150.0),
        max_body=int(_env_number("HEADROOM_QUEUE_MAX_BODY_MIB", 8.0) * 1024 * 1024),
    )
    return StrictProxyAuth(
        gate,
        token,
        max_failures=_env_number("HEADROOM_AUTH_MAX_FAILURES", 10, int),
        window=_env_number("HEADROOM_AUTH_WINDOW_S", 60.0),
    )


def main() -> int:
    try:
        binds = listeners(os.environ)
        app = create_app()
        uvicorn = import_module("uvicorn")
        servers = [
            uvicorn.Server(
                uvicorn.Config(
                    app,
                    host=host,
                    port=port,
                    workers=1,
                    proxy_headers=False,
                    access_log=False,
                    log_level="warning",
                    **tls,
                )
            )
            for host, port, tls in binds
        ]
        asyncio.run(serve_all(servers))
    except KeyboardInterrupt:
        return 0
    except ValueError as error:  # settings errors carry no secret values
        print(f"Headroom startup failed: {error}", flush=True)
        return 1
    except Exception:
        print("Headroom startup failed; check runtime settings and installed dependencies", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
