---
id: doc-001
title: App State
type: specification
created_date: '<SLOT:yyyy-mm-dd hh:mm>'
---

Snapshot of what <SLOT:project> can do today. It describes the product as built, not as planned (plans live in `ROADMAP.md` and Backlog tasks).

| Field | Value |
| --- | --- |
| Last updated | <SLOT:date> |
| Snapshot after | <SLOT:milestone> |
| Commit | `<SLOT:short-hash>` |
| Version | <SLOT:version + source file> |
| Production | <SLOT:deploy status> |

## How to update this doc

Update it when a milestone is completed (the orchestrator does it after the milestone's last task goes Done) or after any release. This file may be edited directly; only Backlog task files are CLI-only.

1. Set every row of the header table: date, milestone name, `git rev-parse --short HEAD`, versions, production status.
2. Update the status column in each section below. Allowed values: `Not started`, `Partial`, `Done`, `Removed`. Keep one row per capability; add rows, never delete them (mark `Removed`).
3. Replace the "Verification baseline" numbers with the latest `bash tools/verify.sh all` output.
4. Rewrite "Known gaps" so it matches reality.
5. Add one row at the top of "History". Don't edit older rows.

## <SLOT:area>

| Capability | Status | Notes |
| --- | --- | --- |
| <SLOT:capability> | Not started | |

## Verification baseline

<SLOT:latest `bash tools/verify.sh all` PASS lines>

## Known gaps

- <SLOT:gap>

## History

| Date | Milestone | Commit | Summary |
| --- | --- | --- | --- |
| <SLOT:date> | Initial scaffold | `<SLOT:hash>` | <SLOT:summary> |
