"""Local aggregate usage from Codex JSONL exports; never emit transcript content.

SQLite-only sessions are not covered. Output is usage, not a billing estimate.
"""

from __future__ import annotations

import argparse
import contextlib
import json
from datetime import datetime
from pathlib import Path

FIELDS = (
    "input_tokens",
    "cached_input_tokens",
    "cache_write_input_tokens",
    "output_tokens",
    "reasoning_output_tokens",
    "total_tokens",
)


def usage(value):
    return {key: max(0, value.get(key, 0)) if isinstance(value.get(key, 0), int) else 0 for key in FIELDS}


def session_metrics(path):
    cumulative = dict.fromkeys(FIELDS, 0)
    responses = {}
    turns = set()
    times = []
    models = set()
    malformed = 0
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            try:
                row = json.loads(line)
                payload = row.get("payload", {})
                if not isinstance(payload, dict):
                    continue
                stamp = row.get("timestamp")
                if stamp:
                    with contextlib.suppress(ValueError, TypeError, AttributeError):
                        times.append(datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp())
                if row.get("type") == "turn_context":
                    if payload.get("turn_id"):
                        turns.add(payload["turn_id"])
                    if isinstance(payload.get("model"), str):
                        models.add(payload["model"])
                if row.get("type") == "token_usage_record":
                    if isinstance(payload.get("thread_token_usage"), dict):
                        snapshot = usage(payload["thread_token_usage"])
                        cumulative = {key: max(cumulative[key], snapshot[key]) for key in FIELDS}
                    if payload.get("response_id") and isinstance(payload.get("usage"), dict):
                        responses[payload["response_id"]] = usage(payload["usage"])
                elif row.get("type") == "event_msg" and payload.get("type") == "token_count":
                    info = payload.get("info") or {}
                    if isinstance(info, dict) and isinstance(info.get("total_token_usage"), dict):
                        snapshot = usage(info["total_token_usage"])
                        cumulative = {key: max(cumulative[key], snapshot[key]) for key in FIELDS}
            except (ValueError, AttributeError):
                malformed += 1
    # Prefer the cumulative snapshot; response records are a fallback, never additive.
    if not any(cumulative.values()):
        cumulative = {key: sum(value[key] for value in responses.values()) for key in FIELDS}
    return {
        **cumulative,
        "turns": len(turns),
        "models": sorted(models),
        "elapsed_seconds": round(max(times) - min(times), 3) if times else 0,
        "malformed_lines": malformed,
    }


def collect(root):
    paths = [root] if root.is_file() else sorted(root.rglob("*.jsonl"))
    sessions = [session_metrics(path) for path in paths]
    result = {
        key: sum(row[key] for row in sessions) for key in (*FIELDS, "turns", "elapsed_seconds", "malformed_lines")
    }
    result["sessions"] = len(sessions)
    result["models"] = sorted({model for row in sessions for model in row["models"]})
    result["cache_hit_percent"] = (
        round(100 * result["cached_input_tokens"] / result["input_tokens"], 2) if result["input_tokens"] else 0
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", type=Path, default=Path.home() / ".codex" / "sessions")
    args = parser.parse_args()
    if not args.path.exists():
        parser.error("JSONL input does not exist; SQLite sessions require an export")
    print(json.dumps(collect(args.path), indent=2))


if __name__ == "__main__":
    main()
