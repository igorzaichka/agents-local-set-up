---
name: delivery-ops
description: Delivery engineering for the devops agent -- CI pipelines (fast honest merge signal, pinned actions, least privilege, OIDC), build-once/promote artifacts, containers (multi-stage, non-root, pinned base), IaC (plan review, state, guardrails, policy-as-code), environments + config/secrets by name, deployment strategies with rollback, feature flags, release/versioning.
---

# Delivery ops

Goal: every merge to main is releasable; every deploy is boring, observable and reversible in minutes.

Safety: read-only against real environments. Write config files; run only local/offline checks (lint, validate, plan against no remote state, local build, dry-run). Applying, pushing, deploying = the user's step.

## 1. CI pipeline

- Purpose: fast, honest merge signal. Same entry point locally and in CI (`tools/verify.sh <steps>` if the project has it), no CI-only logic.
- Stages: format/lint → build → unit test → integration → security (secrets, deps, SAST) → package. Fail fast; independent jobs in parallel; target ≤ ~10 min for the required set.
- Required checks actually gate merge (branch protection lists them); flaky test = bug with an owner, never auto-retry to green silently.
- Reproducible: pinned tool/runtime versions, lockfiles committed, hermetic steps, caches keyed on lockfile hash (cache = speed only, never correctness).
- Pipeline security: third-party actions/images pinned by full commit SHA / digest; `permissions:` minimal per job (default read); OIDC to cloud, no long-lived keys; no secrets to PR jobs from forks (`pull_request_target` + checkout of PR code = forbidden); untrusted input (`${{ github.event.* }}` titles, branch names) never interpolated into `run:` -- pass via env.
- Artifacts: build once, promote the same immutable artifact (digest) through environments; record provenance (commit, build id); SBOM where tooling exists.

## 2. Containers

- Multi-stage build; minimal runtime base (distroless/slim) pinned by digest; non-root `USER`; no build tools, package caches or secrets in the final layer (`--mount=type=secret` for build secrets).
- `.dockerignore` excludes `.git`, `.env*`, local artifacts. One process per container; `HEALTHCHECK` or orchestrator probes; graceful shutdown on SIGTERM.
- Tags immutable (version + digest); `latest` never deployed.
- Image scan before ship; decide gate vs warn by severity + fix availability; base image refreshed on a schedule.

## 3. Infrastructure as code

- Every change in git, reviewed as a plan diff (`terraform plan`, `pulumi preview`, `helm diff`, `kubectl diff`) -- the reviewer reads the plan, not just the code.
- Remote state with locking; never edit state by hand; secrets never in state outputs or vars files.
- Guardrails for irreversible ops: `prevent_destroy`/deletion protection on data stores; destroys/replacements called out in the plan summary.
- Modules small with typed inputs/outputs; provider + module versions pinned.
- Policy-as-code (OPA/Conftest/Checkov/tflint) on plans where available; policies tested.
- Environments = same code, different values (no per-env forks); drift detection scheduled.

## 4. Config + secrets

- 12-factor: config from env; one documented list of variables (`docs/ops/config.md`: name, purpose, default, required, secret yes/no) -- names only, never values.
- Secrets from a manager (vault/cloud secret store/CI secrets), injected at runtime; rotation path documented; never in images, logs, repo, CI logs (`::add-mask::`).
- Startup validates config (fail fast with the variable name, never the value).

## 5. Deploy + rollback

| Strategy | Use when |
|---|---|
| rolling | stateless, backward-compatible change |
| blue-green | instant switch/rollback needed, capacity for 2× |
| canary / progressive | risky change, real traffic metrics available; promote by SLO metrics, not timers |
| feature flag | decouple deploy from release; dark launch |

- Every deploy plan states: rollback trigger (metric + threshold), rollback command, max time to rollback, data implications.
- DB migrations: expand → migrate → contract; each step backward compatible with the previous app version; never destructive in the same release as the code that stops using the column. Backfills: rerunnable, bounded resumable chunks, never overwrite newer data (`behavior-testing` §3, if installed).
- Health gates: readiness before traffic; post-deploy smoke test; automatic halt on SLO burn (`reliability-ops` §3).
- Flags have an owner and removal date; stale flags = debt in the backlog.

## 6. Release

- SemVer for anything consumed by others; changelog from merged work (`CHANGELOG.md`); tag = artifact digest.
- Release checklist in `docs/ops/release.md`: gates green, migration plan, rollback tested, runbooks updated, alerts in place, comms sent.

## 7. Review checklist (CI/IaC/Dockerfile diffs)

Unpinned action/image · broad `permissions`/IAM wildcard · secret in file/log/arg · fork-PR secret exposure · expression injection · mutable tag deployed · root container · missing rollback path · destroy/replace in plan unexplained · env-specific fork · cache affecting correctness · CI step not reproducible locally.
