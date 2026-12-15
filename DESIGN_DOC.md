# DESIGN_DOC — AI Group Sales Agent (working design, v2)

Status: **in discussion**. This is the living design doc we're building together. Each area
has Context, Open questions, and a Decision (filled once locked). It complements the
locked `ARCHITECTURE.md` and reflects what we learned building the prototype.

## 0. Where we are (built prototype)
Deterministic pipeline (extract[AI] → normalize → readiness → suggest → price → displacement
→ availability → compose[AI] → persist → human approve → send), Gmail loop scoped to a
sender allowlist, InsForge state/config/PMS/audit, a per-deal pipeline inspector, and an
agents/tools/code visibility screen. Two AI calls only; every number is code. Discounts are
acknowledged but not yet applied; holds/booking not built; one hall per deal; config in Python.

---

## A. Scope & end-state of the agent's job
**Context.** Today the agent stops at a *priced proposal awaiting human send*. A real
booking has more stages: hold → contract/T&C → deposit → confirmed booking → BEO handoff.
**Open questions.**
- Where does v2 end: proposal only, hold placed, or signed+deposit booking?
- Does the agent generate the contract / T&C, or just the commercial proposal?
- Who owns the booking once confirmed (PMS write-back, BEO to ops)?
**Decision (2026-09-02).** Full cycle, but split by who does what:
- **Agent automates the commercial side**: qualify → price → negotiate → proposal.
- **Agent tracks the human-driven booking steps**: hold, contract, deposit, confirm.
- **Contract & T&C are off-system** (human/legal handles the artifact) — agent does commercials only.
- **Deposit is invoice/offline** — agent issues/records; manager marks it paid. No payment processing.
- **One automated side-effect at the end**: PMS write-back on Confirmed (atomic re-check to avoid
  double-booking). Every outbound step still human-approved (B).
Lifecycle: `COLLECTING → QUOTED → SENT → ACCEPTED → HELD → DEPOSIT → CONFIRMED`
(+ DECLINED / EXPIRED branches).
**v2 handoff = status only**: Confirmed marks the deal in our system; the PMS block-write + BEO/ops
handoff stay manual until the **real PMS adapter** lands (which is also the production gate). The
confirm-time double-booking guard (optimistic + manager override, §E) goes live with that adapter.

## B. Autonomy & human-in-the-loop
**Context.** v1: human approves every send. The UI has an "Autopilot" toggle that does nothing yet.
**Open questions.**
- Should the agent ever auto-send? If so, gated by what (value cap, healthy displacement, no policy flags)?
- Tiered autonomy: auto-send low-risk clarifiers, human-approve priced proposals?
- Who is the human — one manager, or a queue/role model?
**Decision (2026-09-02).** Human approves EVERY outbound send across the whole lifecycle
(clarifier, proposal, contract, deposit request, confirmation). No autopilot in v2.
**Manager model:** single manager / shared queue in v2 (no per-deal ownership or assignment yet).

## C. Negotiation & discounting
**Context.** The client asks for a discount; we acknowledge and flag the manager. The
architecture has Table #2 (condition-gated grid) + a human dial + a ceiling. **Key coupling:**
a discount is *not* a free % — it's bounded by the displacement economic floor and a margin
ceiling. So a "one-click dial" must show the floor and refuse/warn below it.
**Open questions.**
- How much can the AI concede autonomously vs manager-only (per grid `auth`)?
- Multi-round haggling: how does the agent remember prior offers and not re-give?
- Do we counter (e.g. discount only if they commit within N days / add F&B)?
- Is the floor shown to the manager, or just enforced?
**Decision (2026-09-02).** AI proposes a recommended discount (computed within the
displacement floor + margin ceiling); the manager approves or edits it in one click before
send. Remaining: autonomous band vs manager-only, multi-round memory, counter-offers.

