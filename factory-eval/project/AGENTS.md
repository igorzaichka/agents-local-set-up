# slugkit

Demo library for the dark-factory recording: stdlib-only Python, `src/slugkit/`, tests in `tests/` (unittest).

## Commands

- verify: `tools/verify.sh` (format build test); `tools/verify.sh all`; `tools/verify.sh test-touched`
- format: `ruff format src tests`
- tests import `slugkit` directly; `verify.sh` runs them with `PYTHONPATH=src`

## Workflow

- Features run through the pipeline: `Use the orchestrator agent to run <DEMO-ID>`.
- Test first; small diffs; show command output before claiming done.

## Communication

Terse: fragments, no preamble, answer first.
