"""Build the throwaway eval repo for one task: templates/factory + slots filled for a tiny Python library.

Usage: python3 factory-eval/prepare.py <this-repo> <target-dir> [task-name] [template-repo]
task-name defaults to slugify. template-repo is the tree to take templates/factory, claude/guard and claude/security
from (default: this-repo); eval.sh --template-ref points it at another revision. A template whose slots differ from the
ones below is refused.

Runs inside the eval container (see factory-eval/README.md). Copies the factory template, removes the
optional parts the eval does not use (OpenCode/Codex exports, quality-gate tooling), fills the slots for a
stdlib-unittest + ruff project, adds factory-eval/project/ and the task's starting files
(factory-eval/tasks/<name>/files/), installs the repo guard (claude/guard + claude/security -> tools/),
commits, and creates the task's Backlog entry from tasks/<name>/task.json.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT = "slugkit"
PREFIX = "DEMO"

# Optional template parts removed per templates/factory/README.md (Instantiate step 2).
REMOVE = [
    "tools/export-opencode.py",
    "tools/opencode-guard.js.tmpl",
    "tools/opencode",
    "tools/opencode-eval-summary.py",
    "tools/export-codex.py",
    "tools/codex",
    ".claude/agents/opencode-eval.md",
    "README.md",
]

# Exact slot text -> value. Anything left after this becomes "n/a (demo)".
SLOTS = {
    "<SLOT:project>": PROJECT,
    "<SLOT:task-prefix>": PREFIX,
    "<SLOT:task-prefix-regex, e.g. PRJ-\\d+>": "DEMO-\\d+",
    "<SLOT:source-globs>": "src/**/*.py",
    "<SLOT:test-globs>": "tests/**/*.py",
    "<SLOT:verify-steps>": "format build test limits",
    "<SLOT:full-steps>": "all",  # this slot and the next: only in templates before 2026-12-23 (--template-ref)
    "<SLOT:all-test-steps>": "test",
    "<SLOT:suite-step>": "tools/verify.sh test",
    "<SLOT:domain-skills>": "none (stdlib-only library)",
    "<SLOT:compiler-silencing>": "# noqa, # type: ignore",
    "<SLOT:clock-abstraction>": "pass a `now: Callable[[], datetime]` parameter",
    "<SLOT:core-module>": "src/slugkit/",
    "<SLOT:external-deps>": "none",
    "<SLOT:path>": "tests/",
    "<SLOT:framework>": "unittest",
    "<SLOT:step>": "test",
    "<SLOT:factory-template-path>": "templates/factory of agents-local-set-up",
    "<SLOT:yyyy-mm-dd hh:mm>": "2026-11-26 00:00",
}

VERIFY = {
    "<SLOT:limits-source dirs, e.g. src tests>": "src tests",
    "<SLOT:step-list, e.g. build | test>": "format | build | test",
    "<SLOT:paths, e.g. src tests .editorconfig>": "src tests pyproject.toml",
    "<SLOT:error-line-regex, e.g. error|FAILED|Traceback>": "error|Error|FAIL|Traceback|would reformat",
    "<SLOT:format-check-cmd>": "ruff format --check src tests",
    "<SLOT:build-cmd>": "ruff check src tests",
    "<SLOT:test-cmd>": "env PYTHONPATH=src python3 -m unittest discover -s tests -t . -v",
    "<SLOT:test-summary-regex>": "^Ran [0-9]+ tests",
    "<SLOT:source-and-test-path-regex>": "^(src|tests)/.*\\.py$",
    # No quality tooling in the demo: crap/dry/mutate stay callable but report SKIP.
    "<SLOT:crap-cmd, e.g. python3 tools/quality/gate.py crap>": 'echo "SKIP crap: no quality tooling in demo"',
    "<SLOT:dry-cmd, e.g. python3 tools/quality/gate.py dry>": 'echo "SKIP dry: no quality tooling in demo"',
    "<SLOT:mutate-cmd -- e.g. mutator on changed server files>": 'echo "SKIP mutate: no quality tooling in demo"',
    'ALL_STEPS="format build test security limits crap dry"': 'ALL_STEPS="format build test limits"',
    "{ pre-commit run --all-files; }": "{ python3 tools/security/scan_secrets.py; }",
}

LEFTOVER_RE = re.compile(r"<SLOT:[^>]*>")


def run(*cmd: str, cwd: Path) -> None:
    subprocess.run(cmd, cwd=cwd, check=True, stdout=subprocess.DEVNULL)


def fill(path: Path, mapping: dict[str, str], leftovers: bool) -> None:
    text = path.read_text(encoding="utf-8")
    for k, v in mapping.items():
        text = text.replace(k, v)
    if leftovers:
        text = LEFTOVER_RE.sub("n/a (demo)", text)
    path.write_text(text, encoding="utf-8", newline="\n")


def fill_functional(dst: Path) -> list[str]:
    """Fill the files that run; every slot must be filled explicitly (no generic fallback). Returns what did not fit."""
    verify, config = dst / "tools" / "verify.sh", dst / "backlog" / "config.yml"
    lim = dst / "tools" / "quality" / "limits_check.py"
    text = verify.read_text(encoding="utf-8")
    problems = [f"{verify.name} has no text: {k}" for k in VERIFY if k not in text]
    fill(verify, VERIFY, leftovers=False)
    fill(config, SLOTS, leftovers=False)
    fill(lim, {"# <SLOT:limits-source -- source globs and extensions holding limit constants>": "# demo: src/"}, False)
    for p in (verify, config, lim):
        code = [ln for ln in p.read_text(encoding="utf-8").splitlines() if "<SLOT:" in ln]
        problems += [f"{p.name} has an unfilled slot: {ln}" for ln in code if not ln.lstrip().startswith("#")]
    return problems


def main(src: Path, dst: Path, task_name: str, tpl_repo: Path | None = None) -> int:
    tpl_repo = tpl_repo or src
    tpl = tpl_repo / "templates" / "factory"
    task_dir = src / "factory-eval" / "tasks" / task_name
    task = json.loads((task_dir / "task.json").read_text(encoding="utf-8"))
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(tpl, dst, ignore=shutil.ignore_patterns("__pycache__"))
    for rel in REMOVE:
        p = dst / rel
        shutil.rmtree(p) if p.is_dir() else p.unlink(missing_ok=True)
    shutil.copytree(
        src / "factory-eval" / "project",
        dst,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", ".ruff_cache"),
    )
    if (task_dir / "files").is_dir():  # task starting state: existing code the task builds on or fixes
        shutil.copytree(task_dir / "files", dst, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(tpl_repo / "claude" / "guard", dst / "tools" / "guard")
    shutil.copytree(tpl_repo / "claude" / "security", dst / "tools" / "security")

    if problems := fill_functional(dst):
        print("prepare.py does not fit this template (update SLOTS/VERIFY):\n" + "\n".join(problems), file=sys.stderr)
        return 1
    # Prose (agents, skills, templates, docs, comments): known slots filled, the rest -> "n/a (demo)".
    # tools/sandbox/Dockerfile keeps its toolchain slot: sandbox-eval.sh fills it the way a user would.
    keep = dst / "tools" / "sandbox" / "Dockerfile"
    for p in dst.rglob("*"):
        if p != keep and p.is_file() and ".git" not in p.parts and "<SLOT:" in p.read_text("utf-8", "ignore"):
            fill(p, SLOTS, leftovers=True)

    run("git", "init", "-q", "-b", "main", cwd=dst)
    run("git", "add", "-A", cwd=dst)
    run("git", "commit", "-qm", "chore: slugkit skeleton + dark factory", cwd=dst)
    args = ["backlog", "task", "create", task["title"], "-d", task["description"]]
    args += ["--priority", task.get("priority", "medium")]
    for ac in task["ac"]:
        args += ["--ac", ac]
    run(*args, cwd=dst)
    run("git", "add", "-A", cwd=dst)
    run("git", "commit", "-qm", f"backlog: add {task_name} task", cwd=dst)
    return 0


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4, 5):
        sys.exit(__doc__)
    name = sys.argv[3] if len(sys.argv) > 3 else "slugify"
    template_repo = Path(sys.argv[4]).resolve() if len(sys.argv) > 4 else None
    sys.exit(main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), name, template_repo))
