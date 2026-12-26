---
name: threat-modeling
description: Threat modeling for the security agent -- Shostack four-question frame, Mermaid data-flow diagram with trust boundaries, STRIDE per element, abuse cases, likelihood × impact rating, mitigations turned into testable requirements (AC/limits), threat model kept as code next to ARCHITECTURE.md.
---

# Threat modeling

Goal: find design flaws before code exists, and turn each mitigation into a requirement the pipeline tests.

## 1. Four questions (Shostack)

1. What are we working on? → scope + data-flow diagram (§2).
2. What can go wrong? → STRIDE per element (§3) + abuse cases (§4).
3. What are we going to do about it? → mitigate / eliminate / transfer / accept, per threat (§5).
4. Did we do a good job? → each mitigation traced to a test or control; review at the next design change (§6).

## 2. Data-flow diagram

Mermaid `flowchart`, from `ARCHITECTURE.md` containers + evidence in code (entry points, clients, stores):

    ```mermaid
    flowchart LR
      user(["User [external entity]"])
      subgraph tb1["Trust boundary: internet → app"]
        api["API [process]"]
      end
      subgraph tb2["Trust boundary: app → data"]
        db[("Orders DB [store]")]
      end
      user -->|"1 login + order (HTTPS, JWT)"| api
      api -->|"2 SQL (TLS, app role)"| db
    ```

- Elements: external entity, process, data store, data flow. Number flows; label with data + protocol + auth.
- Trust boundary wherever privilege, owner or network zone changes (internet, tenant, service account, third party, CI, admin plane, browser).
- Mark data classification on stores/flows: public / internal / confidential / personal / secret.

## 3. STRIDE per element

| Threat | Violates | Applies to | Ask |
|---|---|---|---|
| **S**poofing | authentication | entities, processes | can someone act as another user/service? |
| **T**ampering | integrity | flows, stores, processes | can data/code be modified in transit, at rest, in CI? |
| **R**epudiation | non-repudiation | entities, processes | can an action be denied for lack of audit trail? |
| **I**nformation disclosure | confidentiality | flows, stores, processes | leaks via responses, logs, errors, caches, side channels? |
| **D**enial of service | availability | processes, stores, flows | unbounded input, missing rate limit, expensive queries, retry storms? |
| **E**levation of privilege | authorization | processes | IDOR/BOLA, missing function-level checks, injection to code exec? |

Walk every element × applicable letter; record `none -- <why>` rather than skipping. Focus extra on boundary-crossing flows.

Also check: injection (SQL/command/template/prompt for LLM features), SSRF on outbound fetches, deserialization, supply chain (deps, CI, build), secrets handling, multi-tenancy isolation.

## 4. Abuse cases

`As an <attacker type>, I want to <malicious goal>, so that <gain>` → for each: entry point, precondition, steps, impact. Attackers: anonymous internet, authenticated user, other tenant, malicious insider, compromised dependency/CI, compromised third-party service. Abuse cases become `misuse` behaviours (`behavior-testing` §1, if installed).

## 5. Rate + respond

- Rating: likelihood (1-3: needs insider/chain · needs auth · anonymous+easy) × impact (1-3: minor · one user/data class · all users/secrets/RCE) → 1-9; ≥ 6 high, 3-4 medium, ≤ 2 low. Optional CVSS for confirmed vulns.
- Response: mitigate (control + requirement), eliminate (remove feature/data), transfer (provider), accept (owner + reason + review date; only low/medium).
- Mitigation → testable requirement: AC/behaviour (`misuse`/`failure`) or a `## Limits` row, or the project's own limits list (size, rate, count). Never "be secure".

## 6. Output (`docs/security/threat-model-<scope>.md`)

    Scope · Assets + classification · Assumptions · DFD · Threats table
    `T<n> | element/flow | STRIDE | description | L×I | response | mitigation → R/AC/limit/control | status`
    Abuse cases · Accepted risks (owner, review date) · Open questions · Last reviewed

Update when: new trust boundary, new external dependency, new data class, auth change, after a security incident.
