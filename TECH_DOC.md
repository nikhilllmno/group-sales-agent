# TECH_DOC — Agentic chat-first build (Claude Agent SDK)

The implementation spec for the **agentic chat harness**: a conversational orchestrator that we
drive by role-playing the client, to validate the agent behaves per `DESIGN_DOC.md` before wiring
email. Classes, tool contracts, data flow, DB tables, API contracts. Companion to `DESIGN_DOC.md`
(product) and `DISCOUNTING_ENGINE.md` (discount math).

## 0. Decisions locked for this build (2026-09-02)
- **Chat harness**: tester plays the **client**; the orchestrator answers as the group-sales
  receptionist. Same brain will later swap the chat adapter for the Gmail adapter.
- **SDK**: `claude-agent-sdk` (Python), one **orchestrator agent** with custom in-process tools.
- **State**: Agent SDK **session** holds the conversation (session_id persisted in InsForge for
  resume across HTTP requests); **InsForge holds facts/quote/offers** (authoritative). **No mem0.**
- **LLM surfaces = exactly three**: the **orchestrator**, the **extract_facts** tool, the
  **compose_proposal** tool. Everything else is deterministic Python.
- **First cut = full toolset.**
- **Human-approves-every-send stays** — but in the *test harness* the agent replies directly and
  each outbound is tagged `[would send]` so we can see exactly what it would send (the approval
  gate is added with the email adapter).

## 1.5 Plan-centric core (2026-09-02 correction — supersedes per-message facts-merge)
The evolving **Plan** is the single source of truth, not a flat facts dict.
- **Shape** = the intake form. A Plan is a filled-in intake form: every field's current value +
  `assumptions[]` (e.g. "conference room: none assumed") + `open[]` (still needed) + a `narrative`.
- **Planner (LLM, forced tool)** runs **every turn**: reads (prior Plan + the new client message +
  transcript) → emits the updated Plan. Deterministic code renders **`plan.md`** from it.
- **Versioned & persisted**: each turn writes a new row `plan_v1 → plan_v2 → …` to `gs_plans`
  (append-only; full history kept).
- **Facts are read FROM the Plan**: when needed, a deterministic map turns `plan.fields` into the
  engine's `QuoteRequest` — "extract facts from the plan" = read the structured plan (no 2nd LLM).
- **Deployer gates on the Plan**: it checks the Plan for the minimum required intake fields; below
  minimum → keep collecting (Plan keeps updating); at minimum → the quote / cross-sell / discount /
  displacement / availability tools all operate **on the Plan** to build the quote, attached to
  that Plan version.
This replaces the old flow (extract_facts → merge → pipeline). The Planner is now the per-turn
understanding step; everything downstream reads the Plan.

```
client msg ─▶ Planner(LLM) ─▶ Plan v(n) {fields, assumptions, open, narrative} ─▶ gs_plans + plan.md
                                   │
                        Deployer: min fields present?
                         ├─ no  ─▶ ask for open[] (Plan updates next turn)
                         └─ yes ─▶ facts = map(plan.fields) ─▶ pricing · cross-sell · discount ·
                                    displacement · availability ─▶ quote (attached to Plan v(n))
```

## 1.6 Email threading (2026-10-02, supersedes "thread_id = sender email")
**One email thread = one deal.** Code: `backend/src/gsa/agent/email_threads.py`.
- **Inbound** (`POST /poll`, every `GSA_POLL_SECONDS`): IMAP read-only (`BODY.PEEK`, never marks
  read) over the last `GSA_POLL_LOOKBACK_DAYS` (default 7). It searches messages FROM allowlisted
  senders plus messages on known Gmail threads (`X-GM-THRID`). Dedup is by `Message-ID`.
