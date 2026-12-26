---
name: security-audit
description: Defensive code + supply-chain audit for the security agent -- recon first, OWASP Top 10 / API Top 10 checklist, secrets, dependencies (CVE reachability, lockfiles, pinning), CI/CD and container config, refutation pass per finding, severity capped at demonstrated impact, suppressions with reason + expiry, findings report.
---

# Security audit

Goal: few, real, fixable findings with evidence -- not a scanner dump.

Scope: defensive review of this repo only. No live exploitation, scanning of hosts or third-party systems, or credential use; offensive testing only with explicit written authorization from the user naming the target.

## 1. Recon first

- Map attack surface from code: entry points (HTTP routes, CLI args, queue consumers, webhooks, file uploads, scheduled jobs), authn/authz middleware, outbound calls, stores, secrets loading, admin paths. Reuse `ARCHITECTURE.md` + `docs/security/threat-model-*.md`.
- Note frameworks + versions (their safe defaults matter).

## 2. Code checklist (OWASP Top 10 2025 / API Top 10)

| Area | Look for |
|---|---|
| broken access control | missing authz per object (IDOR/BOLA) and per function (BFLA); tenant id from client; mass assignment |
| injection | string-built SQL/shell/LDAP/template; `eval`; unsafe deserialization; prompt injection into tool-using LLM calls |
| auth + session | weak password/token handling, missing expiry/rotation, JWT `alg` confusion, no rate limit on login/reset |
| crypto | home-made crypto, MD5/SHA1 for passwords, static IV/nonce, non-CSPRNG tokens, TLS verify disabled |
| data exposure | secrets/personal data in logs, errors, responses, URLs; verbose stack traces; over-fetching APIs |
| SSRF + outbound | user-controlled URLs without allowlist; redirects followed to internal ranges |
| resource limits | unbounded body/upload/query/pagination; regex DoS; missing timeouts (cross-check `## Limits`, if any) |
| misconfiguration | debug on, permissive CORS, missing security headers, default creds, open admin |
| integrity | unsigned updates/webhooks, missing HMAC verification, CSRF on cookie auth |
| logging | security events (login fail, authz deny, admin action) not logged; logs injectable |

## 3. Secrets

- Scan working tree + history (`tools/verify.sh security` if the project has it, gitleaks/trufflehog if installed); also CI files, Dockerfiles, IaC vars, test fixtures, agent configs (`.claude/`, `.mcp.json`).
- Confirm key type before rating; **redact values** in every output (first 4 chars + `…`). Live secret → report as critical with "rotate first, then purge history" -- rotation is the user's step.

## 4. Dependencies + supply chain

- Run the ecosystem's offline-capable audit if installed (`npm audit`, `pip-audit`, `cargo audit`, `osv-scanner`, `dotnet list package --vulnerable`, `govulncheck`).
- For each CVE: reachable from our code? (call path / feature used) → reachable = real; else lower severity, note why. Fix = minimal version that resolves it; check transitive overrides don't break peers.
- Lockfile committed and used in CI (`npm ci`, `--frozen-lockfile`, `--require-hashes`); no install scripts from untrusted packages; registry/source not redirected; new deps justified (maintained, licence ok).
- MCP servers, plugins, hooks and agent packages referenced by config: pinned to an exact version, commit or image digest. A mutable reference (`@latest`, bare package name, range, branch, image tag) is a finding: the code can change after approval.
- Read agent configuration as executable code: hooks and their commands, `ANTHROPIC_BASE_URL` or other endpoint overrides in settings, `enableAllProjectMcpServers`, MCP server commands, broad `allow` rules.
- CI/CD (with `delivery-ops` §1): actions pinned by SHA, minimal `permissions`, no fork-PR secret exposure, no expression injection, OIDC over long-lived keys.
- Containers/IaC: root user, unpinned base, public buckets, wildcard IAM, open security groups, unencrypted stores.

## 5. Findings discipline

- **Refutation pass** per finding: try to prove it false (framework auto-escapes? authz upstream? input never user-controlled?). Survives → keep; else drop.
- Severity capped at **demonstrated** impact with a concrete path (source → sink, file:line). Theoretical only → `low` / `info`.
- Severity: critical (RCE, auth bypass, live secret, cross-tenant data) · high (exploitable data exposure/priv-esc with preconditions) · medium (defence gap with realistic path) · low/info (hardening).
- Suppression (scanner false positive / accepted risk): in the tool's ignore file with reason + owner + expiry date; never blanket ignores.
- No duplicates: one finding per root cause, all locations listed.

## 6. Report (`docs/security/audit-YYYY-MM-DD.md`)

    Scope + commit · Method (checks run, tools PASS/FAIL/not installed) · Summary counts by severity
    `F<n> | severity | category (OWASP/CWE) | location file:line | evidence (redacted) | impact | fix | test to add`
    Accepted risks · Follow-ups

Each fix comes with the test that proves it (`misuse`/`failure` behaviour). Findings go to the backlog as stories (analyst / backlog-refinement; no backlog → the report only), never fixed by the auditor.
