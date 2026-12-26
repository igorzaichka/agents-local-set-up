---
name: reliability-ops
description: SRE practice for the devops agent -- SLIs from user experience, SLO targets + error budget policy, symptom-based multi-window burn-rate alerts routed page/ticket/dashboard, observability (golden signals, structured logs, traces), runbooks that work without the author, incident response, blameless postmortems.
---

# Reliability ops

Goal: reliability is a number agreed in advance; humans are paged only when they must act, and they know what to do when paged.

Sources: Google SRE book + workbook (SLOs, burn-rate alerting, postmortems), golden signals, NIST-style incident phases.

## 1. SLIs + SLOs (`docs/ops/slo.md`)

- SLI = good events / valid events, measured where the user feels it (load balancer, client, synthetic probe), not CPU or "process up".
- Typical: availability (non-5xx share), latency (share of requests < threshold, e.g. p95/p99 bucket), freshness (data age < N), correctness (jobs producing valid output), throughput for pipelines.
- SLO = target over a rolling window (28/30 d), meaningfully below 100% (99.9% = 43 min/month). Start from current performance, tighten deliberately.
- Per SLO: `name | SLI definition (query) | target | window | owner | user journey`.
- Error budget = 1 - SLO. **Policy** written up front: budget spent → freeze risky releases, reliability work first, until back within budget; who can override.

## 2. Observability

- Golden signals per service: latency, traffic, errors, saturation (+ RED for requests, USE for resources).
- Structured logs (JSON): timestamp UTC, level, service, version, request/trace id, event name; no secrets/personal data; log levels meaningful (ERROR = needs attention).
- Traces across service hops (OpenTelemetry); propagate trace id.
- Dashboards: one per service, top row = SLOs + budget remaining, then golden signals, then dependencies.
- Every deploy annotated on dashboards (version, time).

## 3. Alerting (`docs/ops/alerts.md` + alert rules as code)

- Page only for symptoms that need a human now (SLO burn, user-facing outage); causes (CPU, disk, pod restarts) → ticket or dashboard unless they predict imminent user impact (disk full in < 4 h).
- SLO alerts = multi-window, multi-burn-rate (Google SRE workbook):

  | Severity | Burn rate | Long window | Short window | Budget used |
  |---|---|---|---|---|
  | page | 14.4 | 1 h | 5 min | 2% |
  | page | 6 | 6 h | 30 min | 5% |
  | ticket | 1 | 3 d | 6 h | 10% |

  Fire only when both windows exceed the rate (fast reset, few false positives).
- Each alert has: severity (page/ticket/info), owner/route, summary with impact in user terms, **runbook link** (no runbook → no page), dashboard link.
- Alert hygiene: every page actionable; alert that fired without action twice → tune or delete; review alert load per on-call shift.
- Alert rules live in the repo (Prometheus rules, cloud monitor IaC) and are tested where tooling allows (`promtool test rules`).

## 4. Runbooks (`docs/ops/runbooks/<alert-or-task>.md`)

An on-call engineer who never saw the code resolves it from the page alone.

    # <Alert name / task>
    Impact: <what users see>          Severity: <page|ticket>     Owner: <team/role>
    Triage (read-only first):
      1. <check> -- `<command or dashboard>` -- expected: <healthy value>
    Mitigate (reversible first: rollback, flag off, scale, failover):
      1. <step> -- `<command>` -- verify: <signal returns to normal>
    Escalate: <when + to whom>
    Rollback / undo: <exact steps>
    Known causes: <cause -- fix>
    Last verified: YYYY-MM-DD

Rules: commands copy-pasteable with placeholders (`<namespace>`), never real secrets or env-specific ids; each step has a verify line; destructive steps marked **DESTRUCTIVE** with a confirm step; read-only diagnosis before change; review runbooks after each incident and on a schedule (stale `Last verified` > 6 months → ticket).

## 5. Incident response (`docs/ops/incident.md`)

- Roles: incident commander (owns decisions), ops/fixer, comms. One IC.
- Order: declare + severity → mitigate first (what changed? → roll back / flag off) → communicate on a fixed cadence → resolve → postmortem. Mitigated ≠ closed.
- Severity table: SEV1 (major user impact, page all) … SEV3 (minor, business hours) with response times.
- Comms template: impact, scope, start time, current action, next update time.

## 6. Postmortems (`docs/ops/postmortems/YYYY-MM-DD-<slug>.md`)

Blameless; required for SEV1/2 or budget burn > 20% in one event.

    Summary · Impact (users, duration, budget consumed) · Timeline (UTC, facts) ·
    Detection (how, how fast; did the alert work?) · Contributing factors (several, systemic) ·
    What went well / poorly / lucky · Action items (owner, due, ticket; prevent / detect / mitigate)

Action items tracked to done (if the project has a backlog: `followup` label via backlog-refinement). Repeat factor across postmortems → architecture/ADR topic.

## 7. Readiness checklist (new service / major change)

SLOs defined + dashboards · burn-rate alerts with runbooks · structured logs + trace ids · health/readiness probes · rollback tested · capacity/limits known (`plan.md` `## Limits`, if used) · backups + restore tested (RPO/RTO) · on-call owner named · dependency failure behaviour documented.
