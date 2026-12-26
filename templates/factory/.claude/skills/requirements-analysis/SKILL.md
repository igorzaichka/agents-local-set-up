---
name: requirements-analysis
description: Requirements engineering for PO/analyst work -- elicitation (example mapping, 5 whys, job stories), requirement + story formats, INVEST, testable AC mapped to behaviour categories, NFR checklist with measurable targets, ambiguity smells, story splitting, prioritisation (MoSCoW/WSJF), Definition of Ready, traceability, change control.
---

# Requirements analysis

Goal: every requirement is traceable to `GOAL.md`, testable, and small enough for one Backlog task -- so `intake` turns AC into behaviours without guessing.

Lifecycle: discover → elicit → analyse → specify → validate → manage change. Skip none; loop back when validation finds a gap.

No `GOAL.md`, Backlog or `intake` stage in the project → use its stated goals, issue tracker and test author; skip `Touches:` and `.speckit`.

## 1. Discover

- Problem before solution: who has which problem, how they solve it today, what it costs. "Build X" → ask what outcome X serves (5 whys, stop at a `GOAL.md` pillar or a business outcome).
- Stakeholders + decider per area (`stakeholder-comms` §1).
- Scope line: in / out / later. Out-of-scope is written down, not implied.
- Check `GOAL.md` anti-goals and decision test first; conflict → flag, don't specify around it.

## 2. Elicit

- **Example mapping** per story: rules (blue), examples per rule (green), open questions (red). Many reds → not ready; many rules → split.
- Ask for concrete examples, not abstractions: "show me last week's case", "what number exactly", "what happens on the 101st?".
- Job story when the actor's context matters: `When <situation>, I want <motivation>, so I can <outcome>`.
- Probe each category: happy path, limits (caps, quotas, windows, sizes), misuse (bad/duplicate/out-of-order input), failure (dependency down, slow, garbage), permissions (who may / may not), data lifecycle (create, change, retain, delete, export).
- **Decision table** when ≥ 2 conditions combine (role × state × plan…): rows = condition combinations, column = outcome. Check every combination present, no two rows conflicting or overlapping; each row → one AC. Gaps → questions.
- **CRUD gap check** per entity: who creates, reads, updates, deletes/archives it; missing op → question or explicit `out of scope`.
- **Story map** for a new product/epic: backbone of user activities left→right, stories under each, first horizontal slice = walking skeleton release.
- Transcript/notes as source → each extracted item cites its passage (`Source: <file> "<short quote>"`); no source → it's an assumption.
- Clarify first: ask only questions whose answer changes the result; otherwise pick a sensible default and state it as an assumption.
- Questions batched per `stakeholder-comms` §2. Never fill a gap with an invented stakeholder answer; record an assumption instead (§8).

## 3. Specify

Requirement (stable ID, in `docs/requirements/<topic>.md`):

    - R<n> [must|should|could] <actor> can <capability> so that <outcome>. Source: <stakeholder/doc>. Goal: <pillar>.

User story (one per Backlog task):

    As a <role>, I want <capability>, so that <benefit>.
    AC1 Given <state>, When <action>, Then <observable outcome>
    AC2 ...

AC rules:

- Observable outcome only (value shown, state stored, message sent, status code, time bound) -- never "works", "is handled", "user-friendly".
- Cover the categories that apply: `happy`, `limit` (state the number and the over-limit outcome), `misuse`, `failure`. `intake` maps them 1:1 to `B<n>` behaviours (`behavior-testing` §1).
- Concrete values, from examples; ranges with both ends.
- One behaviour per AC; ≤ ~8 AC per story, else split.

**INVEST** check per story: Independent, Negotiable, Valuable (names its user benefit), Estimable, Small (one task, ~≤5 files), Testable (every AC passes the rules above).

## 4. Non-functional requirements

Ask each; write a measurable target or `n/a -- <why>`:

| Quality | Measurable form |
|---|---|
| performance | p95 latency ≤ X ms at Y req/s; job finishes ≤ Z min |
| capacity / limits | max items, sizes, rates (feeds `plan.md` `## Limits`) |
| reliability | availability %, RPO/RTO, retry/idempotence rule |
| security | authn/authz rule per role, data classification, secret handling |
| privacy / compliance | personal data fields, retention days, deletion/export, legal basis |
| accessibility | WCAG 2.2 AA (or stated level) for UI |
| usability | task completion in ≤ N steps; error message tells the fix |
| compatibility | browsers/OS/versions, API backward-compat rule |
| observability | which events are logged/metered; alert condition |
| maintainability / cost | budget, licence limits, supported runtime |

## 5. Ambiguity smells → rewrite

| Smell | Example | Fix |
|---|---|---|
| vague adjective | fast, simple, robust, intuitive | number + condition |
| open list | etc., and so on, such as | full list or rule |
| no actor | "the report is generated" | who/what triggers it |
| and/or | "export CSV and/or PDF" | separate requirements |
| universal | always, never, all | confirm; add the exception cases |
| hidden time | "recent", "daily" | window + timezone + boundary |
| TBD / later | | open question with owner + date |
| solution as requirement | "use Redis" | outcome; tech choice → architect/ADR |

## 6. Split patterns (in order of preference)

Workflow steps · business-rule variations · happy path first, unhappy later · data/input variations · operations (create/read/update/delete) · role · interface (API before UI) · defer performance (make it work, then fast) · spike (time-boxed research story with a question as its outcome). Never split into technical layers (DB story, API story, UI story) unless each delivers observable value.

## 7. Prioritise

- Scope: MoSCoW against `GOAL.md` pillars. A `must` that serves no pillar → challenge it. `must` > ~60% of effort → no contingency; push back.
- Kano when unsure what delights vs what is expected: basic (absence = complaint) before performance before delighters.
- Order: WSJF = (user value + time criticality + risk reduction) / size, 1-10 relative scales; or RICE when reach is measurable. Show the numbers, they make the argument reviewable.
- Unblockers and risk reducers first (riskiest assumption → earliest slice).

## 8. Validate + Definition of Ready

Requirement quality check, each R<n>: clear (one reading), complete (actor, trigger, outcome, limits), consistent (no conflict with other R/D/GOAL), testable, traceable (source + pillar), feasible (architect flag if unsure), necessary (drop it → someone loses value?). Kinds kept apart: business (why) / stakeholder (who needs what) / functional (what) / non-functional (how well).

Confirm with the decider by presenting back: examples/scenarios walked through, prototype or mock for UI, not just the prose.

Story is **ready** when: INVEST passes; every AC passes §3 rules; NFRs applicable to it stated; no red questions open (or each has an explicit assumption + owner); deps named; `Touches:` guess possible; decider agreed (or proposal marked `Proposed`).

Assumptions: `A<n> <assumption> -- risk if wrong -- owner to confirm`. Unconfirmed assumptions stay visible in the requirements doc and the task description.

## 9. Traceability + change

Chain: `GOAL.md` pillar → `R<n>` → story/Backlog task → `AC<n>` → `B<n>` → test. Requirements doc keeps a table `R<n> | stories/tasks | status`.

Change: never silently edit an agreed requirement. Append `Changed YYYY-MM-DD: <old> → <new> -- <why>, by <decider>`; list impacted tasks/tests; loosening a done task's AC → that task needs a `Supersedes:` path (`.speckit/TEMPLATES.md`).