- **Routing:** `In-Reply-To`/`References` are matched to a stored `gs_emails.message_id`, with Gmail
  `X-GM-THRID` as the fallback. Replies on a tracked thread are accepted from anyone (CC'd contacts).
  A NEW thread must come from `GSA_CLIENT_EMAILS`. A new deal's `thread_id` is its `X-GM-THRID`.
- **Outbound** (`/approve`, a human approves every send): reply-all to the latest inbound message.
  To = its sender; Cc = its other recipients minus the agent. Subject = `Re: <original subject>`
  (proposals included). The email carries our own `Message-ID`, plus `In-Reply-To` and the full
  `References` chain. The `Message-ID` is stored, so the client's reply links back.
- **Context:** the agent reads the whole thread with quoted text stripped (`transcript`) plus the
  stored facts. Numbers still come only from the engines.
- **Channels:** `gs_enquiries.channel` is `email` (leads, overview) or `chat` (simulator only).

## 1.7 Draft correction: refine box + manual edit (2026-10-05)
- **Refine** (`orchestrator.refine`): the **Edit Interpreter** reads the current email (= what the PDF
  shows), the quote lines (keys + amounts), earlier adjustments and open questions, and returns deal
  facts to change, **quote adjustments** (only the manager's own figures), questions to add/drop and
  wording. The engines re-price; the **Email Corrector** then edits the *current* draft (manual edits
  kept), changing only what was asked. The price table is a `[[QUOTE]]` token rendered by code from the
  engine quote; any new amount the model writes is flagged on the draft.
- **Quote adjustments** (`engine/adjust.py`, stored in `gs_enquiries.overrides`): discount (% or $ on a
  line or the total), line price override, custom charged line. Taxes recomputed per category (a rooms
  discount at 17.4%, other lines at 11.75%, a total discount at the blended rate). Applied as asked;
  a warning is added past the 12% limit or below the displacement economic floor. Adjustments persist
  across later client emails.
- **Manual edit** (`PUT /enquiries/{tid}/draft`): any text, numbers included. The PDF still comes from
  the stored quote, so amounts not in the quote are flagged on the draft.
- **Insight + Recalculate** (internal only, never sent): `GET /enquiries/{tid}/insight` gives, per
  night, forecast occupancy, expected hotel guests, transient ADR, the group's room rate vs ADR,
  rooms available vs requested per type (live PMS), and displaced rooms, plus the displacement
  summary. `POST /enquiries/{tid}/recalculate` reads the price table the manager typed into the draft
  (`agent/recalc.py`), turns each change into a quote adjustment (edited line -> price, new row ->
  custom line or discount, removed line -> 0 / adjustment dropped, only TOTAL retyped -> pre-tax
  discount), re-prices, re-renders the table so text and PDF match, and refreshes displacement. The
  manager note always carries the displacement line.

## 1.8 Agent console + hosting (2026-10-07)
- **Console** (`console/`, Vite + React + Tailwind, InsForge email-code sign-in): Leads (thread, draft:
  edit / refine / send / PDF, displacement insight + Recalculate) · **Agents** (model, system prompt,
  attached skills, tools) · **Tools** (tool description + per-field prompts; schema fixed by code;
  engines read-only) · **Skills** (reusable instructions appended to an agent's prompt as
  `# Skill: <name>`) · **Knowledge** (hotel config sections). Every change is logged
  (`gs_config_history`) with who made it; edits go live within 30s (registry + config caches).
- **Storage**: `gs_agent_config` (+skills), `gs_tool_config`, `gs_skills`, `gs_hotel_config` (sections
  overlay `config/wyndham.py` via `config/runtime.HotelConfig`; a save is rejected unless a sample deal
  still prices).
- **Auth** (`gsa/auth.py`): every route except `/health` needs an InsForge access token whose email is
  in `GSA_CONSOLE_USERS`; verified via `/api/auth/sessions/current`, cached 60s. `GSA_AUTH_DISABLED=1`
  only in local `.env`.
- **Hosting** (InsForge project px8yd76p):
  - backend: compute service `gsa-backend` (always-on, shared-1x/512MB, one machine = one poller),
    `https://gsa-backend-e3e8670a-3110-4037-a568-b7f1ffa7039c.fly.dev`, built from `backend/Dockerfile`.
    Redeploy: `npx -y @insforge/cli compute deploy backend --name gsa-backend --port 8010 --env-file <secrets>`
    (or `compute update <id> --env-set K=V` for one variable).
    `compute deploy --env-file` REPLACES all env vars: the file must include every variable,
    including `GSA_CONSOLE_ORIGIN=https://px8yd76p.insforge.site` (else browser calls fail CORS).
  - site `https://px8yd76p.insforge.site`: the Dextr AI dashboard (`frontend/`) at `/` and the
    agent console at `/console/`. Both share the InsForge sign-in (signed-out dashboard visitors go
    to `/console/?next=...` and come back). Old `/#queries` links redirect to `/console/#queries`.
    Build + deploy from the repo root: `scripts/build_site.sh && npx -y @insforge/cli deployments deploy site`.
    The site is prebuilt static (site/vercel.json skips the Vercel build; `frontend` has pre-existing
    tsc errors, so it is built with `vite build` only). Never `deployments deploy console` - it would
    replace the dashboard at `/`.
  - The laptop backend runs with `GSA_AUTOPOLL=0` so only the hosted backend polls the inbox.

## 1.9 Master orchestrator: guest queries + Slack owner loop (2026-10-08)
- **Routing** (`api._dispatch`): a NEW thread is classified by the **Email Classifier** (group_sales /
  query / other); replies follow the thread's `gs_enquiries.kind`. group -> GroupSalesAgent (unchanged);
  other -> stored, no reply; query -> `agent/guest_queries.QueryDesk`.
- **Email Query Agent** (`agent/query_agent.py`): system prompt + the guest knowledge base
  (`gs_kb_docs`, edited/uploaded in Knowledge) -> `reply_to_guest` (auto-sent reply-all in the thread)
  or `escalate_to_owner` (posts to Slack first, then emails the guest a holding reply).
- **Slack loop** (`POST /gsa/api/slack/events`, signature-verified, not console-auth): owner replies in
  the query's thread (`gs_enquiries.slack_ts`) -> **Owner Reply Drafter** posts a draft -> owner replies
  `send` -> email sent in the guest thread. Only `SLACK_OWNER_IDS` count; retries/bots/edits ignored;
  events deduped in `gs_slack_events`.
- Env: `SLACK_BOT_TOKEN`, `SLACK_SIGNING_SECRET`, `SLACK_CHANNEL_ID`, `SLACK_OWNER_IDS`. Until set,
  escalations are marked `escalation_failed` (no holding email is sent).

## 1.10 Local Postgres (2026-12-15, InsForge shut down)

InsForge is winding down: the project is paused and restores are closed. The backend now runs on any
Postgres through `adapters/postgres.py`, chosen when `GSA_DATABASE_URL` is set (`settings.make_db()`);
without it the old InsForge adapter is used.

```bash
brew services start postgresql@17 && createdb group_sales
for f in migrations/*.sql; do psql -v ON_ERROR_STOP=1 -d group_sales -f "$f"; done
echo 'GSA_DATABASE_URL=postgresql:///group_sales' >> .env
cd backend && PYTHONPATH=src uv run python scripts/seed_inventory.py /tmp/inventory_backup.json
uv run python scripts/seed_scenarios.py   # 10 demo leads; needs ANTHROPIC_API_KEY with credit
```

Not yet migrated: console sign-in (InsForge email codes; use `GSA_AUTH_DISABLED=1` locally) and hosting.

## 1. The invariant at the tool boundary (most important)
The orchestrator is an LLM, so **it must never compute or retype a number.** Enforcement:
- Every figure is produced by a deterministic tool (`build_quote`, `compute_discount`,
  `displacement`, `check_availability`) which returns a **`rendered` text block** plus structured
  data. The orchestrator inserts the `rendered` block **verbatim**; it never authors figures.
- **Guard hook**: a `can_use_tool`/output post-check scans the orchestrator's outbound text for
  currency/number patterns (`$`, digits, `%`) that don't appear inside a tool-rendered block →
  block the turn and force a re-render. (Belt-and-suspenders on top of the system prompt.)
- The orchestrator's *own* prose is limited to questions, acknowledgements, and framing — no math.

## 2. Architecture
```
client msg ──▶ POST /chat/{deal_id}/message (FastAPI, SSE)
                      │
                      ▼
        Orchestrator  (ClaudeSDKClient, resume=session_id)   ← LLM, receptionist + SOP skill
                      │  chooses tools
   ┌──────────────────┼───────────────────────────────────────────────┐
   ▼ (AI tools)        ▼ (deterministic tools)                          ▼
 extract_facts     get_intake_form · evaluate_readiness · build_quote   db_read/write
 compose_proposal  cross_sell_options · compute_discount · negotiate    (InsForge)
                   check_availability · displacement · check_escalation
                      │
                      ▼
                 InsForge (facts, quotes, offers, deals, sessions, intake_form, audit)
                 + engines (pricing / displacement / suggest / discount) as pure fns
```
Two SDKs coexist: the **Agent SDK** runs the orchestrator (via the Claude Code subprocess); the
**Anthropic Messages API** powers `extract_facts` (forced tool) and `compose_proposal` (prose) —
reusing today's `extract.py` / `compose.py`.

## 3. Orchestrator (Claude Agent SDK)
```python
from claude_agent_sdk import (ClaudeSDKClient, ClaudeAgentOptions, tool,
                              create_sdk_mcp_server, ResultMessage)

gs_server = create_sdk_mcp_server(name="gsa", version="1.0.0", tools=[
    get_intake_form, evaluate_readiness, extract_facts, build_quote, cross_sell_options,
    compute_discount, negotiate, check_availability, displacement, check_escalation,
    compose_proposal, db_read, db_write])

OPTIONS = ClaudeAgentOptions(
    model="claude-sonnet-5",                       # orchestrator model (Sonnet; Opus if needed)
    system_prompt=RECEPTIONIST_PROMPT,             # role + the number-safety rules (§1)
    mcp_servers={"gsa": gs_server},
    allowed_tools=[f"mcp__gsa__{t}" for t in TOOL_NAMES],  # pre-approve our tools
    setting_sources=["project"], skills=["group-sales-sop"],  # SOP skill (.claude/skills/)
    max_turns=12,
    can_use_tool=number_safety_guard,              # §1 guard hook
)
```
- **Skill** `.claude/skills/group-sales-sop/SKILL.md` — the receptionist SOP: how to greet, the
  order to collect fields, when to quote, when to cross-sell, negotiation etiquette, when to
  escalate. (Behavioural playbook; contains **no numbers**.)
- **Session**: `session_id` captured from `ResultMessage.session_id`, stored on the deal row;
  each new client message resumes via `resume=session_id`. In-memory `ClaudeSDKClient` per active
  deal for the harness; `resume` + session store for production.

## 4. Tool catalog
Kind = **D** deterministic Python · **AI** LLM-backed. All tools return
`{"content":[{"type":"text","text": rendered}], "structuredContent": {...}}`.

| tool | kind | input (pydantic) | returns (structuredContent) |
|---|---|---|---|
| `get_intake_form` | D | `{hotel_id}` | the intake form: fields[], defaults/assumptions, cross_sell tags |
| `extract_facts` | AI | `{message, prior_facts}` | typed facts **+ provenance** `{value,message_id,source_span,confidence}`; `needs_confirmation[]`; `discount_requested` |
| `evaluate_readiness` | D | `{facts}` | `{missing_required[], defaults_applied[], can_quote, next_questions[]}` |
| `build_quote` (Deployer) | D | `{facts}` | `{quote_id, lines[], subtotal, tax(rooms 17.4% / other 11.75%), total, assumptions[], rendered}` — **numbers here** |
| `cross_sell_options` | D | `{facts}` | eligible cross-sells (e.g. conference→dinner/drinks) from config + prompts |
| `check_availability` | D | `{facts}` | per-night, per-room-type availability + shortfall (real PMS) |
| `displacement` | D | `{quote, facts}` | `{displaced, group_rev, net, ratio, margin, verdict, floor, rendered}` |
| `compute_discount` | D | `{quote, facts, given_so_far}` | `{eligible[], ceiling, binding, recommended, rendered}` (per `DISCOUNTING_ENGINE.md`) |
| `negotiate` | D | `{quote, facts, client_ask, given_so_far}` | SOP decision `{action: offer\|counter\|hold\|escalate, concession, conditions[], rendered}` |
| `check_escalation` | D | `{facts, quote, context}` | `{escalate, reason}` (out-of-capacity / below-floor / over-ceiling / low-confidence / out-of-SOP) |
| `compose_proposal` | AI | `{company, event, quote_rendered, questions[], assumptions[], instruction}` | cover prose (no numbers) wrapping the verbatim quote block |
| `db_read` / `db_write` | D | `{table, keys/patch}` | InsForge rows (facts, deal, offers, session) |

**Deployer detail** ("reach a quote when minimum fields answered, refine via cross-sell"):
`build_quote` calls `evaluate_readiness`; if `can_quote` it prices the minimum, tags every
inferred value as an **assumption** (e.g. *"no conference room assumed"*), and returns a rough
quote; later answers (cross-sell, room mix) re-quote to a firmer number. **Deployer reads the
latest facts from InsForge** (not the transcript) — that's the authoritative state.

**Negotiate = deterministic** (per your "more deterministic"): it applies the SOP + the discount
engine; the LLM orchestrator only decides *when* to invoke it and relays its `rendered` output.

## 5. Intake form — stored in DB, pydantic-typed, with assumptions
`gs_intake_form` (per hotel) rows define each field. `get_intake_form` returns them; the
orchestrator + `evaluate_readiness` use them. Pydantic model per field:
```python
class IntakeField(BaseModel):
    id: str; label: str; dtype: Literal["int","str","bool","enum","date"]
    policy: Literal["MUST_ASK","DEFAULT","OPTIONAL"]
    default: Any | None = None                 # the ASSUMPTION when unspecified
    depends_on: list[tuple[str, Any]] = []     # e.g. [("needs_conference", True)]
    affects_pricing: bool = True
    enum: list[str] | None = None
    cross_sell: list[str] | None = None        # what this field, once set, unlocks (dinner/drinks)
    assumption_note: str | None = None         # shown in the quote (e.g. "conference room: none")
```
Assumptions flow: any field left unanswered with a `DEFAULT`/assumption is applied by the
deployer and **listed in the quote's `assumptions[]`** so the client sees them.

## 6. Data model (InsForge)
- `gs_intake_form(hotel_id, field_id, …IntakeField…)` — the form (moved from Python config).
- `gs_deals(deal_id, hotel_id, account_id, lifecycle_state, session_id, created_at, …)`
- `gs_facts(deal_id, key, value, message_id, source_span, confidence)` — provenance per fact.
- `gs_quotes(quote_id, deal_id, lines_json, subtotal, tax, total, assumptions_json, created_at)`
- `gs_offers(id, deal_id, round, eligible[], ceiling, binding, recommended, granted, margin_after, created_at)` — the discount ledger.
- `gs_escalations(id, deal_id, reason, context_json, status, created_at)`
- `gs_sessions(deal_id, session_id, last_turn_at)` — Agent SDK session mapping.
- `gs_messages(deal_id, role, text, created_at)` — chat transcript (for the UI + audit).
- (existing) `gs_pms_inventory`, `gs_pms_holds`, `gs_audit`, `gs_agent_config`.

## 7. API contracts (FastAPI)
```
POST /gsa/api/chat/new            {hotel_id} -> {deal_id, session_id}
POST /gsa/api/chat/{deal_id}/message   {text} -> SSE stream:
      event: token   {text}                         # streamed assistant text
      event: tool    {name, status, rendered?}      # tool activity (for the harness UI)
      event: state   {lifecycle_state, facts, quote?, escalation?}
      event: done    {reply, would_send: bool}
GET  /gsa/api/chat/{deal_id}           -> transcript + current facts/quote/state (rehydrate UI)
```
Concurrency: an `asyncio.Semaphore` caps concurrent orchestrator subprocesses; one session per
deal. Errors from a tool return `{is_error:true}` so the orchestrator can recover or escalate.

## 8. Data flow — one client turn
1. `POST /chat/{deal}/message` → resume session.
2. Orchestrator calls **`extract_facts`** → merges typed facts (+provenance) into `gs_facts`.
3. Calls **`evaluate_readiness`**. If `not can_quote` → asks the next question(s) in its own words
   (no numbers) → `done`.
4. If `can_quote` → **`build_quote`** (+ `displacement`, `check_availability`), **`cross_sell_options`**
   → **`compose_proposal`** wraps the verbatim `rendered` quote → presents it (`[would send]`).
5. If the client pushes back → **`negotiate`** (SOP + `compute_discount`) → logs `gs_offers` →
   presents the concession's `rendered` block.
6. Any out-of-SOP / over-ceiling / out-of-capacity → **`check_escalation`** → writes
   `gs_escalations`, agent tells the client it's checking with the team, stops.
7. Guard hook (§1) verifies no un-sourced number left the agent.

## 9. Build milestones (chat-first, full toolset)
- **M1 — skeleton**: FastAPI chat endpoints + `ClaudeSDKClient` orchestrator + session persistence
  + `db_read/write` + `get_intake_form` (seed the form table) + the number-safety guard.
- **M2 — collect→quote loop**: `extract_facts`, `evaluate_readiness`, `build_quote` (Deployer),
  `compose_proposal`, `displacement`, `check_availability`. Validate a full priced proposal in chat.
- **M3 — commercial**: `cross_sell_options`, `compute_discount`, `negotiate` (SOP), `check_escalation`.
- **M4 — harness UI**: a chat screen (reuse the dextr-os shell) showing the transcript, live
  facts/quote/state panel, tool activity, and `[would send]` tags — to eyeball correctness.
- **M5 — eval pass**: scripted client conversations → assert the agent collects, quotes,
  cross-sells, negotiates within the floor, and escalates correctly (feeds the P7 eval harness).

## 10. Open (minor, decide during build)
- Orchestrator model tier (Sonnet vs Opus) — start Sonnet, escalate if reasoning slips.
- `extract_facts`/`compose_proposal` as tools-wrapping-Anthropic (recommended, reuses code) vs SDK
  subagents — doc assumes tools.
- Session store for production (Redis/Postgres) vs in-memory for the harness.
- Exact SOP content for `negotiate` (the playbook rules) — draft alongside `DISCOUNTING_ENGINE.md`.
