# CLI prerequisites

The profile configures the editor and its extensions. Runtimes and CLI tools are installed separately. The Windows bootstrap covers Git for Windows, standalone ripgrep, Claude Code, Codex CLI, GitHub CLI, uv, and RTK:

```powershell
powershell -NoProfile -File ./vscode/install_cli.ps1 -WhatIf
powershell -NoProfile -File ./vscode/install_cli.ps1
powershell -NoProfile -File ./vscode/install_cli.ps1 -CheckOnly
```

Run these from the repo root. The installer keeps existing commands found on PATH, including a Codex CLI supplied by the desktop app, and installs only missing commands. Only RTK receives an interface compatibility probe. `-WhatIf` previews missing installs; `-CheckOnly` checks command availability and RTK's `gain` interface, exiting 1 if something is missing. Run the CLI version checks below to assess installation health. Existing versions are not upgraded or replaced. Close and reopen VS Code after installation so it inherits the new PATH, then import [Claude-Factory.code-profile](Claude-Factory.code-profile).

[cli-packages.json](cli-packages.json) supplies the six WinGet package IDs; their versions are unpinned. It can also be used directly with `winget import --import-file ./vscode/cli-packages.json`, which handles those six packages but does not install RTK. The bootstrap is preferable on an existing machine because it recognizes existing commands supplied outside WinGet.

[rtk-release.json](rtk-release.json) pins the tested Windows x64 **RTK OSS 1.0.1** archive and its SHA-256. When RTK is missing, the bootstrap verifies the archive, installs `rtk.exe` to the user's `.local/bin`, and adds that directory to the saved user PATH. RTK's WinGet package currently points to the other edition, so this bootstrap uses the OSS release matching this setup. Change the version, archive URL, and checksum together when deliberately updating that pin.

Installing binaries does not initialize hooks or sign in. Restore the [Claude hook setup](../claude/README.md#settings-summary) and [Codex setup](../codex/README.md) separately; the bootstrap preserves the existing RTK wrapper and never runs `rtk init -g`. [OpenCode](../opencode/README.md) remains optional and keeps its documented 1.x installation for plugin compatibility.

## Git Bash and RTK

The profile selects **Git Bash** as the Windows terminal default. VS Code detects Git for Windows through `source: Git Bash`, avoiding a fixed install path and the unrelated Windows WSL `bash.exe` launcher. Tasks use the default terminal profile unless a task or workspace overrides it. PowerShell remains available from the terminal dropdown for Windows commands.

Claude's configured [PreToolUse hook](../claude/README.md#settings-summary) rewrites supported tool calls, for example `git status` to `rtk git status`; Bash executes the resulting command. In an ordinary terminal, invoke `rtk git status` explicitly. This VS Code profile neither installs nor configures the Claude hook. Claude also discovers Git Bash independently; `CLAUDE_CODE_GIT_BASH_PATH` is an optional Claude environment setting if its detection fails. No global PATH changes are bundled with the VS Code profile.

In a new Git Bash terminal, check:

```bash
printf '%s\n' "$BASH_VERSION"
command -v bash
git --version
rg --version
rtk --version
python --version
node --version
```

`bash` should resolve inside Git for Windows rather than `/c/Windows/System32`. Check standalone ripgrep from a fresh PowerShell terminal with `where.exe rg`; it should resolve outside a private Codex or VS Code installation. VS Code's built-in search and an agent's bundled search tool do not install a general `rg` command on PATH.

Python and Node/npm/npx were already available during the local audit and remain separate runtime prerequisites. The bootstrap covers uv, gh, RTK, and the two agent CLIs in addition to Git and ripgrep. Project dependencies belong in the project's environment.

## Editor integration

PowerShell and Claude Code are now base extensions. PowerShell provides script analysis with PSScriptAnalyzer; its integrated console stays hidden on startup. Claude launches in terminal mode and its autosave is disabled, matching the factory's explicit-save workflow. Run `/ide` in Claude CLI to select the VS Code connection if it is not already connected. The bridge exposes Problems-panel diagnostics from Pylance, ShellCheck, PowerShell, and other language extensions; only diagnostics currently available in the editor can be returned.

References: [terminal profiles](https://code.visualstudio.com/docs/terminal/profiles), [PowerShell](https://code.visualstudio.com/docs/languages/powershell), [Claude integration](https://code.claude.com/docs/en/vs-code), [Claude setup](https://code.claude.com/docs/en/setup), [Codex CLI](https://developers.openai.com/codex/cli), [RTK editions](https://github.com/rtk-ai/rtk#editions-and-licence), [ripgrep installation](https://github.com/BurntSushi/ripgrep#installation).
