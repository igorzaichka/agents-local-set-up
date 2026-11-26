"""Guard original input, optionally RTK-rewrite, then guard the rewritten input."""

import json
import shutil
import subprocess
import sys
from pathlib import Path


def check(payload):
    result = subprocess.run(
        [sys.executable, str(Path(__file__).with_name("guard.py")), "pre"],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        timeout=8,
    )
    if result.returncode:
        print(result.stderr or "Guard unavailable; tool blocked.", file=sys.stderr)
        return False
    return True


def main():
    payload = json.load(sys.stdin)
    if not check(payload):
        return 2
    tool_input = payload.get("tool_input", {})
    command = tool_input.get("command") or tool_input.get("cmd")
    executable = shutil.which("rtk")
    if executable and command and payload.get("tool_name") in ("Bash", "exec_command", "shell_command"):
        result = subprocess.run([executable, "rewrite", command], capture_output=True, text=True, timeout=3)
        rewritten = result.stdout.strip()
        if result.returncode == 2:
            print("RTK policy denied command.", file=sys.stderr)
            return 2
        # rc3 means RTK found no allow rule. Leave the original command for
        # normal host approval; native hooks do not support an ask rewrite.
        if result.returncode == 0 and rewritten and rewritten != command:
            updated = {**tool_input, "command": rewritten}
            if "cmd" in updated:
                updated["cmd"] = rewritten
            if not check({**payload, "tool_input": updated}):
                return 2
            print(
                json.dumps(
                    {
                        "hookSpecificOutput": {
                            "hookEventName": "PreToolUse",
                            "permissionDecision": "allow",
                            "updatedInput": updated,
                        }
                    }
                )
            )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        print("Guard/RTK adapter failed; tool blocked.", file=sys.stderr)
        sys.exit(2)
