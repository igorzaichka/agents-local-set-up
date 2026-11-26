"""Claude Code status line:
model | ctx % | cache | +lines/-lines | duration | 5h/7d limits left (reset).

Reads the status-line JSON on stdin. Stdlib only.
"""

import json
import sys
from datetime import datetime

try:
    d = json.load(sys.stdin)
except ValueError:
    sys.exit(0)

RED, YEL, RST = "\033[31m", "\033[33m", "\033[0m"


def color_left(left, text):
    """Red when <20% left, yellow when <40% left."""
    if left < 20:
        return f"{RED}{text}{RST}"
    if left < 40:
        return f"{YEL}{text}{RST}"
    return text


parts = [(d.get("model") or {}).get("display_name", "?")]

ctx = (d.get("context_window") or {}).get("used_percentage")
if ctx is not None:
    parts.append(color_left(100 - ctx, f"ctx {ctx:.0f}%"))

pc = d.get("prompt_cache") or {}
if "hit_ratio" in pc:
    parts.append(f"cache {pc['hit_ratio'] * 100:.0f}%{'' if pc.get('warm') else ' cold'}")

cost = d.get("cost") or {}
added, removed = cost.get("total_lines_added"), cost.get("total_lines_removed")
if added or removed:
    parts.append(f"+{added or 0}/-{removed or 0}")

ms = cost.get("total_duration_ms")
if ms:
    m = int(ms // 60000)
    parts.append(f"{m // 60}h{m % 60:02d}m" if m >= 60 else f"{m}m")


def _reset(v):
    """resets_at: epoch seconds (or ISO string) -> local 'HH:MM' / 'Ddd HH:MM'."""
    try:
        t = (
            datetime.fromtimestamp(float(v))
            if not isinstance(v, str) or v.replace(".", "").isdigit()
            else datetime.fromisoformat(v.replace("Z", "+00:00")).astimezone()
        )
    except (ValueError, TypeError, OSError):
        return ""
    now = datetime.now(t.tzinfo)
    return t.strftime("%H:%M" if t.date() == now.date() else "%a %H:%M")


rl = d.get("rate_limits") or {}
for key, label in (("five_hour", "5h"), ("seven_day", "7d")):
    w = rl.get(key) or {}
    used = w.get("used_percentage")
    if used is None:
        continue
    left = max(0, 100 - used)
    seg = color_left(left, f"{label} {left:.0f}% left")
    r = _reset(w.get("resets_at")) if w.get("resets_at") is not None else ""
    if r:
        seg += f" (reset {r})"
    parts.append(seg)

print(" | ".join(parts))
