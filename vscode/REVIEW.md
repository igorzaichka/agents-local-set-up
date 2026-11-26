# Profile validation

## Startup and CLI bootstrap

- Native startup reports captured in isolated VS Code instances: one priming launch and three warm starts per variant. Median workbench readiness was 819 ms with built-ins only, 837 ms with the previous six extensions, and 831 ms with all twelve. The full profile showed no meaningful startup regression in this comparison. See [method and memory cost](PERFORMANCE.md).
- Follow-up process snapshots measured 1515.9 MiB private committed memory for the six-extension variant and 2493.5 MiB for the full profile. These are single startup-period snapshots, not physical RAM or steady-state guarantees. Component isolation suggests Python's services account for most of the difference.
- Added a CLI bootstrap for Git, ripgrep, Claude Code, Codex CLI, gh, uv, and pinned RTK OSS. `-CheckOnly` and `-WhatIf` passed on the local machine; all seven commands were kept, with no package or hook changes. WinGet IDs and the RTK OSS archive digest were verified against package metadata and the official release.
- Three focused bootstrap tests pass: previewing missing tools without installation, reporting missing commands with exit 1, and preserving existing commands and RTK hooks.
- The pinned RTK OSS archive was downloaded into a temporary directory, its SHA-256 matched, and the extracted `rtk --version` and `rtk gain --help` commands passed. No installed binary or hook was replaced.
- `python -m unittest discover -s tests`: 77 tests, OK with Git Bash first on PATH. Profile check, secret scan, and Markdown lint passed. The verified public release checksum has a targeted false-positive annotation.
- Follow-up Astra review found no blocking installer or measurement issues. Its command-availability wording and stale benchmark-status findings were corrected. Fresh-machine WinGet/RTK installation branches remain untested end to end; preview/preservation behavior and the actual RTK release archive were validated separately.

Checked against VS Code 1.146.0. Live profile applied to Default and Claude Factory.

## CLI and IDE additions

- Repo profile now includes twelve extensions, adding PowerShell and Claude Code to the base. Their optional-addon collections were removed.
- Git Bash is the Windows default, using VS Code's installation detection. RTK rewriting comes from the existing [Claude PreToolUse hook](../claude/README.md#settings-summary); the VS Code profile does not install or configure it.
- Claude uses terminal mode with autosave off. PowerShell script analysis is enabled with its integrated console hidden on startup. All four settings match the archived extension manifests (Claude 2.1.322, PowerShell 2025.4.0).
- `python vscode/export_profile.py --check`: pass. Twelve unique extension IDs, with no overlap between the base and addons.
- The WinGet manifest records Git for Windows and standalone ripgrep; its required source/package fields were checked against Microsoft's schema.
- `python -m unittest discover -s tests`: 74 tests, OK with Git Bash first on the test process's PATH.
- Applied locally to Default and Claude Factory; all source settings and keybindings match, and each native extension inventory contains exactly the twelve base IDs. Local-only settings were preserved. Backup: `%LOCALAPPDATA%/VSCode-Profile-Backups/20261115-125126-cli-ide`.
- Installed Claude Code 2.1.325 and PowerShell 2025.4.0 with the VS Code CLI. WinGet verified the ripgrep installer hash and installed 15.2.0 on the saved user PATH. Existing Git 2.46.2 was retained.
- Fresh-PATH checks passed: standalone ripgrep search, Git Bash 5.2.37, Python 3.12.3, Node 24.22.3, and RTK 1.0.1. Git Bash resolves its own `bash`, and standalone `rg` resolves outside private Codex/VS Code tools.
- Running Claude Factory extension-host logs confirm activation of Python, Pylance, Python Environments, PowerShell, and Claude Code. PowerShell's language host started; a localhost TCP probe to Claude's IDE MCP server passed. No model request was sent. Existing Claude sessions can select the connection with `/ide`.
- Python Environments' bundled PET discovered a newly created temporary workspace `.venv`; that interpreter executed successfully. The temporary workspace was removed after verification. This checks discovery, not automatic activation in an existing terminal.
- UI import of the generated profile still needs a separate round-trip check; the live installation used native extension installation and source-setting application. Profile import does not install the CLI packages in [CLI.md](CLI.md).
- Independent Astra review found no blocking configuration issues. Its RTK hook explanation and historical-snapshot documentation findings were corrected. Startup/resource optimality and a complete IDE diagnostics/diff exchange remain unmeasured.

## Python defaults

