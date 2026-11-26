"""Run a factory stage in a fresh CLI session with enforced sandbox/time limits."""

import argparse
import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tomllib
from pathlib import Path

STAGES = ("intake", "dev", "qa", "review")
MAX_PROMPT_CHARS = 12000


def default_branches(worktree):
    """Resolve local default hints without fetching or contacting a remote."""
    result = {"main", "master"}
    configured = subprocess.run(
        ["git", "-C", str(worktree), "config", "--get", "init.defaultBranch"],
        capture_output=True,
        text=True,
        check=False,
    )
    if configured.returncode == 0 and configured.stdout.strip():
        result.add(configured.stdout.strip())
    remotes = subprocess.check_output(["git", "-C", str(worktree), "remote"], text=True).splitlines()
    for remote in remotes:
        head = subprocess.run(
            ["git", "-C", str(worktree), "symbolic-ref", "--quiet", "refs/remotes/" + remote + "/HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        prefix = "refs/remotes/" + remote + "/"
        if head.returncode == 0 and head.stdout.strip().startswith(prefix):
            result.add(head.stdout.strip()[len(prefix) :])
    return result


def command(stage, worktree, output, large=False):
    branch = subprocess.check_output(["git", "-C", str(worktree), "branch", "--show-current"], text=True).strip()
    if not branch or branch in default_branches(worktree):
        raise ValueError("E004: stage requires an existing non-default-branch worktree")
    artifacts = (worktree / ".speckit").resolve()
    if not artifacts.is_relative_to(worktree.resolve()) or not output.resolve().is_relative_to(artifacts):
        raise ValueError("E004: output must be inside the worktree .speckit directory")
    role = tomllib.loads((worktree / ".codex" / "agents" / (stage + ".toml")).read_text(encoding="utf-8"))
    model = "gpt-6-astra" if large and stage == "review" else role["model"]
    effort = "medium" if large and stage == "review" else role["model_reasoning_effort"]
    policy = ["-c", 'approval_policy="never"'] if stage in ("intake", "review") else []
    instructions = role["developer_instructions"]
    if stage in ("intake", "review"):
        instructions += (
            "\nThis CLI session is read-only: return artifact contents in the final response "
            "instead of writing files. The orchestrator persists them."
        )
    return [
        shutil.which("codex") or "codex",
        "-C",
        str(worktree),
        "-m",
        model,
        "-c",
        "model_reasoning_effort=" + json.dumps(effort),
        "-c",
        "developer_instructions=" + json.dumps(instructions, ensure_ascii=False),
        *policy,
        "exec",
        "-s",
        "read-only" if stage in ("intake", "review") else "workspace-write",
        "--output-last-message",
        str(output),
        "-",
    ]


def stop_tree(process, stream):
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], stdout=stream, stderr=stream, check=False)
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=STAGES)
    parser.add_argument("--worktree", type=Path, required=True)
    parser.add_argument("--prompt-file", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--large", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.timeout <= 7200:
        parser.error("timeout must be 1..7200 seconds")
    prompt = args.prompt_file.read_text(encoding="utf-8-sig")
    if len(prompt) > MAX_PROMPT_CHARS:
        parser.error(
            f"E004: prompt exceeds {MAX_PROMPT_CHARS} characters; use a narrow task capsule "
            "with artifact paths instead of transcript/log contents"
        )
    worktree, output = args.worktree.resolve(), args.output.resolve()
    argv = command(args.stage, worktree, output, args.large)
    output.parent.mkdir(parents=True, exist_ok=True)
    prompt = (
        f"Read .agents/skills/codex-pipeline-stage/SKILL.md. Stage {args.stage}. Work in existing worktree {worktree}; "
        "never create a worktree, commit, merge or push. Return artifacts/verdict and exact verify evidence. "
        "Intake/review are read-only: return artifact contents in final response for orchestrator to persist.\n"
        + prompt
    )
    env = {**os.environ, "CODEX_FACTORY_STAGE": "factory_" + args.stage}
    log = output.with_suffix(output.suffix + ".run.log")
    with log.open("w", encoding="utf-8") as stream:
        process = subprocess.Popen(
            argv,
            stdin=subprocess.PIPE,
            stdout=stream,
            stderr=stream,
            text=True,
            encoding="utf-8",
            env=env,
            start_new_session=os.name != "nt",
        )
        try:
            process.communicate(prompt, timeout=args.timeout)
        except subprocess.TimeoutExpired:
            # Kill descendants as well: a lingering model process must not keep editing.
            stop_tree(process, stream)
            print("[E003] stage timed out; inspect saved run log and worktree before resume")
            return 124
    print(f"{args.stage}: exit {process.returncode}; report {output.name}; log {log.name}")
    return process.returncode


if __name__ == "__main__":
    sys.exit(main())
