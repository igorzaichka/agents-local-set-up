"""Merge portable Codex defaults; back up every replaced file. Python 3.11+."""

import argparse
import datetime
import json
import os
import shutil
import tomllib
from pathlib import Path

from tomlkit import dumps


def merge(old, new):
    for key, value in new.items():
        if isinstance(value, dict) and isinstance(old.get(key), dict):
            merge(old[key], value)
        else:
            old[key] = value
    return old


def install(source, target):
    target.mkdir(parents=True, exist_ok=True)
    current = target / "config.toml"
    existing = tomllib.loads(current.read_text(encoding="utf-8-sig")) if current.exists() else {}
    # CLI settings accidentally appended under [windows] still express user intent.
    for key in ("approval_policy", "approvals_reviewer", "sandbox_mode"):
        if key in existing.get("windows", {}):
            existing[key] = existing["windows"].pop(key)
    preserved = {k: existing[k] for k in ("approval_policy", "approvals_reviewer", "sandbox_mode") if k in existing}
    baseline = tomllib.loads((source / "config.toml").read_text(encoding="utf-8"))
    merged = merge(existing, baseline)
    merged.update(preserved)
    merged["notify"] = [s.replace("__CODEX_HOME__", target.as_posix()) for s in merged["notify"]]
    text = dumps(merged)
    tomllib.loads(text)  # Validate before any mutation.
    files = {Path("config.toml"): text.encode("utf-8")}
    for name in ("AGENTS.md", "notify.ps1", "metrics.py"):
        files[Path(name)] = (source / name).read_bytes()
    for pattern in ("*.config.toml", "rules/*.rules", "hooks/*.py"):
        for path in source.glob(pattern):
            files[path.relative_to(source)] = path.read_bytes()
    # One authored guard/scanner source shared with Claude, copied at deployment.
    for folder, names in {
        "guard": ("guard.py", "taxonomy.json"),
        "security": ("scan_secrets.py", "secret-rules.json"),
    }.items():
        for name in names:
            files[Path(folder) / name] = (source.parent / "claude" / folder / name).read_bytes()

    def hook(script, argument="", timeout=10):
        command = 'python "' + (target / "hooks" / script).as_posix() + '"' + (" " + argument if argument else "")
        return {"hooks": [{"type": "command", "command": command, "timeout": timeout}]}

    # Pre: two 8s guard calls + 3s RTK. Only general hooks belong at user scope.
    hooks = {
        "PreToolUse": [hook("pre.py", timeout=30)],
        "PostToolUse": [hook("guard.py", "post")],
        "UserPromptSubmit": [hook("prompt.py")],
    }
    hook_file = target / "hooks.json"
    hook_config = json.loads(hook_file.read_text(encoding="utf-8-sig")) if hook_file.exists() else {}
    # Replace our own hook group while retaining unrelated user hooks.
    for event in sorted(set(hooks) | set(hook_config.get("hooks", {}))):
        previous = hook_config.setdefault("hooks", {}).get(event, [])
        ours = ("/hooks/pre.py", "/hooks/guard.py", "/hooks/prompt.py", "/hooks/lifecycle.py")
        retained = []
        for group in previous:
            handlers = [
                h
                for h in group.get("hooks", [])
                if not any(marker in h.get("command", "").replace("\\", "/") for marker in ours)
            ]
            if handlers:
                retained.append({**group, "hooks": handlers})
        hook_config["hooks"][event] = retained + hooks.get(event, [])
    files[Path("hooks.json")] = (json.dumps(hook_config, indent=2) + "\n").encode("utf-8")
    backup = target / "setup-backups" / datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    for relative, contents in files.items():
        dest = target / relative
        if dest.exists():
            saved = backup / relative
            saved.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dest, saved)
        dest.parent.mkdir(parents=True, exist_ok=True)
        temp = dest.with_name(dest.name + ".setup-tmp")
        temp.write_bytes(contents)
        temp.replace(dest)
    print(f"Installed {len(files)} files; existing approval settings preserved; backup: {backup.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=Path, default=Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")))
    args = parser.parse_args()
    install(Path(__file__).resolve().parent, args.target.resolve())