- Earlier snapshot: the registered profile is **Claude Factory**. Native CLI lists then confirmed ten base extensions in Default and Claude Factory, including Python 2026.10.0, Pylance 2026.4.1, Debugger 2026.6.0, and Environments 1.42.0. Python 3.12.3 was available on PATH.
- Six Python settings were checked against installed extension schemas and applied to both profiles. Unrelated settings and formatting were preserved. Backup: `%LOCALAPPDATA%/VSCode-Profile-Backups/20261115-122943-python`.
- `python vscode/export_profile.py --check`: pass; ten unique base IDs, including all four Python extensions, with no optional-addon overlap.
- `python tools/scan_secrets.py`: pass.
- `python -m unittest discover -s tests`: 74 tests, OK with `C:\Program Files\Git\bin` first on the test process's PATH. The initial run hit `Bash/E_ACCESSDENIED` in two worktree tests through the WSL launcher.
- Reload and activation in a new integrated terminal still need an interactive check. The running CLI terminal was not restarted. Interpreter selection does not configure external agent subprocesses; see [Python setup](README.md#python-for-cli-work).

The checks below record the earlier installation.

## Verified

| Check | Result |
| --- | --- |
| `python vscode/export_profile.py --check` | Pass; generated profile matches sources |
| Serialized extension list | vscode-icons, GitLens, markdownlint, YAML, TOML, ShellCheck |
| Native extension lists | Default and Claude Factory: vscode-icons, GitLens, markdownlint, YAML, TOML, ShellCheck |
| Installed user extension directories | Six base extensions installed; original directories preserved in recovery backup |
| Layout | Sidebar right; terminal below editor; center panel alignment; no automatic maximization |
| Live settings/keybindings | Byte-for-byte match with sources in Default and Claude Factory |
| Settings Sync | Persisted `false` |
| CLI versions | Git 2.46.2.windows.1; Claude Code 2.1.311 |
| Core integrations | Built-in Git and GitHub/Microsoft authentication providers present |
| Running extension host | Git/auth retained; GitLens blame and Markdown diagnostics visible in current window |
| Window reload | Completed; terminal process reconnected and Git Source Control restored |
| Native `code --status` | Exit 0; report saved in local backup |
| Setting keys | Present in installed VS Code/core Git definitions |
| `python tools/scan_secrets.py` | Pass |
| `python -m unittest discover -s tests` | 69 tests; OK |
| Git whitespace checks | Pass |
| `npx --yes markdownlint-cli2 'vscode/*.md'` | Pass; zero issues in five files |

Worktree watcher exclusions use workspace-relative paths so an opened worktree root stays watched. Cleanup and subsequent base-extension installation used the native CLI. The active terminal and account credentials were preserved.

## Import format fix

Profile `settings` and `keybindings` resources are now wrapped as VS Code expects (`{"settings": ...}`, `{"platform": 3, "keybindings": ...}`). UI import (**Profiles: Import Profile**) still needs an interactive check.

`terminalBell` added to live Default and Claude Factory (backup `%LOCALAPPDATA%/VSCode-Profile-Backups/20261113-071433-bell`). Claude Factory settings/keybindings/extensions match sources. Default's local choices (`git.confirmSync: false`, `git.enableSmartCommit: true`, `gitlens.launchpad.indicator.enabled: false`) adopted into sources and applied to Claude Factory. Tests: 71 OK.

## Remaining interactive checks

- Full CLI runner cycle, remaining shortcuts, and worktree file updates.
- Workspace overrides, larger app workspaces, sustained CPU use, and steady-state memory. The isolated warm-start comparison is recorded above.

Measure the same repo/files/windows with **Developer: Startup Performance**, **Developer: Show Running Extensions**, and **Help: Open Process Explorer**. No measured speedup yet.

## Feedback review

Restored vscode-icons, original file nesting, Git autofetch, and the default minimap. Terminal history increased to 10,000 lines for inspecting runner output. These are usability choices, not measured performance gains. Base extensions need not be empty: retain useful tools and profile suspected slowdowns.

Guidance: [VS Code performance investigation](https://github.com/microsoft/vscode/wiki/Performance-Issues), [layout options](https://code.visualstudio.com/docs/configure/custom-layout).

## Factory usability review

Independent Astra review found no blocking issues in settings, shortcut scopes, commands, or the generated profile. GitLens 19.6.0 settings match its installed manifest. Markdownlint 0.62.1 provides project-controlled diagnostics.

- Ctrl+Alt+T moved focus from editor to terminal and back in the live window.
- Alt+B displayed authorship and age for every row.
- Ctrl+Alt+D opened the current changed file in a Git diff.
- Ctrl+Shift+V rendered the shortcut guide with the built-in Markdown preview.
- Terminal remained under the editor; sidebar remained on the right.
- Built-in preview covers Markdown, Mermaid, and math; no extra viewer installed.
- Diffs include whitespace changes. GitLens AI and paid features are disabled.
- [SHORTCUTS.md](SHORTCUTS.md) documents custom and standard Windows bindings.

References: [VS Code tips](https://code.visualstudio.com/docs/editing/getting-started/tips-and-tricks), [GitLens](https://help.gitkraken.com/gitlens/gitlens-features/#file-blame), [Markdown](https://code.visualstudio.com/docs/languages/markdown), [Claude terminal](https://code.claude.com/docs/en/terminal-config).

## Published-profile comparison

[PROFILE-CHOICES.md](PROFILE-CHOICES.md) compares Anthony Fu's published setup and official VS Code profile templates with the factory workflow. YAML/TOML support is justified by actual runner/agent config files. Error Lens remains optional because it redisplays diagnostics and can crowd GitLens. The batch-diff command targets working-tree changes; staged and untracked files have separate commands. Untracked files are grouped separately. Independent Astra review supports these choices. [Warm startup measurements](PERFORMANCE.md) now cover isolated variants; real app workspaces and steady-state usage remain outside that comparison.

ShellCheck 0.48.4 accepts onSave and includes a Windows x64 executable.