## D. Spaces & multi-session (the gala-dinner gap)
**Context.** A conference (theatre, 130) and a gala dinner (banquet, 200) are **two different
spaces**, possibly same day. Today we model one `which_hall` and price the gala only as a
per-head F&B line — no banquet space is booked or availability-checked. Multi-day events
reuse rooms across non-overlapping sessions (the unit-overlap model exists in the PMS but
isn't wired to quoting).
**Open questions.**
- Do we support multiple spaces per deal (conference hall + banquet hall + breakout rooms)?
- Session-level scheduling (day/time) or day-granular?
- Does venue rental for the gala get quoted separately from the F&B?
**Decision (2026-09-02).** Support **N spaces per deal** (conference + gala + breakouts), each
availability-checked and priced. **Half-day granularity** (AM / PM / evening slots) — a room can
be reused across non-overlapping slots. **Gala banquet = separate rental line + per-head F&B.**
Data model built for arbitrary spaces from the start.

## E. Availability, holds, validity, concurrency
**Context.** We check availability at *draft* time, but the manager approves later and the
client accepts even later — inventory drifts (suites are scarce). Invariant: no speculative
holds. **Coupling:** this forces a proposal *validity window* + a *re-check on acceptance* +
a *hold at the right moment*.
**Open questions.**
- When is a hold placed — at manager approval, at client acceptance, or a soft "courtesy hold"?
- Proposal validity period (e.g. "held till date X")?
- Concurrency: two deals competing for the last suites — who wins, and how do we lock?
- Re-quote if inventory/price changed between quote and acceptance?
**Decision (2026-09-02).** Manager places a courtesy hold per deal via a button (not automatic).
Validity = per-hotel default (e.g. 7 days); on expiry the hold auto-releases and the deal moves
to Recapture. **A hold locks BOTH price and inventory for the validity window** — the quoted rate
is honored if the client accepts before expiry (availability re-checked at Confirm).
Confirm-time double-booking: **optimistic + manager override** — attempt the PMS
write on Confirm; if inventory conflicts, flag the manager to resolve (no hard locking in v2).

## F. Extraction safety & provenance
**Context.** The top failure mode is a bad extraction (we saw `guests=2500`). Today only the
manual inspector catches it. Invariant #3 wants facts to carry `{value, source_span,
message_id}`; today facts are bare values with no provenance.
**Open questions.**
- Automatic sanity bounds (guests ≤ k×rooms; pax ≤ largest hall; flag outliers to human)?
- Do we store source spans / message_id per fact for audit and "why did it think that"?
- Confidence thresholds → auto-confirm vs auto-ask?
**Decision (2026-09-02).** Full provenance: every fact stores `{value, message_id, source_span}`
so the inspector can show *why* it believes each value, straight from the client's sentence.
Plus automatic sanity bounds that escalate outliers (see H) before a quote is built.
The Fact Extractor also **reads attachments** (RFP PDFs / rooming-list spreadsheets), not just the
email body, since real enquiries often put the detail in a file.

## G. Conversation management (rounds, stalls, threading)
**Context.** `thread_id = sender email` — so one client with two events (a wedding *and* a
conference) collides into one thread. No cap on clarification rounds; no stall handling.
**Open questions.**
- Per-enquiry IDs (not per-sender) — how do we split/segment threads? Subject? AI intent?
- Max clarification rounds before escalating? Follow-up nudges after silence (the
  Inactive/Recapture buckets exist in the UI but aren't driven by anything yet)?
- Dedup / out-of-office / spam loops on the inbox?
**Decision (2026-09-02).** Default: one active deal per sender (a reply continues it). BUT a new
**Reply Classifier** AI agent tags each inbound reply's intent (accept / negotiate / question /
decline / new-info) AND detects when a message is a *new/different enquiry* — which starts a new
deal/thread in the dashboard. The classifier's intent drives lifecycle recommendations (manager
approves). This is the system's **3rd AI agent** (joins Fact Extractor + Email Composer), added
to the registry/visibility screen. **Clarification rounds:** configurable per hotel (default ~3)
then escalate. **Stalls:** after N days silent, auto-draft a nudge (manager approves) → Recapture;
still silent after M days → flag the manager. **Stakeholders:** one primary contact drives the
deal, but replies keep the original CC'd people on the thread.
**Inbox model: a dedicated group-sales mailbox per hotel** (e.g. groups@hotel.com) the agent owns
end-to-end — replaces the personal-inbox allowlist hack; gives clean threading, branding, and
multi-tenant routing. **Accounts: model company → many deals** — deals roll up to an account, which
(a) auto-derives `loyalty`/`is_returning` for the discount engine and (b) resolves the per-sender
threading limitation (one company, many concurrent/historical deals). **Account matching is
manual in v2** — the manager picks or creates the account per deal (no auto domain-matching).

## H. Escalation to a human
**Context.** Invariant #5: out of config/policy → escalate, never guess. Today there's no
explicit escalation path or queue.
**Open questions.**
- Triggers: out of capacity (2500 pax), unprofitable displacement, out-of-policy discount,
  low extraction confidence, unknown request type?
- Where do escalations go (a queue, an email to the manager, a UI state)? SLA?
**Decision (2026-09-02).** Auto-escalate (block auto-drafting, flag for human) on all four:
out of capacity, below the economic floor, discount beyond ceiling, low-confidence/outlier facts.
Surface via a **dedicated Escalations queue + a flag/banner on the deal**. Notifications:
**in-app needs-review queue + escalation-only alerts + Slack/Teams push (later integration)**;
no email digest for v2.

## I. Multi-tenancy & onboarding (hotel #40)
**Context.** Invariant #2: nothing hardcoded per property. Config is still Python (`wyndham.py`);
it must move to InsForge tables so hotel #40 needs no code.
**Open questions.**
- Who fills a new hotel's config (rate cards, halls, forecast, inventory) and how — an
  onboarding UI, a CSV import, the config editor (Phase 2)?
- One agent instance per hotel or shared with tenant routing?
- Real PMS + real RM/forecast API swap-in — timeline and adapter contracts?
**Decision (2026-09-02).** New hotels are onboarded via a **Config editor UI** (Phase 2) — the
editable version of today's read-only config panel (rate cards, halls, forecast, inventory,
discount policy). Config moves from Python to InsForge tables so hotel #40 needs no code.
**Multi-tenancy: decide later** — v2 stays single-tenant, but the data model is kept tenant-ready
(everything scoped by `hotel_id`) so routing can be switched on without a rewrite.
**Data freshness: real PMS/RM API is the production gate.** The dummy PMS + hardcoded forecast
are demo/dev only; a hotel does not go live until live inventory + forecast are wired via the
adapters. (Rate cards/halls/policy are edited in the config editor; inventory/forecast come from
the APIs, not manual upkeep.)

## J. Chat memory & the revision layer
**Context.** Design says mem0 holds conversation + revision-chat memory (never facts/quote).
Not built. The refine box regenerates prose per instruction; no memory across refinements.
**Open questions.**
- What must persist in mem0 vs InsForge, concretely?
- Does the manager's "talk to the agent" chat need memory of prior turns on the deal?
**Decision (2026-09-02).** Skip mem0 in v2. Offer/negotiation history lives in the append-only
InsForge audit; the agent reads it so it never re-concedes. mem0 revisited only if conversational
tone-memory proves necessary later.

## K. Metrics & success
**Context.** No metrics yet. The founder will judge by outcomes.
**Open questions.**
- Primary metric: response latency, quote-to-book conversion, revenue captured, manager time saved?
- What does "the agent is working" look like on a dashboard?
**Decision (2026-09-02).** Track all four: conversion (enquiry → quote → confirmed), net
contribution booked (displacement-adjusted, not gross), response latency (enquiry → first
proposal), and manager time saved (human touches per deal). A metrics view surfaces these.

---

---

# Part 2 — Synthesized v2 design

## 1. Shape of the system (deltas vs the prototype)
The agent **automates the commercial side and tracks the human-driven booking**, human-approved
at every send. Three AI calls sit inside a deterministic pipeline; every number stays in code.

New vs prototype: a **Reply Classifier** agent, a **deal lifecycle** state machine through
Confirmed, **two priced+checked spaces** per deal, a **floor-coupled discount recommender**
(manager one-click), **fact provenance**, **escalation gating**, and **config in InsForge**.

## 2. Data model (InsForge)
- `gs_enquiries` → becomes **`gs_deals`**: add `lifecycle_state`, `hold_id`, `validity_until`,
  `accepted_at`, `deposit_state`, `confirmed_at`, `escalation` (reason|null).
- **Facts with provenance**: each fact = `{value, message_id, source_span, confidence}` (not bare).
- **`gs_spaces`** (per deal): rows for each booked space (conference hall, banquet) with
  layout, pax, date, rate, availability snapshot.
- **`gs_offers`** (append-only, in audit): every quote/discount offered, so the agent never
  re-concedes and the history is auditable.
- **`gs_accounts`**: company/account rows; deals FK to an account. Drives `is_returning`
  (loyalty) and rolls up per-sender threads.
- **`gs_pms_holds`** already exists; add TTL/expiry + release on validity lapse.
- **`gs_agent_config`** already added (editable prompts/models). Add **`gs_hotel_config`**
  tables for rate cards / halls / forecast / inventory / discount policy (config → DB).

## 3. Lifecycle state machine
`COLLECTING → QUOTED → SENT → ACCEPTED → HELD → DEPOSIT → CONFIRMED`
with `DECLINED` and `EXPIRED` branches. Transitions:
- SENT: manager approves & sends the proposal (human).
- ACCEPTED: Reply Classifier detects acceptance → recommends; manager confirms.
- HELD: manager clicks "place courtesy hold" (TTL = per-hotel validity). Auto-EXPIRE → Recapture.
- DEPOSIT: contract handled off-system; deposit invoiced/offline; manager marks paid.
- CONFIRMED: manager confirms → optimistic PMS write-back (re-check; conflict → override).

## 4. The three AI agents (all editable on the Agents screen)
1. **Fact Extractor** — email → typed facts **with provenance**; ambiguous → confirm; outliers → escalate.
2. **Reply Classifier** *(new)* — each reply → intent {accept, negotiate, question, decline,
   new-info} + "is this a new enquiry?"; drives lifecycle recommendations (never auto-sends).
3. **Email Composer** — cover-note prose only; no numbers. Unchanged.
Everything else deterministic. Guardrail: the two content agents can't move a number; the
classifier only recommends.

## 5. Deterministic changes
- **Pricing/suggest/availability** extended to **two spaces** (conference + gala banquet),
  each availability-checked per night and priced (venue rental + F&B).
- **Discount recommender**: computes a recommended concession bounded by the displacement
  **economic floor** and margin **ceiling** + Table #2 grid; the manager sees the floor and
  one-click approves/edits. Never auto-applied.
- **Sanity bounds** on extracted facts (e.g. guests ≤ k×rooms, pax ≤ largest hall) → escalate.
- **Escalation** blocks auto-drafting and flags a human on: out-of-capacity, below-floor,
  over-ceiling, low-confidence/outlier facts.

## 6. Metrics view
Conversion funnel (enquiry → quote → confirmed), net contribution booked (displacement-adjusted),
response latency (enquiry → first proposal), manager time saved (touches/deal).

## 7. Phased plan → see **§9** (updated after the full Q&A).

## 8. Still open (minor / deferred — decide during build)
- Fixed order in which sequential discounts apply (discount engine).
- Exact per-hotel defaults (clarify-round count, stall N/M days, validity days) — config values.
- Attrition/cancellation modelling for risk — likely later (contracts are off-system).
- Real PMS / RM-forecast adapter swap-in timeline.
- Multi-tenant routing switch-on (data model is already tenant-ready).

## 9. Phased plan (updated)
- **P1 — Safety & provenance**: facts carry `{value, message_id, source_span}`; sanity bounds +
  escalation gating + escalations queue; inspector shows "why". Attachment reading (PDF/xlsx).
- **P2 — Lifecycle & booking**: `gs_deals` states + manager buttons; holds w/ validity/expiry→
  Recapture; optimistic PMS write-back on Confirm; deposit invoice (50/50); stall nudges.
- **P3 — Reply Classifier** (3rd agent): intent + new-enquiry detection → lifecycle recommendations.
- **P4 — Discounting engine**: Table #1 + Table #2 (four conditions, sequential-multiplicative,
  floor/ceiling), manager one-click per round, offers ledger, net-rate display.
- **P5 — Multi-space events**: N spaces, half-day slots, gala rental line + F&B; GST slabs.
- **P6 — Config editor + branding**: config → InsForge, editable UI, per-hotel logo/letterhead.
- **P7 — Metrics view** + **Evals harness** (CI on prompt changes).

**UI surfaces (Part 3), slotted into the phases:**
- P1 also delivers: proposal-field humanize + provenance "why"; displacement ratio/margin in KPIs
  + realistic interim forecast.
- P2 also delivers: the two-track workflow stepper (commercial + booking).
- P4/P5 also deliver: the Revenue section wired to the real engine (per-night rate curve +
  discounts given + occupancy/ADR/RevPAR, in ₹).
- P7 delivers the live Group Sales Overview (funnel + the four metrics).

---

## M. Discounting engine (dedicated) — end-to-end
**Context.** The single most commercially sensitive engine. Deterministic, config-driven, fully
auditable (every offer → `gs_offers`). Layers:
- **Table #1 — Volume matrix** (automatic): rooms × nights → baseline discount, baked into the
  first quote.
- **Table #2 — Condition grid** (negotiation): extra % gated by conditions, offered only when it
  helps close.
- **Human dial**: manager one-click approves/edits the AI-recommended concession.
- **Ceiling & floor**: the max concession is bounded; a deal can never be quoted below its
  displacement economic floor / margin floor.
- **Offer ledger**: prior offers remembered so the agent never re-concedes or contradicts itself.
**Flow (start → end).** first quote (Table #1) → client haggles → Reply Classifier flags
`negotiate` → engine computes eligible Table #2 conditions → recommends a concession (possibly
conditional) within the ceiling/floor → manager one-click approves → offer logged → repeat across
rounds, ratcheting toward the floor, never past it → accept / walk away / escalate if the ask
exceeds the ceiling.
**Open questions (being decided):** which conditions qualify; how discounts stack + cap; authority
tiers; multi-round progression; whether the discount shows as a line or a net rate.
**Decision (2026-09-02).**
- **Table #2 conditions** (all four qualify): early commitment, low-displacement dates,
  returning/loyalty client, F&B/ancillary attach.
- **Stacking: sequential (multiplicative)** — each qualifying discount applies to the running
  total, in a defined order, bounded by the ceiling and the displacement/margin floor.
- **Authority: agent recommends → manager approves ALL** (no auto-apply, no separate GM tier).
- **Multi-round: manager-driven each round** — the agent recommends a concession within the
  remaining floor room each round; the manager decides how far to actually move. Every offer is
  logged to `gs_offers` so nothing is re-conceded.
- **Display: show BOTH discounts itemised** (supersedes the earlier net-rate call) — Table #1
  volume as a line in the bifurcation *and* the Table #2 concession as a "Negotiated discount"
  line. Transparency over anchoring-avoidance.
- **Volume: Table #1 only** — dropped the volume rows from Table #2; the four conditions are
  early-commit, low-displacement, loyalty, F&B-attach.
- **Opening recommendation: full eligible stack, capped at the ceiling/floor**; manager trims.
- **Low-displacement gate: by displacement ratio** (displaced ÷ group revenue < threshold).
- Full spec + worked numbers in **`DISCOUNTING_ENGINE.md`**.

## N. Quality & presentation
**Evals (2026-09-02).** Build an eval harness: a labelled set of enquiry emails with expected
facts + reply-intents, run as a CI check on every prompt/model change so an edit on the Agents
screen can't silently regress the Fact Extractor / Reply Classifier. (Uses the existing Evals UI.)
**Branding (2026-09-02).** Proposals (email + PDF) carry the **per-hotel logo, colours, and
letterhead/footer** from config — required for real client-facing proposals and multi-hotel.

# Part 3 — UI surfaces to update (from the live walkthrough)
Three screens reviewed in-browser; all currently mock or stale. Decisions (2026-09-02):

## U1. Group Sales Overview → the "overall system view" (ref: overview-v2 @ :5173)
Supersedes the mock overview. A **value-weighted pipeline command-center** for the operator,
live from the backend, in ₹. Referenced contents (from the reference build):
- **Date-range selector** (7d / 30d / 60d).
- **KPI row**: AI resolution rate (handled without humans), avg collection time (enquiry →
  qualified), pending review (leads awaiting decision), conversion rate (booked / total).
- **"Where is my pipeline?"** — a value-weighted funnel (₹ + count at each stage) with flow arrows:
  Total pipeline → **Information Collection** {Fully Collected · Active Conversations [AI
  collecting] · Inactive [reactivating]} → **Decisioning** {Auto-approved · Needs Review [human] ·
  Awaiting Response [reactivating]} → **Booked Revenue**. Legend: pipeline flow / AI resolved /
  needs human / reactivation.
- **AI Activity**: Reactivation Queue (leads · ₹ at risk), Currently Collecting (active threads ·
  avg response time), Auto-decisions Today (approved · ₹).
- **Summary line**: "₹X potential across N inquiries; AI auto-resolved M deals; K leads (₹Y) need a decision."
The four metrics from §K live here too. **Resolved:**
- (a) **Autonomy — keep B (human approves every send).** So the reference's "98% AI resolution /
  auto-approved / handled automatically / no human intervention / follow-ups sent every 48h" is
  NOT literal for us. Reframe: the AI does all the *work* (extract, draft, price, nudge-draft),
  but a human clicks approve on every send. Labels adapt to "AI-drafted", "awaiting your
  approval", "approved & sent" — never "handled without humans".
- (b) **Valuation — counts until quoted.** Information-Collection stages show COUNTS only; ₹
  appears from Quoted → Decisioning → Booked (real quote totals). No pre-quote ₹ estimate.
(Plan phase P7. Reference build: overview-v2 @ :5173 — reference only, not the repo we build in.)

**Finalized spec (2026-09-02):**
- **Headline KPI = "AI-handled work %"** (share of pipeline steps done by AI vs humans), not
  "AI resolution / handled without humans". Plus avg collection time, pending review, conversion.
- **Pipeline funnel buckets** → **Information Collection** {Fully Collected · Active [AI drafting]
  · Inactive [reactivating]} → **Decisioning** {**Ready to send** (AI-drafted, awaiting one-click) ·
  **Needs review** (escalated/flagged) · **Awaiting response** (sent, waiting on client)} →
  **Booked**. (No "Auto-approved" bucket.) Counts in Information Collection; ₹ from Decisioning on.
- **Reactivation** = AI drafts the nudge, **manager approves each** (consistent with B).
- **Scope = pipeline command-center only** — no architecture/"how it works" view (supersedes the
  earlier "architecture map" pick; the reference pipeline dashboard IS the overview).

## U2. Deal Overview — workflow, proposal fields, displacement (`/sales-agent-4a`)
- **Workflow stepper → two tracks**: a *commercial* track `Collecting → Quoted → Sent` and a
  *booking* track `Accepted → Held → Deposit → Confirmed` (Declined/Expired branches). (P2)
- **Proposal fields**: humanize values (`GRAND_BALLROOM`→Grand Ballroom, `DINNER_PLATINUM`→Platinum
  Dinner, `DLX`→Deluxe, booleans→Yes/No); reflect the new data model (room mix, N spaces w/
  half-day slots, dinner guests, account); show **provenance** ("why" per fact, from
  message_id+span); de-dupe. (P1/P2)
- **Displacement** (done 2026-10-02): the lead Revenue tab shows the engine's hotel revenue
  without vs with the group, **uplift %** (drives the verdict), economic floor and a by-night
  table; the forecast is a generated 18-month per-date table (ARCHITECTURE §11).
  (Interim: improve the hardcoded forecast; production: real RM API — the gate.) (P1)

## U3. Revenue section (`/sales-agent-4a` → Revenue) — currently entirely mock ($ Sep dates)
Wire to the **real pricing engine**, in ₹:
- **Pricing & quote**: real per-night room rates showing the **rate curve** (weekend +8%, peak
  +25%) and **the discounts we're giving** (Table #1 volume, and any Table #2 concession) — i.e.
  exactly what room pricing/discount the client receives per night.
- **Revenue-management metrics** per the RM trio: **expected fill rate (occupancy)**, **ADR**
  (= "ODR" pending confirmation — group's effective daily room rate), **RevPAR**, alongside
  displaced revenue and net contribution. (P4 discounts + P5 multi-space + a revenue view.)

## Open-questions log
(see each section; answers get promoted into Decision blocks)

## Decision log
- **2026-09-02** — End-state: **full cycle to confirmed booking** (A).
- **2026-09-02** — Autonomy: **human approves every send**, no autopilot (B).
- **2026-09-02** — Discount: **AI proposes within floor, manager one-click approves** (C).
- **2026-09-02** — Spaces: **conference + gala as two priced, availability-checked spaces** (D).
- **2026-09-02** — Hold: **manager places a courtesy hold per deal via a button** (E).
- **2026-09-02** — Contract: **off-system** (agent commercials only) (A).
- **2026-09-02** — Deposit: **invoice/offline**, manager marks paid; no payment processing (A).
- **2026-09-02** — Escalate on all four triggers (out-of-capacity, below-floor, over-ceiling, low-confidence) (H).
- **2026-09-02** — Reply Classifier = **3rd AI agent** (intent + new-enquiry detection), drives lifecycle recommendations (G).
- **2026-09-02** — Validity: **per-hotel default, auto-release hold on expiry → Recapture** (E).
- **2026-09-02** — Threading: **one active deal per sender**, classifier can spawn a new deal (G).
- **2026-09-02** — Onboarding: **Config editor UI (Phase 2)**, config → InsForge (I).
- **2026-09-02** — Deal memory: **offers in InsForge audit, skip mem0 in v2** (J).
- **2026-09-02** — Provenance: **full `{value, message_id, source_span}` per fact** (F).
- **2026-09-02** — Confirm race: **optimistic + manager override** (E).
- **2026-09-02** — Metrics: **conversion, net contribution booked, latency, manager time saved** (K).
- **2026-09-02** — Deposit: **50% on confirm, 50% before arrival** (L).
- **2026-09-02** — Proposal terms: **none in the email** (all terms in the off-system contract) (L).
- **2026-09-02** — GST: **slab by tariff** (12% ≤7500, 18% >7500; 18% banquet/F&B) (L).
- **2026-09-02** — Discounting: **build a dedicated discounting engine**, designed end-to-end (M).
- **2026-09-02** — Discount engine: **all four conditions; sequential-multiplicative stacking;
  manager approves all; manager-driven rounds within the floor; offers logged** (M).
- **2026-09-02** — Spaces: **N spaces, half-day slots, gala = rental line + F&B** (D, supersedes earlier "two spaces").
- **2026-09-02** — Clarify rounds: **configurable per hotel (~3) then escalate** (G).
- **2026-09-02** — Stalls: **auto-draft nudge → Recapture, then escalate** (G).
- **2026-09-02** — Attachments: **extractor reads PDFs/spreadsheets** (F).
- **2026-09-02** — Stakeholders: **primary contact + keep CC in loop** (G).
- **2026-09-02** — Manager model: **single manager / shared queue** (B).
- **2026-09-02** — Notifications: **in-app queue + escalation alerts + Slack/Teams (later)**, no email (H).
- **2026-09-02** — Escalation UI: **dedicated queue + deal flag** (H).
- **2026-09-02** — Multi-tenant: **decide later; single-tenant v2, tenant-ready model** (I).
- **2026-09-02** — Discount display: **show both discounts itemised** (Table #1 + Table #2 lines) (M).
- **2026-09-02** — Volume: **Table #1 only**; four Table #2 conditions; low-displacement by ratio (M).
- **2026-09-02** — Discount spec written → `DISCOUNTING_ENGINE.md` (M).
- **2026-09-02** — Inbox: **dedicated group-sales mailbox per hotel** (replaces allowlist hack) (G).
- **2026-09-02** — Data freshness: **real PMS/RM API is the production gate**; dummy/hardcoded = demo-only (I).
- **2026-09-02** — Accounts: **model company → many deals**; auto-derives loyalty, fixes threading (G).
- **2026-09-02** — Booking handoff: **status only in v2**; PMS write + BEO manual until real PMS adapter (A).
- **2026-09-02** — Hold locks **both price and inventory** for the validity window (E).
- **2026-09-02** — Account matching: **manual (manager picks/creates) in v2** (G).
- **2026-09-02** — Discount defaults locked: fnb_attach_min ₹5L, low-disp ratio <0.35, over-ceiling → escalate-with-dangle (M).
- **2026-09-02** — UI: Overview → **live metrics view** (funnel + 4 metrics), replace mock (U1).
- **2026-09-02** — UI: workflow stepper → **two tracks** (commercial + booking) (U2).
- **2026-09-02** — UI: proposal fields → **humanize + new data model + provenance + dedupe** (U2).
- **2026-09-02** — UI: displacement → **show ratio + margin %; realistic forecast** (U2).
- **2026-09-02** — UI: Revenue → **real engine: per-night rate curve + discounts given + occupancy/ADR/RevPAR, ₹** (U3).
- **2026-09-02** — Currency: all money is **₹ INR** (fix the `$` bug) (U3).
- **2026-09-02** — UI: Overview → value-weighted **pipeline command-center** (ref: overview-v2), supersedes mock; the four metrics live here (U1).
- **2026-09-02** — Autonomy re-confirmed: **human approves every send**; overview's "auto/no-human" framing reframed to "AI-drafted / awaiting approval / approved & sent" (B/U1).
- **2026-09-02** — Pipeline valuation: **counts until quoted**; ₹ only from Quoted onward (U1).
- **2026-10-02** — Demo tenant is now **Wyndham Grand Chicago** (downtown Chicago). All money is **USD**
  (prices converted from INR at 83, then rounded). Tax: **17.4% on rooms, 11.75% on venue/AV/F&B**
  (Chicago-style), discounts taxed at the blended rate. **Supersedes** the INR/₹ and GST decisions above;
  read ₹ in this doc as $.
- **2026-09-02** — Overview headline KPI = **AI-handled work %**; Decisioning = **Ready-to-send / Needs-review / Awaiting-response**; reactivation = **AI-drafts, manager approves each**; **pipeline command-center only** (U1).
- **2026-09-02** — Evals: **labelled test set + CI check on prompt/model changes** (N).
- **2026-09-02** — Branding: **per-hotel logo + letterhead on proposals** (N).
