"""Native Codex lifecycle hooks; project commands are explicit argv, never shell text."""

from __future__ import annotations

import fnmatch
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from time import monotonic


def project_root(cwd):
    start = Path(cwd).resolve()
    for path in (start, *start.parents):
        if (path / ".git").exists():
            return path
    return start


def config_for(root):
    path = root / ".codex" / "factory.json"
    if not path.is_file():
        return {}
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("factory.json must contain an object")
    return value


def argv(value):
    if not isinstance(value, list) or not value or any(not isinstance(part, str) or not part for part in value):
        raise ValueError("commands must be nonempty argv arrays")
    return value


def run(command, root, timeout):
    # Keep complete command output local to subprocess; expose only status to hooks.
    return subprocess.run(
        argv(command), cwd=root, shell=False, capture_output=True, timeout=timeout, check=False
    ).returncode


def changed_files(event, root):
    tool = event.get("tool_name")
    value = event.get("tool_input") or {}
    if not isinstance(value, dict):
        return []
    if tool == "apply_patch":
        patch = value.get("command", value.get("input", ""))
        names = re.findall(r"^\*\*\* (?:Add|Update) File: (.+)$|^\*\*\* Move to: (.+)$", patch, re.M)
        paths = [left or right for left, right in names]
    elif tool in ("Write", "Edit"):
        paths = [value["file_path"]] if value.get("file_path") else []
    else:
        return []
    result = []
    for name in paths:
        path = (root / name).resolve()
        if path.is_relative_to(root) and path.is_file() and ".git" not in path.relative_to(root).parts:
            result.append(path)
    return sorted(set(result))


def default_branch(root):
    # Existing local main/master only; never fetch or guess remote state.
    for branch in ("main", "master"):
        if run(["git", "show-ref", "--verify", "--quiet", "refs/heads/" + branch], root, 5) == 0:
            return branch
    return None


def handle(event):
    kind = event.get("hook_event_name")
    if kind not in ("PostToolUse", "Stop", "SubagentStop"):
        return {}
    stage = event.get("agent_type") or os.environ.get("CODEX_FACTORY_STAGE")
    if kind != "PostToolUse" and (event.get("stop_hook_active") or stage not in ("factory_dev", "dev")):
        return {}
    root = project_root(event.get("cwd", os.getcwd()))
    config = config_for(root)
    timeout = min(300, max(1, int(config.get("timeout_seconds", 60))))
    if kind == "PostToolUse":
        failures = 0
        deadline = monotonic() + 300
        for path in changed_files(event, root):
            for formatter in config.get("format", []):
                if fnmatch.fnmatch(path.relative_to(root).as_posix(), formatter["glob"]):
                    command = [part.replace("{file}", str(path)) for part in argv(formatter["command"])]
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        return {
                            "systemMessage": (
                                "Factory formatter batch exceeded its 300s budget; run project format check."
                            )
                        }
                    failures += run(command, root, min(timeout, remaining)) != 0
        return {"systemMessage": "Factory formatter failed; run project format check."} if failures else {}
    command = config.get("verify")
    if not command:
        return {}
    branch = default_branch(root)
    current = subprocess.run(
        ["git", "branch", "--show-current"], cwd=root, capture_output=True, text=True, timeout=5, check=False
    ).stdout.strip()
    if branch and current == branch:
        return {}
    result = run(command, root, timeout)
    if result:
        return {
            "decision": "block",
            "reason": (
                "E002: dev touched verification failed. Run configured verify command, "
                "inspect failures, fix once and record evidence."
            ),
        }
    return {}


def main():
    try:
        event = json.load(sys.stdin)
        output = handle(event)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        # Match Claude factory fail-open lifecycle hooks; guard remains separate.
        output = {"systemMessage": "Factory lifecycle hook failed; run project format/verify checks explicitly."}
    print(json.dumps(output))


if __name__ == "__main__":
    main()
