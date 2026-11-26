# Startup performance

Measured on VS Code 1.146.0, Windows 11, Intel i5-14400F, 32 GB RAM. The full profile reached workbench readiness in a median **831 ms** across three warm starts. The previous six-extension configuration measured **837 ms**. That difference is within the variation of these runs; it does not establish a startup improvement or regression.

## Startup results

| Variant | Workbench readiness, three runs (ms) | Median ready (ms) | Median extensions registered (ms) |
| --- | --- | --- | --- |
| Built-in extensions only | 830, 811, 819 | 819 | 972 |
| Previous six base extensions | 961, 834, 837 | 837 | 1037 |
| Current twelve base extensions | 831, 809, 841 | 831 | 1055 |

The first launch with fresh isolated user data took 1346–1361 ms across the three variants. Those were priming launches, excluded from the warm medians. They are not measurements of an OS cold boot.

Each variant used the repo's settings, this repo as the workspace, and `vscode/export_profile.py` as the initial editor. The previous-six variant disabled Python's four extensions, PowerShell, and Claude Code. The built-in variant disabled all twelve user extensions. One priming launch and three measured launches per variant ran sequentially, with the order varied between rounds. VS Code's native **Developer: Startup Performance** report supplied the timings.

The runs used isolated user-data directories and a small shared extension-test harness to save the native report and close only the test window. Workspace trust, telemetry, updates, and extension auto-updates were disabled in those test directories. Existing working windows and CLI sessions stayed open. These controlled comparisons do not represent every project or every ordinary interactive launch.

## Extension activation

| Extension | Median load + call to activate (ms) | Median asynchronous finish (ms) |
| --- | --- | --- |
| Claude Code | 225 | 0 |
| Pylance | 217 | 151 |
| GitLens | 112 | 325 |
| Python | 105 | 230 |
| Python Environments | 41 | 79 |
| Python Debugger | 28 | 1 |

These are extension activation timings, not additional blocking startup delays. Activations overlap and some run after the workbench is ready; do not add this column to workbench readiness. PowerShell did not activate in this Python-first workload, so this measurement does not cover opening a PowerShell script first.

## Process memory snapshots

| Variant | Private committed memory (MiB) | Processes |
| --- | --- | --- |
| Built-in extensions only | 1284.7 | 8 |
| Previous six base extensions | 1515.9 | 11 |
| Current twelve base extensions | 2493.5 | 29 |
| Current profile with Claude disabled | 2315.6 | 18 |
| Current profile with Python's four extensions disabled | 1565.2 | 11 |

These are single follow-up snapshots after a five-second settling delay and native report capture, with the Startup Performance document open. They cover each isolated VS Code process tree and its language-service children. Process creation times were checked to exclude unrelated processes with recycled parent PIDs. Private committed memory is not physical RAM or steady-state usage; child processes may still be starting or exiting. The component comparisons suggest Python's language services account for most of the observed increase, but the differences are not additive guarantees.

The full profile added about **978 MiB of private committed memory** over the six-extension snapshot. That is a material cost of the added functionality. The startup measurements provide no reason to remove the requested Python, PowerShell, or Claude integration; no further settings were changed on the strength of these small samples. Recheck memory on the real app workspace after indexing settles before making memory-specific changes.

## Evidence and repeat checks

Per-run values, raw native reports, and the capture harness are machine-specific and kept out of the repo; the medians above are the published summary.

For an interactive repeat, open the same folder and initial file, run **Developer: Startup Performance**, and compare the same variants using separate `--user-data-dir` directories and `--disable-extension <id>` flags. Use **Developer: Show Running Extensions** and **Help: Open Process Explorer** for the live workspace. Keep code loading, asynchronous activation, workbench readiness, and later indexing as separate measurements.

Source: [VS Code performance investigation](https://github.com/microsoft/vscode/wiki/Performance-Issues). The capture command and report fields were also checked against the installed VS Code implementation.
