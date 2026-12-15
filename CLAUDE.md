# CLAUDE.md — AI Group Sales Agent

An AI agent that handles inbound hotel group-sales enquiries end to end over email:
reads the enquiry, works out what it still needs, asks for it, and replies with a
priced, availability-confirmed proposal. Language is done by the model; every number
and every rule is deterministic, per-hotel config. It escalates to a human rather
than guessing. The design is planned and locked; implementation has not started.

## How we work together (follow this every session)

Workflow — move through these in order, and say which step we are on:

1. **Problem statement clarification and layout**
2. **Finalise problem statement**
3. **Plan mode** — design and architecture decisions
4. **Discuss changes in requirements, limit scope, amend plans, divide
   implementation into phases, and lock in the plan**
5. **Start implementation** with production-grade quality — no overengineering,
   stick to the plan and the requirements

Collaboration rules — these override default behaviour:

- **Ask clarifying questions at any point whenever anything is unclear. Do not
  remain in ambiguity. Do not assume anything** — if a requirement, number, name,
  or decision is not explicit, ask before proceeding.
- **Default mode is peer-to-peer collaboration. Do not agree by default** — point
  out mistakes, errors, risks, and improvements. Disagree when warranted, with
  reasons.
- Work incrementally in small steps; validate each increment before the next.
- Keep numbers and examples internally consistent and verify the arithmetic.

## Source of truth (read before working)

- `ARCHITECTURE.md` — the locked design and phased plan (problem statement,
  AI/deterministic boundary, intake + Intake/Deployer agents, discounting mechanism,
  displacement, orchestrator tools/skills/subagents, scaling, phasing).
- `WYNDHAM_GRAND_DEMO.md` — the concrete, buildable single-tenant example (Wyndham Grand Chicago)
  (config, discounting §5, worked walkthrough with verified numbers).
- `DUMMY_PMS.md` — the v1 PMS stand-in (adapter contract + InsForge tables).
- `AGENTS.md` — InsForge backend setup and skills.

Keep these docs the source of truth: when a decision changes, update the doc in the
same turn and keep cross-references and numbers consistent.

## Non-negotiable invariants (see ARCHITECTURE.md)

1. Every number in any outbound email comes from the pricing engine, never the model.
2. Nothing hardcoded per property — all hotel data is config; must work for hotel #40
   with no code change.
3. Full provenance: facts carry `{value, source_span, message_id}`; quote lines carry
   `{amount, derived_from, rule_id, ruleset_version}`.
4. Availability is real; no speculative holds (hold only at human approval).
5. Out of config / out of policy -> escalate to a human with context; never guess.
6. Human approves every outbound send (v1). **Exception (approved by Nikhil, 2026-10-08):** guest-query
   answers taken entirely from the guest knowledge base are auto-sent by the Email Query Agent;
   anything else is escalated to the owner on Slack and sent only after the owner replies `send`.

## Tech

- Python, `uv` (never bare `python`/`pip`). Deterministic engines are pure functions,
  covered by property-based tests (Hypothesis). Not Lean.
- Backend and database: InsForge (project `group-sales-agent`) holds config,
  structured state, PMS holds, and the append-only audit — exact/transactional/
  immutable. Use the `insforge-cli` skill for infra and `insforge` skill for app code.
- Chat memory: **mem0** holds the conversation + revision-chat memory only (never the
  facts/quote/holds/audit).
- **All API keys live in env** (`.env` / `.env.local`), read by the adapters — never
  hardcoded, never committed (`.env*` is gitignored).
- v1 stand-ins: dummy PMS on InsForge; hardcoded forecast — both behind adapters so
  swapping to real APIs is a one-file change.
