# GOAL

Validate every decision against this file. Conflict → goal wins.

## Goal

slugkit turns arbitrary user text into short, predictable, URL-safe slugs.

## Pillars

- **Predictable.** Same input → same slug; every rule is a unit test.
- **Bounded.** Every input size and output length has a registered limit.

## Anti-goals (never)

- Third-party dependencies; locale-dependent output.

## Decision test (all yes)

1. Does it keep slugkit stdlib-only and deterministic?

## Success

- All behaviours green; `tools/verify.sh all` passes.
