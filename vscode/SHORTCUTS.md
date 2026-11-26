# VS Code shortcuts

Windows. Default and Claude Factory use [keybindings.json](keybindings.json).
Terminal below the editor; Explorer and Extensions on the right.

## Profile bindings

| Key | Action | Scope |
| --- | --- | --- |
| Ctrl+Alt+T | Switch focus between editor and terminal | Keeps both visible |
| Ctrl+Alt+D | Open Git diff for the current file | Changed file; outside diff/merge editors |
| Ctrl+Alt+Shift+D | View working-tree changes together | Outside terminal; tracked unstaged changes |
| Alt+B | Toggle blame annotations for every row | File tracked by GitLens |
| Ctrl+Alt+R | Open the task picker | Outside terminal; choose a project task |
| Shift+Alt+K | Clear terminal output | Focused terminal |
| Shift+Enter | Insert a multiline prompt via ESC+CR | Any focused terminal; intended for Claude |

Blame shows the last Git commit author and age, not which agent produced
uncommitted edits. Full-file blame stays available on demand; current-line blame
is shown automatically. Long author names are truncated; hover for details.

**ShellCheck: Lint Current Document** checks unsaved shell edits; normal
ShellCheck diagnostics refresh on save.

The task picker does not start a factory automatically. Each project owns its
runner command. Clearing the terminal does not stop its process or delete logs.
Shift+Enter also affects other REPLs; use their normal Enter behavior if needed.
The Shift+Enter binding is already provided; do not run Claude's
`/terminal-setup` (it changes terminal settings), or re-sync settings afterwards.

## Files and navigation

| Key | Action |
| --- | --- |
| Ctrl+P | Find and open a file |
| Ctrl+Shift+P | Command Palette |
| Ctrl+Shift+F | Search across files |
| Ctrl+Shift+O | Navigate symbols or Markdown headings |
| Ctrl+G | Go to a line |
| Alt+Left / Alt+Right | Previous / next navigation location |
| Ctrl+PageUp / Ctrl+PageDown | Previous / next editor tab |
| Ctrl+Shift+E | Explorer |
| Ctrl+Shift+X | Extensions |
| Ctrl+B | Show or hide the sidebar |

## Review changes

| Key | Action |
| --- | --- |
| Ctrl+Shift+G | Source Control; choose Changes or Staged Changes |
| Alt+F5 / Shift+Alt+F5 | Next / previous changed hunk in a source file |
| F7 / Shift+F7 | Next / previous change in a diff editor |
| Ctrl+Shift+M | Problems, including Markdown lint findings |
| F8 / Shift+F8 | Next / previous diagnostic |

Use Changes for tracked unstaged edits and Staged Changes for the next commit.
Untracked files have a separate group: review them too. The batch shortcut does
not include staged or untracked files. Use **Git: Open Staged Changes** or
**Git: Open Untracked Changes** from the Command Palette for those groups.
Whitespace changes are visible. Explorer's Timeline provides file history;
GitLens provides richer history and blame commands in the Command Palette.
Saving a file with Ctrl+S writes it to disk; save before asking the CLI to edit
it.

## Markdown

| Key | Action |
| --- | --- |
| Ctrl+Shift+V | Open Markdown preview |
| Ctrl+K, then V | Open preview beside the source |

Preview supports Mermaid diagrams, math, and synchronized scrolling without an
extra viewer extension. Markdownlint provides diagnostics; project configuration
controls its rules. Automatic formatting and fixes on save are off.

## Terminal

| Key | Action |
| --- | --- |
| Ctrl+Alt+T | Focus terminal or return to editor |
| Ctrl+` | Show or focus the terminal; toggle back when focused |
| Ctrl+J | Show or hide the bottom panel |
| Ctrl+Shift+` | Create a terminal |
| Ctrl+F | Search output while terminal has focus |
| Ctrl+Shift+C / Ctrl+Shift+V | Copy selection / paste in terminal |

Hiding the panel keeps the runner active. Closing a terminal can terminate its
process. Ctrl+C can interrupt the running command; use it intentionally. The
buffer retains 10,000 lines; keep complete factory logs on disk.

## Check or change a binding

Ctrl+K, then Ctrl+S opens Keyboard Shortcuts. Search for the command or record
the key combination. Workspace extensions and later user bindings may override
these keys. Custom bindings use Ctrl+Alt, which equals AltGr on some layouts
(e.g. Polish, German); rebind if typing conflicts.

Sources: [VS Code
shortcuts](https://code.visualstudio.com/docs/reference/default-keybindings),
[terminal](https://code.visualstudio.com/docs/terminal/basics),
[Markdown](https://code.visualstudio.com/docs/languages/markdown), [GitLens
blame](https://help.gitkraken.com/gitlens/gitlens-features/#file-blame), [Claude
terminal configuration](https://code.claude.com/docs/en/terminal-config).
