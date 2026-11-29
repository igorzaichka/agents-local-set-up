# Profile validation

What has been verified about the VS Code review profile, and what is still open. Checked against VS Code 1.146.0 on Windows 11. Each round was also reviewed independently with Codex CLI (a non-Claude model); it found no blocking issues, and its documentation findings were fixed.

## Verified

- Startup: isolated VS Code instances, one priming launch and three warm starts per variant. Median workbench readiness 819 ms with built-ins only, 837 ms with six extensions, 831 ms with all twelve: no meaningful startup regression ([method and memory cost](PERFORMANCE.md)).
- Memory: single startup-period snapshots, 1515.9 MiB private committed memory with six extensions vs 2493.5 MiB with the full profile; Python's services account for most of the difference. Not physical RAM or steady state.
- Profile: `python vscode/export_profile.py --check` passes; twelve unique extension IDs, no overlap between base and addons. Settings were checked against the installed extension manifests and schemas (Claude Code, PowerShell, GitLens, Python).
- Import format: `settings` and `keybindings` resources are wrapped as VS Code expects (`{"settings": ...}`, `{"platform": 3, "keybindings": ...}`).
- Applying the profile: live settings and keybindings match the sources byte for byte; local-only settings are preserved; take a backup of the user profile first.
- Integrations: Python, Pylance, Python Environments, PowerShell and Claude Code activate in the extension host; Claude's IDE MCP server answers on localhost (connect a session with `/ide`). Python Environments discovers a new workspace `.venv`.
- Terminal: Git Bash is the Windows default. RTK rewriting comes from the [Claude PreToolUse hook](../claude/README.md#settings-summary), not from the profile.
- Shortcuts in a live window: Ctrl+Alt+T toggles focus between editor and terminal, Alt+B shows blame per row, Ctrl+Alt+D opens the current file's Git diff, Ctrl+Shift+V renders the Markdown preview (Mermaid and math included). See [SHORTCUTS.md](SHORTCUTS.md).
- CLI bootstrap ([CLI.md](CLI.md)): `-CheckOnly` and `-WhatIf` pass; tests cover previewing missing tools, exit 1 on missing commands, and preserving existing commands and RTK hooks. WinGet IDs and the pinned RTK OSS archive SHA-256 were verified against package metadata and the official release.
- Repo checks: `python -m unittest discover -s tests` passes with Git Bash first on `PATH` (through the WSL `bash` launcher, worktree tests fail with `E_ACCESSDENIED`); secret scan and Markdown lint pass.

## Choices

- Usability over speed: vscode-icons, default file nesting, Git autofetch, minimap and a 10,000-line terminal history (for inspecting runner output) are kept; they are not performance gains.
- YAML/TOML support stays because runner and agent configs use them; Error Lens stays optional (it repeats diagnostics and crowds GitLens). GitLens AI and paid features are off; diffs include whitespace. Comparison with published profiles: [PROFILE-CHOICES.md](PROFILE-CHOICES.md).

## Open

- UI round trip of **Profiles: Import Profile**; profile import does not install the CLI packages in [CLI.md](CLI.md).
- Fresh-machine WinGet/RTK installation end to end.
- Full CLI runner cycle and worktree file updates.
- Workspace overrides, larger app workspaces, sustained CPU use and steady-state memory. Measure on the same repo, files and windows with **Developer: Startup Performance**, **Developer: Show Running Extensions** and **Help: Open Process Explorer**.

Guidance: [VS Code performance investigation](https://github.com/microsoft/vscode/wiki/Performance-Issues), [layout options](https://code.visualstudio.com/docs/configure/custom-layout).
