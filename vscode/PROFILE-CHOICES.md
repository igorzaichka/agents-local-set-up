# Factory profile choices

Recommended for Claude CLI factory loops and human Git review on Windows. Selection balances review coverage, navigation, automation, and extension cost. No measured performance improvement is claimed.

## Published setups reviewed

- [Anthony Fu's extensions](https://github.com/antfu/vscode-settings/blob/main/.vscode/extensions.json) and [settings](https://github.com/antfu/vscode-settings/blob/main/.vscode/settings.json): practical coding setup with Error Lens, spelling, language tools, GitLens, right sidebar, Git autofetch, and whitespace-aware diffs. His language stack, AI completion, themes, and automatic fixes do not define this factory workflow.
- [VS Code profile templates](https://code.visualstudio.com/docs/configure/profiles#_profile-templates): tools are selected by task and language. The Python template includes TOML support alongside Python, containers, and remote development. This profile keeps configuration review general, includes Python for agent scripts, and leaves other language/debug tools task-specific.
- [Claude terminal guidance](https://code.claude.com/docs/en/terminal-config): supports multiline input and completion alerts. Keep the existing working renderer; investigate GPU changes when rendering problems occur.

These examples inform the choices below. They are not performance benchmarks.

## Base: twelve extensions

| Extension | Factory benefit |
| --- | --- |
| vscode-icons | Recognize folders and file types quickly. |
| GitLens | Current-line authorship, full-file blame, commit/file history. |
| markdownlint | Diagnose backlog, specification, and instruction Markdown. |
| Red Hat YAML | Validate YAML syntax and provide outline/schema assistance for runner and CI config. |
| Even Better TOML | Validate/navigate agent and runner configuration. |
| ShellCheck | Diagnose Bash runner bugs; bundles the Windows checker. |
| Python | Interpreter selection and Python commands for agent scripts. |
| Pylance | Semantic navigation and basic type diagnostics on open Python files. |
| Python Debugger | Debug scripts; included in the Python extension's pack. |
| Python Environments | Discover/switch environments and activate new integrated terminals. |
| PowerShell | PSScriptAnalyzer diagnostics, semantic navigation, and debugging for Windows scripts. |
| Claude Code | IDE bridge for terminal Claude: native diffs, selection context, and Problems diagnostics. |

Actual examples: `templates/factory/backlog/config.yml`, `.pre-commit-config.yaml`, `codex/config.toml`, `codex/*.config.toml`, `templates/factory/tools/runner_merge.sh`. YAML/TOML schemas validate semantics only where an appropriate schema exists; custom factory configuration still needs its own checks.

Sources: [GitLens](https://help.gitkraken.com/gitlens/gitlens-features/), [markdownlint](https://github.com/DavidAnson/vscode-markdownlint), [YAML](https://github.com/redhat-developer/vscode-yaml), [TOML](https://github.com/tamasfe/taplo/tree/master/editors/vscode), [ShellCheck](https://github.com/vscode-shellcheck/vscode-shellcheck). ShellCheck checks on save; automatic fixes are off. For unsaved edits, run **ShellCheck: Lint Current Document** to refresh diagnostics.

Python is part of the base because CLI agents and repo tools use it regularly. Enable the Environments integration explicitly; prefer automatic discovery over a global interpreter path. New terminals use command activation for shell compatibility. Pylance's `basic` checks surface common errors; `openFilesOnly` keeps review diagnostics focused. Project test frameworks and formatters remain project choices; test discovery on save is off. See [Python setup](README.md#python-for-cli-work), [Python settings](https://code.visualstudio.com/docs/python/settings-reference), and [environments](https://code.visualstudio.com/docs/python/environments).

PowerShell covers the Windows scripts in `codex/` and `opencode/`; its console stays hidden on startup. Claude's extension is included for the IDE bridge and launches in terminal mode with autosave off. The Windows terminal default is Git Bash, detected by VS Code. Standalone ripgrep and Git for Windows are recorded in the WinGet manifest. Claude's existing PreToolUse hook wraps supported tool calls with RTK; this profile does not configure that hook. Setup and primary sources: [CLI prerequisites](CLI.md).

## Built-in features and review settings

- Markdown preview covers rendered docs, Mermaid, and math.
- Source Control covers diffs, staging, graph, and worktrees. Batch diff shows tracked working-tree changes together; staged/untracked groups are separate.
- Task picker launches project-defined commands. Terminal persistence and focus shortcuts support the existing CLI runner.
- Git autofetch keeps remote tracking information current. Untracked files are grouped separately so new generated files are easier to notice.
- Whitespace stays visible in diffs. Automatic saves and formatting stay off during factory runs. Smart Commit commits all changes when nothing is staged; sync runs without confirmation.
- Explorer stays right; the terminal stays below the editor.

See [shortcuts](SHORTCUTS.md), [Git features](https://code.visualstudio.com/docs/sourcecontrol/overview), and [Markdown](https://code.visualstudio.com/docs/languages/markdown).

## Optional or omitted

| Tool | Choice |
| --- | --- |
| Error Lens | Optional inline diagnostics. Adds visibility, not validation; may crowd blame and Markdown warnings. |
| Spell checker | Optional prose review; needs project vocabulary to avoid noise. |
| Go/C#/other language tools | Install for semantic navigation, diagnostics, or debugging in those projects. Python is in the base. |
| Copilot editor UI | Omitted; the established runner uses Claude CLI. Claude's extension is included for terminal mode and IDE integration. |
| Extra Git graph or Markdown viewer | Built-in features and GitLens cover current requirements. |
| Azure, container and PR dashboards | Install when their editor workflow is actually needed. |

[Error Lens](https://github.com/usernamehw/vscode-error-lens) is available through the `inline-diagnostics` collection in [addons.json](addons.json). Language tools remain useful even when agents write the code; enable them for the language being reviewed rather than loading every installed SDK integration.
