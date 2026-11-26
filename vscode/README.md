# Claude Factory profile

VS Code for repo browsing, terminal, Git review, and occasional code reading. Claude factory/backlog runner runs through CLI.

Status: applied locally to Default and Claude Factory with VS Code 1.146.0, Windows. All twelve base extensions are installed; Git Bash is the Windows default and standalone ripgrep is on the saved user PATH. Language-service activation and the Claude IDE server were checked in the running profile. [Startup measurements](PERFORMANCE.md) cover warm startup, extension activation, and process memory snapshots.

## Files

| File | Purpose |
| --- | --- |
| [Claude-Factory.code-profile](Claude-Factory.code-profile) | Importable profile; generated file |
| [settings.json](settings.json) | Profile settings |
| [keybindings.json](keybindings.json) | Profile shortcuts |
| [SHORTCUTS.md](SHORTCUTS.md) | Windows shortcut reference |
| [extensions.json](extensions.json) | Twelve extensions for navigation, config, scripting, and Claude IDE integration |
| [addons.json](addons.json) | Optional extension collections; install separately |
| [cli-packages.json](cli-packages.json) | WinGet install manifest for six CLI tools |
| [install_cli.ps1](install_cli.ps1) | Install missing CLI tools, keep existing commands, or check availability |
| [rtk-release.json](rtk-release.json) | Tested RTK OSS archive and SHA-256 |
| [CLI.md](CLI.md) | CLI prerequisites, Git Bash/RTK behavior, and editor connection checks |
| [PERFORMANCE.md](PERFORMANCE.md) | Measured startup comparison, activation times, memory cost, and method |
| [AUDIT.md](AUDIT.md) | Existing extensions and disposition |
| [REVIEW.md](REVIEW.md) | Validation status and remaining checks |
| [PROFILE-CHOICES.md](PROFILE-CHOICES.md) | Web comparison and selection rationale |

## Choices

[PROFILE-CHOICES.md](PROFILE-CHOICES.md) records the published-profile comparison and why each tool belongs in the base or remains optional.

This profile fits the CLI workflow. It is not a universal optimum. Keep useful UI features; investigate measured CPU/startup problems before removing them.

| Setting | Reason |
| --- | --- |
| Twelve focused extensions | Icons, blame/history, Markdown lint, YAML/TOML validation, shell diagnostics, Python tooling, PowerShell, Claude IDE bridge. |
| Python environments and Pylance | Interpreter discovery/switching, activation in new terminals, basic type checks on open files. |
| GitLens AI and paid features off; CodeLens off | Use blame/history without another AI interface or persistent code overlays. |
| Whitespace included in diffs | Review all patch changes; formatting-only diffs may be noisier. |
| Copilot disabled; Claude extension included | Claude opens in terminal mode and provides native diffs, selection context, and Problems diagnostics. Claude autosave is off. `autoInstallIdeExtension: false` still prevents unsolicited CLI installation; the profile explicitly includes the extension. |
| Git Bash default on Windows | VS Code detects Git for Windows; factory commands run in Bash. Claude's existing PreToolUse hook supplies RTK rewriting; see [hook setup](../claude/README.md#settings-summary). |
| PowerShell script analysis on | PSScriptAnalyzer diagnoses Windows scripts; its console stays hidden on startup. |
| Git autofetch on | Preserve the previous behavior and keep remote tracking information current. |
| Smart Commit on; sync confirmation off; GitLens Launchpad indicator off | Commit all changes when nothing is staged; sync without prompt; no Launchpad status-bar item. |
| Auto-save and automatic formatting off | Avoid editor writes during factory runs. Save buffers before running CLI tools. |
| Cache/dependency/worktree exclusions | Reduce duplicate watching and search. Explorer keeps paths visible. |
| GPU rendering auto; 10,000-line terminal history | Keep accelerated rendering and more runner output; bounded history uses more memory than 1,000 lines. Store full logs on disk. |
| `gpuAcceleration: auto`, `shellIntegration.enabled`, `enablePersistentSessions` | Explicit values equal VS Code defaults; kept for documentation. |
| Markdown link validation on | Broken links and anchors appear in Problems. |
| Original icon theme and file nesting | Keep navigation aids; minimap follows the VS Code default. |

Layout: Explorer and Extensions on the right; terminal below the open editor. The bottom panel uses center alignment and opens without maximizing. Dark Modern, visual and audible terminal bell (`accessibility.signals.terminalBell`; Claude `terminal_bell` would otherwise only mark the tab), SVG text editing. Panel alignment is window state: in an existing window, use **View: Move Panel To Bottom** and **View: Set Panel Alignment to Center** after importing. Terminal process persistence stays enabled across window reloads. GitLens shows the current line's last commit author. Alt+B toggles authorship for every row; long names are truncated, with details on hover. Blame identifies Git commit authors, not which agent produced uncommitted edits. Markdown preview, Mermaid diagrams, math, and scroll synchronization are built in. Markdownlint uses project rules; automatic fixes on save stay off. Re-apply the live profile for the bell setting change.

Shift+Enter is already bound. Do not run Claude's `/terminal-setup`: it sets `terminal.integrated.gpuAcceleration` to `"off"` and adds `mouseWheelScrollSensitivity`, drifting live settings from this repo; re-sync settings if run. [Terminal config](https://code.claude.com/docs/en/terminal-config).

