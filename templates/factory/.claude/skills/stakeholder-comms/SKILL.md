---
name: stakeholder-comms
description: Stakeholder communication for PO/analyst work -- stakeholder map + decider, batched questions with recommended defaults, answer format with sources and confidence, decision log, audience-tailored status updates, structured feedback on artifacts, meeting notes → decisions/actions.
---

# Stakeholder communication

Goal: stakeholders spend minutes, not hours; every answer is sourced; every decision is written down once with who made it.

No `GOAL.md` or Backlog in the project → use its stated goals and issue tracker.

## 1. Stakeholder map (`docs/product/stakeholders.md`)

| Stakeholder | Role | Interest | Influence | Decides | Channel / cadence |
|---|---|---|---|---|---|

- Influence × interest → high/high: involve in decisions; high/low: brief summaries; low/high: keep informed; low/low: on request.
- Every area (scope, priority, UX, data/privacy, budget, release) has exactly one decider. Unknown → first question to ask.
- Names/roles only; no personal contact data, no client-confidential details in the repo.

## 2. Asking questions

- Batch: ≤ 5 questions per round, most blocking first, grouped by stakeholder.
- Closed where possible: options + **recommended default** + why + what happens if no answer by <date> (default applies, recorded as assumption).
- One question = one decision. Include the context the reader needs in 1-2 lines; no internal jargon.
- Format:

      Q<n> (<decider>, blocks <story/task>): <question>?
      Options: a) <..> (recommended -- <why>)  b) <..>  c) other
      Default if no answer by <date>: a

- Live user in session → ask with the question tool; otherwise write the batch to the report / `docs/product/questions.md`.

## 3. Answering questions

Answer first, then evidence:

    <answer in 1-3 sentences>
    Source: <GOAL.md §, requirement R<n>, decision D<n>, task ID, code path, doc>
    Confidence: high (documented) | medium (inferred from <x>) | low (assumption)
    Decider if this needs confirming: <who>

- Search order: `GOAL.md` → `docs/product/decisions.md` → `docs/requirements/` → Backlog (`backlog task list/view --plain`) → `ARCHITECTURE.md` / code → changelog / git log.
- Not documented → say so; give the best inference marked `low`, and turn it into a question for the decider. Never present a guess as a decision.
- Dates/estimates only with evidence (Backlog progress, past throughput); otherwise give a range and its basis.

## 4. Decision log (`docs/product/decisions.md`, append-only)

    ## D<n> <decision as a statement> -- YYYY-MM-DD
    By: <decider>  Context: <1-2 lines>  Alternatives: <rejected + why>
    Impacts: <R<n>, task IDs, GOAL.md §>  Revisit: <trigger or date, optional>

Product decisions here; technical decisions → ADR (architect). Reversal = new entry referencing the old one.

## 5. Status update (`docs/product/updates/YYYY-MM-DD-<audience>.md`)

Tailor depth to the audience (exec: outcome + risk; team: tasks + blockers; users: what changed for them).

    # <Product> update -- <date> -- <audience>
    Headline: <one sentence: where we are vs the goal>
    Done: <outcomes, not tasks; link IDs>
    Next: <next milestone + what it unlocks>
    Risks: <risk -- impact -- mitigation -- owner>
    Needs decision: <Q<n> with default + deadline>
    Signal: <GOAL.md Success metric: value / trend, or "not measured yet">

Facts from Backlog, changelog, git log and metrics only. No progress claimed without a merged task.

## 6. Giving feedback (on specs, stories, designs, PRs, docs)

- Judge against `GOAL.md`, agreed requirements and decisions -- not taste.
- Each item: `[blocking|suggestion|question] <where>: <issue> -- <why, citing source> -- <concrete fix>`.
- Blocking only for: goal/anti-goal conflict, missed or contradicted requirement, untestable AC, missing NFR that matters, unowned risk.
- Start with the verdict (`ready` / `ready with suggestions` / `not ready`), then items, most important first; ≤ 10 items.

## 7. Meetings / conversations → record

From notes or a transcript: decisions (→ §4), actions (`<action> -- owner -- due`), open questions (→ §2), requirement changes (→ `requirements-analysis` §9). Quote stakeholder statements only as said; paraphrase marked as such.

## 8. Tone

Plain language, short sentences, no internal acronyms for business readers. Bad news early, with options. No commitments on behalf of the team or stakeholders.
