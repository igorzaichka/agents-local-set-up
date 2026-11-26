# Extension audit

Snapshot before cleanup: VS Code 1.146.0 x64, Windows. **Current base (twelve): vscode-icons, GitLens, markdownlint, YAML, Even Better TOML, ShellCheck, Python, Pylance, Python Debugger, Python Environments, PowerShell, and Claude Code.** All twelve are installed in Default and Claude Factory. The table records audited versions and current inclusion choices.

## Decisions

- **Optional (29):** available through [addons.json](addons.json); install only for a specific editor task in a separate profile.
- **Keep (9):** vscode-icons, GitLens, markdownlint, four Python extensions, PowerShell, and Claude Code. YAML, Even Better TOML, ShellCheck were added after this audit snapshot.
- **Remove (10):** no role in the current CLI workflow.
- Cleanup used the native CLI. Three original extensions were then reinstalled in Default and Claude Factory after usability review; Agents inherits Default.

| Extension | Installed version | Decision | Purpose / choice |
| --- | --- | --- | --- |
| `aaron-bond.better-comments` | 3.2.0 | Remove | Comment coloring; built-in highlighting retained. |
| `anthropic.claude-code` | 2.1.325 | Keep | Base IDE bridge for terminal Claude; activated and localhost server checked. |
| `cmillsdev.strudelvs` | 2.1.0 | Optional | `strudel`: music/live coding. |
| `dart-code.dart-code` | 3.146.0 | Optional | `flutter`: Dart language support. |
| `dart-code.flutter` | 3.146.0 | Optional | `flutter`: Flutter debugging/hot reload. |
| `davidanson.vscode-markdownlint` | 0.62.1 | Keep | Markdown diagnostics for specs/backlogs. |
| `docker.docker` | 0.18.0 | Remove | Docker development UI; use Docker CLI/Desktop. |
| `eamodio.gitlens` | 19.5.0 | Keep | Per-row authorship/history; restored version 19.6.0. |
| `esbenp.prettier-vscode` | 12.4.0 | Optional | `formatting`: editor formatting. |
| `geequlim.godot-tools` | 2.7.1 | Optional | `godot`: engine/debug integration. |
| `github.vscode-github-actions` | 0.32.3 | Optional | `github-actions`: workflow editing/run UI. |
| `github.vscode-pull-request-github` | 0.178.0 | Remove | PR/issue UI; use gh CLI. |
| `golang.go` | 0.58.0 | Optional | `go`: language/debug support. |
| `mathiasfrohlich.kotlin` | 1.7.1 | Optional | `kotlin`: language support. |
| `ms-azuretools.vscode-azurefunctions` | 1.22.2 | Remove | Functions scaffolding/debug/deploy UI unused by this workflow. |
| `ms-azuretools.vscode-azureresourcegroups` | 0.13.3 | Remove | Azure resource explorer; Functions dependency. |
| `ms-azuretools.vscode-containers` | 2.5.3 | Optional | `containers-ui`: container explorer/debugging. |
| `ms-azuretools.vscode-docker` | 2.0.0 | Remove | Wrapper for Containers; Docker CLI retained. |
| `ms-dotnettools.csdevkit` | 3.40.215 | Optional | `dotnet-devkit`: solution/test UI. |
| `ms-dotnettools.csharp` | 2.160.4 | Optional | `dotnet`: C# language/debug support. |
| `ms-dotnettools.vscode-dotnet-runtime` | 3.2.0 | Optional | `dotnet`: runtime dependency. |
| `ms-python.autopep8` | 2026.6.0 | Optional | `python-autopep8`: project-selected formatter. |
| `ms-python.debugpy` | 2026.6.0 | Keep | Base Python debugger. |
| `ms-python.python` | 2026.10.0 | Keep | Base interpreter/language integration. |
| `ms-python.vscode-pylance` | 2026.4.1 | Keep | Base navigation/type analysis. |
| `ms-python.vscode-python-envs` | 1.42.0 | Keep | Base environment discovery, switching, and terminal activation. |
| `ms-vscode-remote.remote-containers` | 0.469.0 | Optional | `devcontainers`: remote container workspace. |
| `ms-vscode-remote.remote-wsl` | 1.104.7 | Optional | `wsl`: remote WSL workspace. |
| `ms-vscode.mono-debug` | 0.16.3 | Optional | `godot-csharp-legacy`: debugger dependency. |
| `ms-vscode.powershell` | 2025.4.0 | Keep | Base Windows script diagnostics/debugging; language host started. |
| `neikeq.godot-csharp-vscode` | 0.2.1 | Optional | `godot-csharp-legacy`: engine/debug integration. |
| `redhat.fabric8-analytics` | 1.1.0 | Remove | Dependency analytics UI; project security checks remain separate. |
| `redhat.java` | 1.58.0 | Optional | `java`: language support. |
| `regchiu.vscode-lottie-preview` | 1.2.12 | Optional | `lottie`: animation preview. |
| `shahilkumar.docxreader` | 1.4.3 | Optional | `docx`: document viewer. |
| `shd101wyy.markdown-preview-enhanced` | 0.8.40 | Remove | Built-in preview retained; enhanced slides/export omitted. |
| `streetsidesoftware.code-spell-checker` | 4.10.0 | Optional | `spelling`: prose diagnostics. |
| `svelte.svelte-vscode` | 110.3.2 | Optional | `svelte`: language support. |
| `visualstudioexptteam.intellicode-api-usage-examples` | 0.2.9 | Remove | API example suggestions outside CLI workflow. |
| `visualstudioexptteam.vscodeintellicode` | 1.3.2 | Remove | AI completion outside CLI workflow. |
| `vscjava.vscode-gradle` | 3.19.0 | Optional | `java`: Gradle integration. |
| `vscjava.vscode-java-debug` | 0.60.0 | Optional | `java`: debugger. |
| `vscjava.vscode-java-dependency` | 0.27.7 | Optional | `java`: project/dependency explorer. |
| `vscjava.vscode-java-pack` | 0.31.2 | Optional | `java`: extension pack. |
| `vscjava.vscode-java-test` | 0.47.0 | Optional | `java`: test integration. |
| `vscjava.vscode-maven` | 0.46.0 | Optional | `java`: Maven integration. |
| `vscode-icons-team.vscode-icons` | 13.0.0 | Keep | Folder/file navigation; included in base profile. |
| `yy0931.vscode-sqlite3-editor` | 1.0.214 | Optional | `sqlite-ui`: database editor. |

## Dependencies

- Azure Functions → Azure Resource Groups.
- Docker wrapper → Containers.
- Flutter → Dart.
- Godot C# → C# + Mono Debug; C# → .NET runtime.
- Java/Python packs install multiple extensions. Dependency sets can change.
- Remove dependents first. Language servers and remote-workspace support remain useful when those editor features are needed.

## Local baseline

- Default and Claude Factory use the minimal settings; Agents inherits Default.
- CLI tools found: Claude, Git, gh, Docker, Node, Python, RTK.
- Azure CLI and PowerShell 7 absent from PATH; Functions Core Tools not checked.
- Before cleanup, extension-host logs recorded specialist/UI extensions and Copilot activating. Twelve former manifests declared startup activation.
- [Warm startup measurements](PERFORMANCE.md) now cover isolated profile variants and process memory snapshots. Real app workspaces and steady-state memory need separate measurements. Native `code --status` succeeds; its report is retained in the local recovery backup.
- All 49 extension directories, including the old autopep8 version, moved to the recovery backup. Fresh installations of the three audited base extensions are now present.
- Git and GitHub/Microsoft authentication built-ins retained; credentials untouched.

Profile settings, import, and rollback: [README.md](README.md).
