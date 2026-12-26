---
name: structured-docs
description: Non-prose documentation -- user flows, content/reference tables, lists, arrows, Mermaid diagrams -- written caveman-ultra terse, then checked with a fact ledger so no action, condition, actor, limit or negation is lost. Preloaded by technical-writer.
---

# Structured docs

Goal: reader finds the action in seconds; every fact from the source survives compression. Structure carries the meaning, words only label it.

## 1. Pick the form (structure before words)

| Content shape | Form |
|---|---|
| Linear steps, one actor | Numbered list, imperative verb first |
| Steps across actors / systems | Flow table (§3) or `sequenceDiagram` |
| Branching, decisions, retries | `flowchart` with diamond questions, or decision table |
| Lifecycle of one thing | `stateDiagram-v2` + transition table |
| Items × attributes (screens, fields, errors, config, roles, limits) | Table |
| Hierarchy, navigation, menu | Nested list (≤ 2 levels) or tree block |
| Cause → effect chain | Arrows: `A → B → C` |
| Rule set, permissions | Matrix table (role × action → ✓/✗) |
| Data model | `erDiagram` or field table |

Two forms fit → use the one with fewer words. No paragraphs: one ≤ 15-word purpose fragment per section max. Rationale ("why") → `Why:` fragment in a cell/step, never a sentence.

## 1a. Actionable (no water)

Every item answers one of: **what do I do** / **what happens** / **what is the limit** / **what if it fails**. Item that answers none → delete.

- Steps hold actions only. Constraints (limits, validation rules, quotas, TTLs) → rules table next to the steps; step points to it (`Enter password (rules ↓)`). "X must be ≥ N" as a numbered step = wrong form.
- Step = `<verb> <exact object>` (+ `→ <visible result>`). `Click`Save``, not "Saving is possible via the button".
- Name the actor when it is not the reader: `System:`, `Admin:`, `Job:`.
- Concrete over abstract: exact label, value, path, command, error text. "relevant settings" / "appropriate value" / "etc." = missing fact → find it or mark `unverified`.
- Every failure the source mentions → recovery action (`Recovery` column or `→ fix:`). Dead end without recovery = gap → report.
- Sentence test: line with subject + verb + object + second clause = prose → split into steps/cells or arrows.
- Mechanical gate, if the project has it: `python tools/docs/doc_lint.py <doc> --source <original>` → `violations: 0`. False positive (verbatim term not in backticks) → put it in backticks/quotes, don't reword meaning away.

## 2. Caveman ultra

Drop: articles, filler (just/really/basically/simply), hedging (might/maybe/perhaps), pleasantries, restated headings, transitional phrases, passive voice where actor is known.

Use: fragments, `→` for cause/sequence, `/` for alternatives, `+` for "and also", `:` for "is defined as", abbreviations (config, auth, req, res, DB, env, fn, err, msg, val). Unknown or project abbreviation → `Glossary` table at top on first use.

**Never drop (meaning carriers):**

- Negation and exclusivity: not, never, no, only, except, unless, without.
- Modality: must / should / may / cannot. Keep the strength; `must` ≠ `should`.
- Conditions and triggers: if, when, after, before, until, on <event>.
- Actor: who does it (user, admin, system, job, external service).
- Numbers, units, limits, ranges, defaults, timeouts, inclusive/exclusive bounds (`≤` vs `<`).
- Quantifiers and scope: all / any / each / first / last / at least one.
- Order: numbered when order matters, bullets only when it does not.
- Exact strings: UI labels, error messages, commands, paths, field names in backticks, verbatim.

## 3. Formats

**User flow** (file per journey):

    # <Journey> flow
    Actor: <who>. Goal: <outcome>. Entry: <screen/route/trigger>. Exit: <success state>.
    ```mermaid
    flowchart TD
      A[Open login] --> B{Credentials valid?}
      B -- yes --> C[Dashboard]
      B -- no, < 5 tries --> A
      B -- no, 5th try --> D[Locked 15 min]
    ```
    | # | Actor | Action | System res | Next / branch |
    |---|---|---|---|---|
    | 1 | User | Submit email + password | Validate | valid → 2 / invalid → 1 + `Wrong email or password` |
    Errors / edge cases: table `Case | Trigger | User sees | Recovery`.
    Source: <file:line of routes/handlers/screens>.

**Tables**: header = nouns; one fact per cell; same unit per column (unit in header: `Timeout (s)`); ≤ 7 columns (more → split or transpose); sort by flow order, then frequency, then alpha; empty cell = `—` defined in a note (`— = not applicable`); booleans ✓/✗.

**Lists**: parallel grammar; one action per step; ≤ 9 items per level, ≤ 2 levels; verb first for steps, noun first for inventories.

**Arrows**: one direction per chain; branch with `?`: `token valid? → yes: proceed / no: 401`. Never mix `→` meanings in one chain (sequence vs cause): pick one, state it if unclear.

**Mermaid**: ≤ ~15 nodes per diagram (more → split by sub-flow); node = verb + object; decision node = question; every edge out of a decision labelled with its condition; same names as UI/code; render-check with `mmdc` when present, else check syntax by reading and report `not render-checked`.

## 4. Meaning validation (mandatory, every write)

1. **Ledger before writing.** From the source (prose doc, code path, request) list atomic facts as `F<n>: <actor> | <action> | <object> | <condition> | <result/limit> | <origin>`. One fact = one thing that can be true or false. Numbering fixed once written: no splits, merges or renumbering later; code-only facts get `C<n>`; reported totals = ledger row counts. Origin = `doc` / `code file:line` / `inferred (from F<a>+F<b>)`. Inferred fact in the output → tag `(inferred)` inline; never presented as verified. `compress` → copy original to `.verify-logs/tw/<slug>.orig.md` (project without `doc_lint.py`: any temp file) first (lint `--source` + ledger reference).
2. **Write** per §1-§3.
3. **Map.** Each `F<n>` → where it lives in the output (row, step, edge, cell). Unmapped → add it, or record it in `Dropped` with reason (pure fluff, duplicate of F<m>, out of scope).
4. **Back-translate.** Read each output item back as one plain sentence. Compare to its ledger fact on: actor, action, object, condition, negation, modality, number/unit/bound, order, quantifier. Any mismatch → fix the output, not the ledger.
5. **Ambiguity pass.** Fragment that reads two ways (who acts? before or after? inclusive?) → add the missing word back. Terseness never beats a correct reading.
6. **Lint.** `doc_lint.py` (if the project has it) → `violations: 0`; record `words: before → after`. Compression < 20% on a prose source → look for remaining prose.
7. **Verdict.** `meaning: <kept>/<total> facts preserved`, `Dropped: F<n> (<reason>)`, `inferred: F<n> list`, lint line (or `lint: not available`). Any fact changed or lost without a reason, or untagged inference = not done.

Ledger stays out of the doc: put it in the report (or `docs/.ledger/<slug>.md` when the user asks to keep it).

## 5. Drift check (`check`)

Per doc: flows vs routes/screens/handlers, tables vs config/schemas/enums/error catalogs, labels vs UI strings. Report `Doc says | Code says (file:line) | Fix`. Edit only when asked.
