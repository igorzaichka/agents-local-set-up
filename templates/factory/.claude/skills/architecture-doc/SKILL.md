---
name: architecture-doc
description: Architecture docs as code -- ARCHITECTURE.md (bird's-eye + codemap + invariants) with Mermaid C4-style context/container/component views, sequence/state/ER diagrams, ADRs (docs/adr/), drift check against the code. Used by the architect agent.
---

# Architecture docs as code

Goal: a newcomer (human or agent) understands where things live, how they talk and which rules must hold -- in minutes, from Markdown that renders on GitHub/GitLab and changes in the same commit as the code.

Sources: matklad "ARCHITECTURE.md" (short, stable, codemap + invariants), C4 model (levels by audience), arc42 (section mapping), ADRs (Nygard/MADR).

## 1. Files

| Path | Content | Changes |
|---|---|---|
| `ARCHITECTURE.md` (repo root) | §2 layout, ≤ ~300 lines | when structure/boundaries change, not per feature |
| `docs/architecture/<view>.md` | optional deeper views (one component, one flow) when a diagram would break the §3 size cap | with that component |
| `docs/adr/NNNN-<kebab-title>.md` | one decision each, §5 | never edited after `Accepted`; superseded by a new ADR |

Document what is stable. Volatile detail (fn names that churn, line numbers, counts) rots → leave to the code. Name symbols so they can be grepped (`OrderService`, `src/billing/`), don't link to lines.

## 2. ARCHITECTURE.md layout

Sections in order; omit one only with `none -- <why>`.

1. **Purpose** -- 2-4 sentences: what the system does, for whom, what it is not.
2. **Context** (C4 L1, arc42 §3) -- system as one box, people + external systems around it. Diagram.
3. **Containers** (C4 L2, arc42 §5 L1) -- deployable/runnable units and stores. Diagram + table `container | tech | responsibility | owns data`.
4. **Components** (C4 L3) -- only for containers whose insides are non-obvious; one diagram per container, else skip. Never C4 L4 (code) diagrams: the code is the L4 view.
5. **Codemap** -- dir/module → role, entry points, where to start reading. Bullets, not a tree dump.
6. **Key flows** (arc42 §6) -- ≤ 3 critical runtime paths (happy path of the core use case, the riskiest failure path). `sequenceDiagram` each.
7. **Data & state** -- `erDiagram` if persistent state; `stateDiagram-v2` for every entity with a lifecycle (invalid transitions named).
8. **Deployment** (arc42 §7) -- only if more than one runtime/host. Flowchart.
9. **Invariants & boundaries** -- rules the code must keep, incl. absences: dependency direction (`core` imports no I/O), who may write which store, what never crosses a boundary (secrets, raw outside data). Each rule checkable by grep/import scan.
10. **Cross-cutting** -- errors, config, logging, security, limits (point to `docs/limits.md`, the app register, if the project has one; architecture sets the app-level envelope there: latency/throughput/memory/concurrency/retention targets from NFRs + SLOs), testing seams.
11. **Decisions** -- ADR index: `NNNN title -- status`.
12. **Risks & debt** -- known weak spots, 1 line each.

## 3. Mermaid rules

| View | Diagram | Why |
|---|---|---|
| context / container / component | `flowchart` with C4 `classDef` (below) | renders everywhere, auto-layout; Mermaid `C4Context`/`C4Container` are experimental, layout only by statement order |
| runtime flow | `sequenceDiagram` | messages, `alt` for failure branch, `par` for concurrency |
| lifecycle | `stateDiagram-v2` | |
| data | `erDiagram` | |
| deployment | `flowchart` + `subgraph` per host/zone | `architecture-beta` is beta (syntax may break) |

Use native `C4Context`/`C4Container` only if the project already does.

C4 flowchart skeleton:

    ```mermaid
    flowchart LR
      user(["Customer<br/>[person]"]):::person
      subgraph sys["Shop [software system]"]
        web["Web app<br/>[TypeScript, React]<br/>catalog, checkout UI"]:::container
        api["API<br/>[Python, FastAPI]<br/>orders, pricing"]:::container
        db[("Orders DB<br/>[PostgreSQL]")]:::store
      end
      pay["Payment provider<br/>[external]"]:::external
      user -->|"browses, orders (HTTPS)"| web
      web -->|"JSON/HTTPS"| api
      api -->|"SQL"| db
      api -->|"charge (REST)"| pay
      classDef person fill:#08427b,color:#fff,stroke:#052e56
      classDef container fill:#1168bd,color:#fff,stroke:#0b4884
      classDef store fill:#1168bd,color:#fff,stroke:#0b4884
      classDef external fill:#999,color:#fff,stroke:#6b6b6b
    ```

Rules:

- ≤ ~15 nodes per diagram; more → split by container or move to `docs/architecture/`.
- Node label = name + `[type/tech]` + responsibility (≤ ~50 chars). Edge label = specific verb + protocol/format ("publishes OrderPlaced (Kafka)", never bare "uses"). Unlabelled edge only inside a trivially obvious group.
- Edges one-directional (request direction); two-way talk = two labelled edges. Node ids descriptive (`orderApi`, not `s1`).
- One abstraction level per diagram; don't mix containers and classes.
- Level by audience: execs/product → context; architects/devs → + containers + key components; ops → containers + deployment. Context + container suffice for most systems; components only where they add insight.

C4 modelling mistakes (reject in review of an existing doc too):

- container = separately deployable/runnable unit or data store; component = part inside one container. Don't swap them; never invent levels ("sub-component").
- shared library / package = not a container; show it inside the components that use it, or omit.
- message broker: one node per relevant topic/queue, not a single "Kafka" box hiding the flows.
- microservices: one team owns them → each service + its DB are containers in one system; many teams → each service becomes its own software system.
- don't drop type/tech labels to "simplify" -- they are the point.
- Every node/edge in an as-is diagram exists in the code/config (§4). Proposed parts: dashed edge `-.->` and `(planned)` in the label.
- Syntax hygiene: quote labels with `()[]{}:,;`; node ids `[a-z][a-zA-Z0-9_]*`, never `end`/`graph`/`subgraph`; `<br/>` for line breaks; no inline `style` (use `classDef`); no click/JS.
- Prose under each diagram: 1-3 lines on what to notice. A diagram without a reason to exist → delete it.
- Validate: `mmdc` on PATH → render each block (`mmdc -i <file> -o $TMP/x.svg`); render error = fix. Not installed → re-read each block against these rules; report `mermaid not render-checked`.

## 4. Evidence (as-is docs)

Derive from the code, never from names or the README alone:

- containers: build files, Dockerfiles, compose/k8s/IaC, process entry points;
- edges: imports, HTTP/RPC clients, queue topics, DB connection config, env var names;
- externals: SDK deps, base URLs in config;
- invariants: import scan (who imports whom), write sites per store.

Unverified claim → mark `(unverified)` or drop. Contradiction between code and existing doc → code wins; note it in the report.

## 5. ADR format

`docs/adr/NNNN-<title>.md`, numbers never reused:

    # NNNN <Decision as a statement>
    Status: Proposed | Accepted | Superseded by NNNN | Deprecated
    Date: YYYY-MM-DD
    ## Context      -- forces, constraints, what triggered it
    ## Decision     -- what we do, in active voice
    ## Alternatives -- each option + why not (≥ 1 real alternative)
    ## Consequences -- good, bad, follow-up work; what it makes hard later

One decision per ADR. Write one for: new container/store/external dependency, dependency-direction change, cross-cutting pattern (auth, error model, messaging), anything costly to reverse. Not for reversible local choices.

## 6. Drift check

For each diagram node/edge, codemap path and invariant: verify against §4 sources. Output table `item | status (ok/stale/missing/violated) | evidence`. New container/external in code with no node → `missing`. Invariant broken in code → `violated` (a code bug, not a doc fix).

Limits drift (`docs/limits.md`, if present): each row → constant exists with that value, enforced at the named point, `Test` names a passing test. Constant/guard in code with no row → `missing`. Value or test mismatch → `violated`.
