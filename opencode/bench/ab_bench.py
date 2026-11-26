"""A/B benchmark for local coding models: speed (prefill/gen tok/s) + OpenCode task pass rate.

Stdlib only. Run on the model host; models must already be pulled/created.

    python opencode/bench/ab_bench.py speed qwen3-coder-fast qwen3.6:35b-a3b
    python opencode/bench/ab_bench.py speed --llamacpp http://127.0.0.1:8080 qwen3-coder-30b
    python opencode/bench/ab_bench.py tasks ollama/qwen3-coder-fast ollama/qwen3.6:35b-a3b
    python opencode/bench/ab_bench.py tasks --tasks my-tasks.json headroom-ollama/qwen3-coder-fast

speed: one warm-up (load) + N measured requests with a ~CTX-token prompt (default 20000,
        roughly OpenCode's system prompt + tools + a few file reads). Ollama: /api/chat timings;
        llama-server: /completion `timings`. Reports prefill tok/s, gen tok/s, wall s.
tasks: per task, a scratch git repo (built-in task, or `git worktree add` of `repo@base`
        from a tasks JSON), `opencode run --auto -m <model> --dir <repo> "<prompt>"`, then the
        task's check command; pass = exit 0. Reports pass count + wall time per model.
Results: printed table + JSON in opencode/bench/results/<date>-<mode>.json.
Fair A/B: same OLLAMA_* env, one model loaded at a time (OLLAMA_MAX_LOADED_MODELS=1),
nothing else heavy running. Run each mode twice; trust only consistent gaps.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"

CODE_BLOCK = '''def handler_{i}(request, store, clock):
    """Validate request {i}, apply quota, persist."""
    if request is None or request.get("amount", 0) <= 0:
        return {{"ok": False, "reason": "invalid"}}
    used = store.get(("quota", request["user"], clock().date()), 0)
    if used + request["amount"] > 100:
        return {{"ok": False, "reason": "quota"}}
    store[("quota", request["user"], clock().date())] = used + request["amount"]
    return {{"ok": True, "balance": used + request["amount"]}}

'''

BUILTIN_TASKS = [
    {
        "id": "fix-off-by-one",
        "files": {
            "quota.py": 'LIMIT = 100\n\ndef can_add(used, amount):\n    """True if adding amount keeps the daily total within LIMIT (inclusive)."""\n    return used + amount < LIMIT\n',  # noqa: E501
            "test_quota.py": "import unittest\nfrom quota import can_add, LIMIT\n\nclass T(unittest.TestCase):\n    def test_below(self): self.assertTrue(can_add(98, 1))\n    def test_at_limit(self): self.assertTrue(can_add(99, 1))\n    def test_over(self): self.assertFalse(can_add(100, 1))\n\nif __name__ == '__main__': unittest.main()\n",  # noqa: E501
        },
        "prompt": "Tests in test_quota.py fail. Fix the bug in quota.py so all tests pass. Do not edit the tests. Run `python -m unittest` to verify.",  # noqa: E501
        "check": "python -m unittest -q",
    },
    {
        "id": "add-feature-with-limits",
        "files": {
            "wallet.py": "class Wallet:\n    def __init__(self):\n        self.balance = 0\n\n    def add(self, amount):\n        if amount <= 0:\n            return False\n        self.balance += amount\n        return True\n",  # noqa: E501
            "test_wallet.py": "import unittest\nfrom wallet import Wallet\n\nclass T(unittest.TestCase):\n    def setUp(self):\n        self.w = Wallet(); self.w.add(5)\n    def test_spend_ok(self): self.assertTrue(self.w.try_spend(5)); self.assertEqual(self.w.balance, 0)\n    def test_spend_insufficient(self): self.assertFalse(self.w.try_spend(6)); self.assertEqual(self.w.balance, 5)\n    def test_spend_non_positive(self):\n        for a in (0, -1): self.assertFalse(self.w.try_spend(a))\n        self.assertEqual(self.w.balance, 5)\n\nif __name__ == '__main__': unittest.main()\n",  # noqa: E501
        },
        "prompt": "Add Wallet.try_spend(amount) in wallet.py: returns True and subtracts when 0 < amount <= balance; otherwise returns False and leaves balance unchanged. Do not edit the tests. Run `python -m unittest` to verify.",  # noqa: E501
        "check": "python -m unittest -q",
    },
    {
        "id": "multi-file-refactor",
        "files": {
            "prices.py": "def total(items):\n    return sum(i['price'] * i['qty'] for i in items)\n",
            "report.py": "from prices import total\n\ndef line(items):\n    return f'Total: {total(items)}'\n",
            "test_report.py": "import unittest\nfrom report import line\nfrom prices import total\n\nclass T(unittest.TestCase):\n    def test_discount(self): self.assertEqual(total([{'price': 10, 'qty': 2}], discount=0.5), 10)\n    def test_default(self): self.assertEqual(total([{'price': 10, 'qty': 2}]), 20)\n    def test_line(self): self.assertEqual(line([{'price': 10, 'qty': 2}], discount=0.5), 'Total: 10.0')\n\nif __name__ == '__main__': unittest.main()\n",  # noqa: E501
        },
        "prompt": "Add an optional `discount` (fraction, default 0) to prices.total and pass it through report.line, so test_report.py passes. Do not edit the tests. Run `python -m unittest` to verify.",  # noqa: E501
        "check": "python -m unittest -q",
    },
]


def post(url: str, body: dict, timeout: int = 1800) -> dict:
    headers = {"Content-Type": "application/json"}
    key = os.environ.get("LLAMA_API_KEY") or os.environ.get("HEADROOM_PROXY_TOKEN")  # llama-server --api-key
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:  # nosec B310 -- local llama.cpp URL from bench config
        return json.loads(r.read())


def long_prompt(tokens: int) -> str:
    blocks, i = [], 0
    while len("".join(blocks)) < tokens * 4:  # ~4 chars/token for code
        blocks.append(CODE_BLOCK.format(i=i))
        i += 1
    return "".join(blocks) + "\nIn one sentence: which handler numbers differ from the others?"


def speed_ollama(model: str, ctx: int, runs: int, host: str) -> dict:
    prompt = long_prompt(ctx)
    opts = {"num_ctx": 49152, "num_predict": 256, "temperature": 0}
    post(
        f"{host}/api/chat",
        {"model": model, "messages": [{"role": "user", "content": "hi"}], "stream": False, "options": opts},
    )
    rows = []
    for n in range(runs):
        # vary the head so the prompt cache cannot skip prefill
        msgs = [{"role": "user", "content": f"run {n} {time.time()}\n" + prompt}]
        t0 = time.time()
        r = post(f"{host}/api/chat", {"model": model, "messages": msgs, "stream": False, "options": opts})
        rows.append(
            {
                "prompt_tokens": r.get("prompt_eval_count", 0),
                "prefill_tps": r.get("prompt_eval_count", 0) / max(r.get("prompt_eval_duration", 1) / 1e9, 1e-9),
                "gen_tps": r.get("eval_count", 0) / max(r.get("eval_duration", 1) / 1e9, 1e-9),
                "wall_s": time.time() - t0,
            }
        )
    return summarize_speed(model, rows)


def speed_llamacpp(model: str, ctx: int, runs: int, url: str) -> dict:
    prompt = long_prompt(ctx)
    post(f"{url}/completion", {"prompt": "hi", "n_predict": 8})
    rows = []
    for n in range(runs):
        t0 = time.time()
        r = post(
            f"{url}/completion",
            {"prompt": f"run {n} {time.time()}\n" + prompt, "n_predict": 256, "temperature": 0, "cache_prompt": False},
        )
        t = r.get("timings", {})
        rows.append(
            {
                "prompt_tokens": t.get("prompt_n", 0),
                "prefill_tps": t.get("prompt_per_second", 0.0),
                "gen_tps": t.get("predicted_per_second", 0.0),
                "wall_s": time.time() - t0,
            }
        )
    return summarize_speed(model, rows)


def summarize_speed(model: str, rows: list[dict]) -> dict:
    avg = lambda k: round(sum(r[k] for r in rows) / len(rows), 1)  # noqa: E731
    return {
        "model": model,
        "runs": len(rows),
        "prompt_tokens": rows[0]["prompt_tokens"],
        "prefill_tps": avg("prefill_tps"),
        "gen_tps": avg("gen_tps"),
        "wall_s": avg("wall_s"),
    }


def make_builtin_repo(task: dict) -> Path:
    d = Path(tempfile.mkdtemp(prefix=f"bench-{task['id']}-"))
    for name, text in task["files"].items():
        (d / name).write_text(text, encoding="utf-8")
    for cmd in (
        ["git", "init", "-q"],
        ["git", "add", "-A"],
        ["git", "-c", "user.email=bench@example.com", "-c", "user.name=bench", "commit", "-qm", "base"],
    ):
        subprocess.run(cmd, cwd=d, check=True, capture_output=True)
    return d


def make_worktree(task: dict) -> Path:
    d = Path(tempfile.mkdtemp(prefix=f"bench-{task['id']}-"))
    d.rmdir()
    subprocess.run(
        ["git", "-C", task["repo"], "worktree", "add", "--detach", str(d), task.get("base", "HEAD")],
        check=True,
        capture_output=True,
    )
    return d


def cleanup(task: dict, d: Path) -> None:
    if "repo" in task:
        subprocess.run(["git", "-C", task["repo"], "worktree", "remove", "--force", str(d)], capture_output=True)

    def force(func, path, _exc):  # git object files are read-only on Windows
        os.chmod(path, 0o700)
        func(path)

    shutil.rmtree(d, onexc=force) if sys.version_info >= (3, 12) else shutil.rmtree(d, onerror=force)


def run_tasks(models: list[str], tasks: list[dict], timeout: int) -> list[dict]:
    exe = shutil.which("opencode") or "opencode"
    out = []
    for model in models:
        # warm-up: loads the model and lets OpenCode finish any one-time plugin/dependency setup
        warm = Path(tempfile.mkdtemp(prefix="bench-warmup-"))
        subprocess.run(
            [exe, "run", "-m", model, "--dir", str(warm), "Reply with the single word ok."],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        shutil.rmtree(warm, ignore_errors=True)
        for task in tasks:
            d = make_worktree(task) if "repo" in task else make_builtin_repo(task)
            t0 = time.time()
            try:
                subprocess.run(
                    [exe, "run", "--auto", "-m", model, "--dir", str(d), task["prompt"]],
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                )
                status = "done"
            except subprocess.TimeoutExpired:
                status = "timeout"
            agent_s = round(time.time() - t0, 1)
            chk = subprocess.run(  # nosec B602 -- check commands are hardcoded TASKS fixtures
                task["check"], shell=True, cwd=d, capture_output=True, text=True
            )
            passed = status == "done" and chk.returncode == 0
            out.append({"model": model, "task": task["id"], "pass": passed, "status": status, "agent_s": agent_s})
            print(f"{model:45} {task['id']:28} {'PASS' if passed else 'FAIL'} {status:8} {agent_s:7}s", flush=True)
            cleanup(task, d)
    return out


def save(mode: str, data: object) -> Path:
    RESULTS.mkdir(exist_ok=True)
    p = RESULTS / f"{date.today().isoformat()}-{mode}.json"
    p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return p


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    s = sub.add_parser("speed")
    s.add_argument("models", nargs="+")
    s.add_argument("--ctx", type=int, default=20000, help="approx prompt tokens")
    s.add_argument("--runs", type=int, default=2)
    s.add_argument("--host", default=os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434"))
    s.add_argument("--llamacpp", metavar="URL", help="llama-server base URL instead of Ollama")
    t = sub.add_parser("tasks")
    t.add_argument("models", nargs="+", help="OpenCode provider/model ids")
    t.add_argument("--tasks", help="JSON list of {id, repo, base, prompt, check}; default: built-in tasks")
    t.add_argument("--timeout", type=int, default=1800)
    a = ap.parse_args(argv)

    if a.mode == "speed":
        res = []
        for m in a.models:
            r = speed_llamacpp(m, a.ctx, a.runs, a.llamacpp) if a.llamacpp else speed_ollama(m, a.ctx, a.runs, a.host)
            res.append(r)
            print(
                f"{r['model']:40} prompt {r['prompt_tokens']:6} tok | prefill {r['prefill_tps']:7} tok/s"
                f" | gen {r['gen_tps']:6} tok/s | {r['wall_s']:6} s",
                flush=True,
            )
        print("saved", save("speed", res))
        return 0

    tasks = json.loads(Path(a.tasks).read_text(encoding="utf-8")) if a.tasks else BUILTIN_TASKS
    res = run_tasks(a.models, tasks, a.timeout)
    for m in a.models:
        rs = [r for r in res if r["model"] == m]
        print(f"{m:45} {sum(r['pass'] for r in rs)}/{len(rs)} pass, {round(sum(r['agent_s'] for r in rs))} s total")
    print("saved", save("tasks", res))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
