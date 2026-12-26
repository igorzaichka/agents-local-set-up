# Toolkit

Skills and agents are for work outside the factory, on any stack. Scripts are Python 3.11+ stdlib only: no packages, no network calls. Nothing external is used at run time.

## Skills

| Skill | Use when | Needs |
|---|---|---|
| `ramble-echo` | a long dictated message must become an approved brief | -- |
| `number-receipts` | figures in a text will be published or decided on | Python |
| `lossless-docs` | a document must get shorter without saying less, or a new one must be short from the start | Python, `mmdc` optional |
| `architecture-doc` | architecture docs and ADRs | `mmdc` optional |
| `behavior-testing` | behaviours, edge cases, test-first code, retries, backfills | -- |
| `delivery-ops` | CI, containers, IaC, deploy and rollback | -- |
| `reliability-ops` | SLOs, alerts, runbooks, incidents | -- |
| `requirements-analysis` | stories, acceptance criteria, NFRs | -- |
| `security-audit` | defensive code and dependency audit | audit tools if installed |
| `stakeholder-comms` | questions, decisions, status updates | -- |
| `threat-modeling` | design-time threat model | -- |

Other skills live in `templates/factory/.claude/skills/` and are not copied. They were written for the factory: outside it, treat its names (`GOAL.md`, Backlog tasks, stage agents, `tools/verify.sh`, `backlog-refinement`) as your project's own equivalent, or skip that step. The factory's own `structured-docs` is not in the plugin: `lossless-docs` covers documents outside the factory, without the factory's linter.

## Agents

| Agent | Use when | Tools |
|---|---|---|
| `rag-review` | a retrieval (RAG) pipeline needs a release review: access rights, evaluation, citations, figures | read-only plus Bash for tests |
| `architect` | `ARCHITECTURE.md`, diagrams, a design with options, an ADR, or a check of the docs against the code | writes documents only |
| `security` | a threat model, a code or dependency audit, or a security review of a branch; defensive only | writes `docs/security/` only |

A review that reads a whole project belongs in an agent: it has its own context and has not seen the reasoning of whoever wrote the code. `architect` and `security` live in `templates/factory/.claude/agents/`; they keep to their folders by instruction, not by a technical limit.

Ask for one inside a session: "use the toolkit:architect agent to document this repo". That way the agent starts with its skills loaded. With `claude --agent toolkit:architect` nothing is preloaded, so the agent loads them itself first.

## Claude Code

From GitHub, inside a session (`<owner>` is the account that hosts this repository):

```text
/plugin marketplace add <owner>/agents-local-set-up
```

Then install it in the projects that need it, from the project folder. Every session where it is active carries all skill and agent descriptions (about 1,900 tokens), so do not install it for the user:

```bash
claude plugin install toolkit@agents-local-set-up --scope local     # only you
claude plugin install toolkit@agents-local-set-up --scope project   # everyone who works in that repo
```

On a machine where nothing external may be fetched, bring a clone there by an approved route and add it with `claude plugin marketplace add /path/to/agents-local-set-up`.

Skills are then invoked as `/toolkit:<name>` or picked up from their descriptions; the agents are `toolkit:rag-review`, `toolkit:architect` and `toolkit:security`. Ask your employer or client before using any of this on their machine.

## GitHub Copilot

Copy the whole skill folder (scripts included) to one of these, as listed in GitHub's documentation on agent skills:

| Scope | Folder |
|---|---|
| one repository | `.github/skills/<name>/`, `.claude/skills/<name>/` or `.agents/skills/<name>/` |
| one person | `~/.copilot/skills/<name>/` or `~/.agents/skills/<name>/` |

## Add a new item

1. External material is reading matter only: clone it at a pinned commit into a new empty folder outside this repo and run nothing from it.
2. `python tools/skill_scan.py <folder>`; a critical finding stops the work until you have read the line.
3. Write down the useful behaviour as a short spec. Write the skill and the scripts from that spec, in your own words: 100 lines or fewer, no generic advice.
4. Write a failing test on realistic synthetic input, then the code.
5. `python tools/skill_lint.py <skill folder>`.
6. Add the path to `.claude-plugin/marketplace.json` and a row to the table above. A read-only review becomes an agent in `toolkit/agents/`, not a skill.