`git.detectWorktrees` is off by default since VS Code 1.115, so agent worktrees stay out of Source Control. Do not enable it (performance; reload needed per new worktree). [Worktrees](https://code.visualstudio.com/docs/sourcecontrol/branches-worktrees).

## Shortcuts

[SHORTCUTS.md](SHORTCUTS.md) covers the installed bindings and useful defaults for terminal work, patch review, Markdown, and navigation.

Machine paths and project-specific settings stay out of the base. Trust and Explorer confirmations use VS Code defaults. Workspace settings can override profile settings.

Worktree watcher patterns are workspace-relative, without leading `**/`. Open an active worktree as its own folder root to keep source changes watched. Search exclusions can be toggled in Search. Exclusions do not control Claude CLI.

## Local installation

Default and the registered **Claude Factory** profile include all twelve base extensions, including Python, PowerShell, and Claude Code. All source settings and keybindings match both profiles; local-only settings are preserved. Agents inherits Default. Git for Windows was already installed; standalone ripgrep 15.2.0 was installed with WinGet. Git Bash, Python, Node, RTK, and ripgrep passed fresh-shell checks. See [CLI prerequisites](CLI.md) for installation on another machine. Settings Sync remains off.

Latest pre-install backup: `%LOCALAPPDATA%/VSCode-Profile-Backups/20261115-125126-cli-ide`. Existing terminals keep their environment; close and reopen VS Code when convenient if an older terminal cannot find `rg`. The `.code-profile` imports editor settings, keybindings, and extensions through the UI; use [the CLI bootstrap](CLI.md) separately for executable installation.

Open future windows with `code . --profile "Claude Factory"`. The existing CLI terminal was preserved during installation.

Recovery backup: `%LOCALAPPDATA%/VSCode-Profile-Backups/20261112-211252`. It contains the previous exported profile, settings, keybindings, extension inventory, and retired extension files. Default was updated too, so switching back to Default alone does not restore the old setup. Import the saved profile and reinstall its recorded extensions to restore it; keep Sync off during recovery.

## Optional extensions

[addons.json](addons.json) lists extension IDs by task. Nothing installs automatically. Base extensions, including Python, PowerShell, and Claude Code, have no addon collections; remaining collections are task-specific. For language navigation/debugging, copy the base into a separate profile and install the matching collection there. Example, after creating **Factory Go**:

```powershell
$collections = Get-Content ./vscode/addons.json -Raw | ConvertFrom-Json
foreach ($extensionId in $collections.go) {
    code --profile "Factory Go" --install-extension $extensionId
    if ($LASTEXITCODE -ne 0) { throw "Install failed: $extensionId" }
}
```

CLI installation resolves packs/dependencies; versions are not pinned. Prettier: require project config. Legacy Godot C#: check engine/debugger compatibility.

## Python for CLI work

Python, Pylance, Debugger, and Environments are included in the base profile. The extension does not install the Python runtime. `python.useEnvironmentsExtension` is explicitly enabled because the installed Python extension still defaults it off outside its rollout; changing it requires a window reload.

Use **Python: Select Interpreter** for each project. Discovery prefers a local `.venv`, then global interpreters; an existing selection takes priority. The base leaves `python.defaultInterpreterPath` and environment-manager overrides unset so projects without `.venv` can use installed Python. Custom environment search paths belong in workspace settings, not this profile.

New integrated terminals activate the selected environment with a visible command (`python-envs.terminal.autoActivationType: command`), compatible with Git Bash and Windows PowerShell. Wait for activation before starting the CLI. Existing terminals stay as they are; after switching interpreters, open a new terminal. Check it with `python -c "import sys; print(sys.executable)"` and `python -m pip --version`. External terminals and agent subprocesses need their own environment selection, such as `.venv/Scripts/python.exe` on Windows or `uv run python` in a uv project. VS Code's selection does not switch their Python.

Pylance uses `basic` type checks and `openFilesOnly` diagnostics for code review; project type-checker configuration can override these. Automatic test discovery on save is off; enable a project's test framework there and refresh tests manually or run its CLI suite. Formatters remain project-selected and formatting on save stays off.

Sources: [Python settings](https://code.visualstudio.com/docs/python/settings-reference), [environment discovery and activation](https://code.visualstudio.com/docs/python/environments), [Python extension](https://github.com/microsoft/vscode-python).

## Settings Sync

Sync was disabled during installation. After reviewing the installed profile, use **Backup and Sync Settings** and include Settings, Keyboard Shortcuts, Extensions, UI State, and Profiles. Initial sync can merge older cloud data. If prompted, **Accept Local / Replace Remote** publishes the current local setup. **Warning:** Replace Remote overwrites cloud settings irreversibly; check or export cloud data first. Check the resulting extension list before relying on it on another machine. [Sync behavior](https://code.visualstudio.com/docs/configure/settings-sync).

## Update

Edit settings, keybindings, or extension sources; regenerate the profile:

```powershell
python vscode/export_profile.py
python vscode/export_profile.py --check
python tools/scan_secrets.py
```

Exporter writes only the repo profile. Live configuration is unchanged.

References: [Profiles](https://code.visualstudio.com/docs/configure/profiles), [CLI](https://code.visualstudio.com/docs/configure/command-line), [AI settings](https://code.visualstudio.com/docs/agents/reference/ai-settings), [performance tools](https://github.com/microsoft/vscode/wiki/Performance-Issues).

Workflow references: [VS Code tips](https://code.visualstudio.com/docs/editing/getting-started/tips-and-tricks), [Markdown preview](https://code.visualstudio.com/docs/languages/markdown), [GitLens blame](https://help.gitkraken.com/gitlens/gitlens-features/#file-blame), [Claude terminal setup](https://code.claude.com/docs/en/terminal-config). GPU rendering stays on auto while working correctly. If Claude output garbles, try GPU acceleration off as documented by Anthropic; do not tune it blindly.
