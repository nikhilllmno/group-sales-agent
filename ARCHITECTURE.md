# AI Group Sales Agent — Architecture & Plan

Status: locked plan, not yet implemented. Last updated 2026-09-01.
Companion docs: `DUMMY_PMS.md` (v1 PMS stand-in), `WYNDHAM_GRAND_DEMO.md`
(a concrete, buildable tenant example).

An agent that handles inbound group enquiries end to end over email: reads the
enquiry, works out what it still needs, asks for it, and replies with a priced
proposal and confirmed availability. When it can't price something, it hands off
to a human rather than guessing. Today a sales manager does this in 1–3 days;
whoever replies first with a real number usually wins, so response time is the
product.

---

## 1. Problem statement (finalized)

**Mission.** Turn an inbound group-enquiry email into a priced,
availability-confirmed proposal in minutes, drafted by an agent and one-click
approved by a sales manager. Language by the model; every number and every rule
by deterministic, per-hotel config.

### Locked decisions

- **Autonomy:** agent runs the full pipeline and drafts the complete proposal; a
  **human approves every outbound send.**
- **Budget handling:** optimizer targets **closest-to-requested-scope within
  budget**; if infeasible, it **asks the client which items are hard vs
  flexible**, then searches over hotel-defined levers (date +/- days, room-type
  swap, drop/downgrade item), pricing every candidate through the engine.
- **Availability:** **real PMS API** — query live inventory and place real holds.
- **Config authoring:** **editable tables** for structured data +
  **natural language** for rules/SOPs, **compiled** into the deterministic rule
  set.

### Invariants (non-negotiable)

1. Every number in any outbound email — rough or final — comes from the pricing
   engine, never the model. The only non-engine numbers are explicit, logged manager
   overrides at the approval gate (§13.4), labeled as manual in the audit trail.
2. Nothing hardcoded per property; hotel #40 onboards with config only.
3. Full provenance: extraction emits `{field, value, source_span, message_id}`;
   each quote line carries `{amount, derived_from, rule_id/rule_trace}`.
4. Availability is real: a stated-open date has been checked and held.
5. No rate or outside policy -> escalate to a human with context; never guess.
6. **No speculative holds** — hold only at the point of human approval on a real
   proposal; rough quotes are explicitly "subject to availability."
7. Low-confidence extractions become a confirm-question, never a silent fact.

### Scope

**In (v1):** intake + clarifying questions, deterministic quote, nested
cross-sell, budget-fit optimizer (client-in-the-loop), negotiation (policy over a
pre-approved discount grid), escalation, real availability + holds, front-desk
email composition (Email agent), revision chat at the approval gate, a formal
**proposal PDF** (built anytime, sent only when pricing is final), and
human-approve-before-send.

**Two outbound artifacts:** an informal **rough quote in the email body** ("subject
to availability"), iterated during collection; and a formal **proposal PDF**, the
final deliverable, sent once every pricing-affecting question is answered.

**Out (v1):** fully autonomous send, multi-language, contract/invoice generation,
downstream event operations after the booking is won, CRM pipeline management.

**Assumptions:** English only; one enquiry = one email thread; approver is the
property's sales manager; specific PMS and inbox integration are abstracted behind
adapters.

---

## 2. The one idea the whole system hangs on

There is exactly **one open-ended agentic loop** (the orchestrator). Everything
else is either a **bounded AI call** (extract, phrase, pick-a-move — structured
in, structured out, no freedom over numbers) or a **pure deterministic service**
(price, evaluate rules, search, check inventory). The model is never trusted with
a number or a policy decision — only with language and with choosing among
options the config already defined.

### Three tiers

```
TIER 1  ORCHESTRATION            One Claude Agent SDK session per email thread.
        (AI control loop)        Resumable. Loads EnquiryState, decides the next
                                 action, calls tools. Owns no numbers, no rules.

TIER 2  DETERMINISTIC ENGINE     Pure, unit-testable, no model. This IS the hotel.
        (the hotel, encoded)     - pricing_engine    - rule_engine
                                 - budget_optimizer  - escalation_check
                                 - displacement_analyzer

TIER 3  I/O ADAPTERS             Email in/out (+approval gate), PMS adapter
        (plumbing)               (inventory + holds; DUMMY PMS in v1 — see
                                 DUMMY_PMS.md), forecast_api (external RM: ADR/
                                 occupancy/RevPAR; HARDCODED in v1), config store
                                 (tables + compiled rules), audit log, chat memory
                                 (mem0). Structured state/config/holds/audit =
                                 InsForge; conversation memory = mem0. All API keys
                                 in env. Everything property-specific is data.
```

The CTO's "remove-item subagent" and "negotiation agent" are **not** separate
reasoning agents. Removing items is a deterministic search; negotiation is a
bounded pick from a grid. Making them agents would hand reasoning-over-numbers to
a model, violating invariant #1. They are tools the one orchestrator calls.

---

## 3. The AI / deterministic boundary

| Concern | Layer | Why |
|---|---|---|
| Extract facts from prose | **AI** (bounded tool) | Pure language understanding |
| *Which* questions to ask next | **Deterministic** (rule engine) | It's the config graph; AI only phrases |
| Phrasing questions / tone | **AI** | Language |
| Rough **and** final pricing | **Deterministic** | Contractual; from rate cards |
| Applying defaults / assumptions | **Deterministic** | Config-driven policy |
| Cross-sell dependency resolution | **Deterministic** | Config graph |
| Budget search over levers | **Deterministic** | Enumerate + price each; never estimate |
| Interpreting "which are flexible" | **AI** (extract) -> **DET** (search) | AI reads reply, engine searches |
| Availability + holds | **Deterministic** (PMS adapter) | Real inventory |
| Negotiation: which concession | **AI** picks from grid -> **DET** prices it | Bounded choice; number from engine |
| Escalation trigger | **Deterministic** | Rule: no rate / out of policy |
| Forecast (ADR / occupancy / RevPAR) | **External API** (input) | System of record; stamped with provenance |
| Displacement / profitability math | **Deterministic** | Arithmetic over forecast inputs |
| Draft the email | **AI** renders a **locked** Quote | Language around fixed numbers |
| Approve & send | **Human** | Contractual gate |

---

## 4. The intake state machine ("does it keep collecting facts?")

Yes — but as a **data-driven state machine, not model judgment.** Intake is a
hotel-configured schema of fields. Each field:

```yaml
- id: num_rooms
  event_type: accommodation
  datatype: int
  policy: MUST_ASK            # MUST_ASK | DEFAULT(value) | OPTIONAL
  depends_on: []             # field only "active" when these conditions hold
  affects_pricing: true
  suggest: room_mix          # deterministic best-fit recommendation when the field is unknown
  cross_sell: []

- id: conference_dinner
  event_type: conference
  datatype: bool
  policy: DEFAULT(false)      # "assume no conference room" -> flagged in email
  depends_on: [{field: needs_conference, equals: true}]
  affects_pricing: true
  cross_sell: [dinner_package]   # nesting starts here

- id: dinner_package
  policy: OPTIONAL
  depends_on: [{field: conference_dinner, equals: true}]
  cross_sell: [drinks_package]   # dinner -> drinks -> drinks_package (nested)
```

The **rule engine** takes current facts and computes deterministically:

- `missing_required` — MUST_ASK fields that are *active* (deps satisfied) and unknown
- `applicable_defaults` — DEFAULT fields still unknown -> fill + record an **assumption**
- `next_questions` — required first; once required satisfied -> optional + cross-sell
- `can_rough_quote` — all MUST_ASK satisfied (defaults filling the rest)
- `can_final_quote` — all pricing-affecting fields known or defaulted-and-accepted

The "plan" is literally the resolved field set plus which fields are
known/missing/defaulted. The model's only jobs are (1) pull values out of prose
and (2) word the questions. **Readiness to quote is computed, not judged.**

### 4.1 The Intake agent — the DB-driven form

The intake form is **loaded from the database** (per hotel, versioned) — never
hardcoded. It is the field schema above plus, for the live enquiry, a view of
what's given, what's left, and what's assumed:

```
IntakeForm(hotel_id) -> [Field{id, datatype, policy, depends_on, affects_pricing, suggest, cross_sell}]
IntakeView(state)    -> { given: [...], missing_required: [...], defaults_applied: [...],
                          suggestions: [...], next_questions: [...] }     # rule_engine + suggesters
```

Each turn the Intake agent: extract facts (AI) -> evaluate the form (rule_engine) ->
run suggesters for unknown fields (4.2) -> phrase the next questions + suggestions +
cross-sell offers (AI). It only ever **proposes**; a value becomes a fact when the
client confirms, or a DEFAULT auto-fills (flagged as an assumption).

**How extraction is ensured (AI proposes, deterministic gates ensure).** The
extractor emits *candidate* facts that must survive gates before entering state:
1. **Schema-forced output** — constrained to the form's typed fields (int/date/enum/
   bool); it cannot emit an undefined field or an out-of-enum value.
2. **Provenance mandatory** — each fact cites `{source_span, message_id}`; a fact it
   can't anchor to a sentence is dropped.
3. **Confidence gate** — below threshold -> a confirm-question, never a silent fact.
4. **Deterministic validation** — type / enum / range / date-validity
   (`num_rooms>0 and <=capacity`, checkout>checkin); invalid -> confirm.
5. **Cross-field consistency** — "3-day / 14-16 Apr" (3 days = 2 nights), guests-vs-
   rooms; conflict -> confirm.
6. **No cross-concept inference** — `num_rooms` is set only from an explicit room
   count, never derived from guests (guests feed the room *suggestion*, §4.2).
7. **Human approval** on every send, and **offline evals** (labelled emails ->
   per-field precision/recall) so extraction is tested, not hoped for.

### 4.2 Suggesters — deterministic best-fit recommendations

A field may carry a `suggest` hook: a deterministic function that, from the
requirement + inventory/capacity config, proposes a best-fit value the agent offers
(client confirms or overrides). Suggestions are **computed, not guessed**, only fire
for an **unknown** field (an explicit client value always wins), and the number
behind them still comes from the engine.

**`room_mix` — fit guests into rooms.** Occupancy is the divisor (stated or a
flagged default), then allocate over *available* types by the hotel's ladder:

```python
room_mix(guests, occupancy_pref, available_by_type, rate_cards, policy):
    rooms_need = ceil(guests / capacity(occupancy_pref))   # 250 twin -> 125
    plan, rem = [], rooms_need
    for t in order_by(policy, available_by_type):          # cheapest | preferred-cat | fewest-types
        take = min(rem, available_by_type[t])              # only what's free on the dates
        if take: plan.append((t, take)); rem -= take
        if rem == 0: return plan                            # e.g. [(Standard, 125)]
    return SHORTFALL(rem)                                   # -> date shift (§9.1) / escalate
```
Example: 250 guests, twin-share, inventory {Standard 300, Deluxe 150, Suite 50} ->
**125 Standard**; if only 90 Standard free -> **90 Standard + 35 Deluxe**; if total
availability < 125 -> shortfall. Occupancy is surfaced ("125 *twin-share*"); an
executive-singles override -> 20 single + 115 twin = 135 rooms.

**`best_hall` — pick the suitable meeting room.** Capacity is **layout-dependent**;
filter on hard constraints, then rank smallest-sufficient (the locked policy):

```python
best_hall(pax, layout, needs, date, rooms):
    fit = [r for r in rooms if r.capacity[layout] >= pax        # fits the requested layout
                            and r.available(date)               # free that day
                            and needs.issubset(r.features)]     # projector/stage/dance-floor...
    if not fit: return ESCALATE
    fit.sort(key=lambda r: (r.capacity[layout], r.rate))        # smallest-sufficient, then cheaper
    return {recommend: fit[0], upgrade: fit[1] if len(fit) > 1 else None}
```
Example: 300-pax plenary (theatre), needs AV -> both Grand Ballroom (theatre 1,500) and
Riverview (theatre 400) fit -> **recommend Riverview (400, cheaper) + mention Grand Ballroom**.
Features are hard filters (a gala needs banquet layout + dance floor) *before*
ranking. **Divisible sections are first-class candidates** (a 200-pax event lands in
a Grand Ballroom section, not the whole ballroom); **outdoor venues are offered only with
a weather-backup caveat**.

**`plan_spaces` — multi-session events.** A conference is usually several sessions
(plenary + N breakouts + gala), each `{pax, layout, needs, time_window}` derived from
the agenda. Assign each a venue, greedily, respecting **time-overlap and unit-overlap**
(a section booked in a window blocks its parent ballroom in that window — PMS unit
model, `DUMMY_PMS.md` §4.1):

```python
plan_spaces(sessions, venues):
    plan, occupied = {}, defaultdict(list)         # unit -> [windows taken]
    for s in sort_by_priority(sessions):           # plenary / largest first
        cands = [v for v in venues
                 if v.capacity[s.layout] >= s.pax and s.needs <= v.features
                 and units_free(v, s.window, occupied)]   # unit + time overlap check
        if not cands: return UNPLACEABLE(s)         # -> escalate / suggest alt date or venue
        v = min(cands, key=lambda v: (0 if reuses_room(v, plan) else 1,  # reuse a room across
                                      v.capacity[s.layout], v.rate))      # non-overlapping sessions
        plan[s] = v
        for u in v.units: occupied[u].append(s.window)   # + a turnaround gap on layout change
    return plan
```

Preferences it encodes: **reuse** a room across non-overlapping sessions (plenary
hall reset to the gala banquet at night — with a turnaround gap for the layout
change), keep **breakouts adjacent** to the plenary (config adjacency), and stay
**smallest-sufficient** per session. Anything it can't place -> escalate with the
gap. `best_hall` is just `plan_spaces` with one session.

`cross_sell` offers follow the config edges (conference -> dinner -> drinks).

### 4.3 The Deployer agent — quote from the minimum, then recalculate

The moment `can_rough_quote` is true (all MUST_ASK satisfied, defaults filling the
rest), the **Deployer** builds a deterministic quote from the *minimum required* —
without waiting for optional/cross-sell answers — and **recalculates** on every new
answer (an optional field, a cross-sell, or an override):

```python
Deployer.on_state_change(state):
    if not rule_engine.can_rough_quote(state.facts): return            # Intake keeps collecting
    cfg   = build_config(state.facts, apply=defaults + accepted_suggestions)
    quote = pricing.quote(cfg, tables, ruleset)       # rough first; refined on every later answer
    state.quote  = quote                               # each recompute is strictly more accurate
    state.status = QUOTED_ROUGH if optional_outstanding(state) else QUOTED_FINAL
```

So Intake keeps collecting and suggesting *while* the Deployer has already put a real
engine-priced number in front of the client, tightening it as facts land. That is
the "reply first, refine later" loop, split across the two agents. (Both are roles in
the one orchestrator, backed by the deterministic engines — not separate reasoning
agents; see §13.)

### Per-enquiry state (durable, keyed by thread)

```python
EnquiryState:
  thread_id; hotel_id
  status: COLLECTING | QUOTED_ROUGH | REFINING | AWAITING_BUDGET_CONSTRAINTS
        | AWAITING_AVAILABILITY | DRAFT_READY | ESCALATED | WON | LOST
  facts:       {field_id -> {value, source_span, message_id, confidence}}
  assumptions: [{field_id, default_value}]        # defaults -> MUST surface in email
  quote:       Quote | None
  displacement: DisplacementResult | None          # verdict + net contribution + ratio
  holds:       [{resource, dates, hold_id, expires}]
  budget:      {amount, currency} | None
  negotiation_round: int = 0                       # 0 = none; 1+ = price-objection rounds
  discount_given: money = 0                        # cumulative Table #2 discount given so far
  overrides:   [{type, target, from, to, by, at, note}]   # gate-chat changes, this enquiry only (§13.4)
  revision_log:[{feedback, kind, diff, at}]        # every approval-gate revision, for audit
  pending_confirms: [Fact]                         # low-confidence -> confirm, not fact
  transcript:  ref -> mem0                          # conversation memory lives in mem0 (see below)
  audit_log:   ref -> InsForge (append-only)
```

**Where state lives.** The structured `EnquiryState` above (facts+provenance,
status, quote inputs, negotiation state, overrides), the versioned config, the PMS
holds, and the append-only `audit_log`/`revision_log` are all in **InsForge**
(exact, transactional, immutable). The **conversation/chat memory** — the email
thread and the revision-chat dialogue — lives in **mem0**, giving the agent
continuity across turns without polluting the structured record. The quote is a pure
function of facts + config, so it is reproducible, not "remembered."

The orchestrator is stateless between emails; each inbound email = load state
(InsForge) + recall chat memory (mem0) -> run loop -> persist. This makes a 3-day,
multi-reply thread survive restarts. All API keys (mem0, InsForge, model) come from
env.

---

## 5. End-to-end flow

```
NEW INBOUND EMAIL on thread
      |
      v
[AI]  extract_facts ---------> merge into state.facts (provenance + confidence)
      |
      v
[DET] rule_engine.evaluate(state)
      |   -> missing_required, defaults, next_questions, readiness flags
      v
   missing_required empty?
      |
  +---+----+
  NO       YES
  |         |
  |         v
  |   [DET] pricing_engine.quote(config + defaults)  -> ROUGH quote
  |         |        (each default flagged as an assumption)
  |         v
  |     budget stated?
  |         |
  |    +----+-----+
  |    NO         YES
  |    |           |
  |    |           v
  |    |     [DET] optimizer: does requested scope fit budget?
  |    |           |
  |    |      +----+-----+
  |    |     YES         NO
  |    |      |           |
  |    |      |           v
  |    |      |     [AI] ask client: which items HARD vs FLEXIBLE?
  |    |      |           |  status=AWAITING_BUDGET_CONSTRAINTS, persist, wait
  |    |      |           v  (on reply) optimizer.search(levers) -> ranked configs
  |    |      |           |
  |    v      v           v
  |  [DET] pms.check_availability (read only; NO hold on rough)
  |    |
  |    v
  |  requested dates available?
  |    |
  |  +-+---------------+
  |  YES               NO
  |    |               |
  |    |          budget stated?
  |    |          +----+-----+
  |    |          NO         YES
  |    |          |           |
  |    |          v           v
  |    |  find_available   optimize_to_budget
  |    |  _dates(±10)      (±10, availability-filtered)
  |    |  -> suggest        -> affordable + bookable
  |    |     nearest dates     options (or escalate)
  |    v          v           v
  |  [DET] forecast_api + displacement_analyzer -> profitability verdict
  |    |    (displaced rooms/revenue, net contribution, ratio;
  |    |     MARGINAL/UNPROFITABLE -> force manager review)
  |    v
  |  [AI] draft_email(locked quote + assumptions + verdict + optional/cross-sell questions)
  |    |
  v    v
[AI]  [HUMAN] sales manager reviews -> approve -> (final only) pms.place_hold -> send
ask        |
required   v
questions  persist state, wait for next reply -> loop (refine as facts arrive)

ANYTIME: rule_engine/pricing hits no-rate / out-of-policy
         -> escalation_check -> hand to human WITH context (status=ESCALATED)
```

---

## 6. (d) Hotel knowledge base — structured tables

Scoped by `hotel_id` in Postgres. Live inventory lives in the **PMS**, not here;
config holds *definitions and prices*, PMS holds *availability*.

```
room_types      : hotel_id, id, name, max_occupancy, occupancy_modes[single,double]
rate_cards      : hotel_id, room_type_id, occupancy, base_rate, currency
rate_modifiers  : hotel_id, applies_to(room_type|*), condition_expr, type, value, order
volume_matrix   : hotel_id, applies_to(room_type|*), room_band, night_band, discount
conference_rooms: hotel_id, id, name, capacity_by_layout{theatre,banquet,classroom,ushape},
                  features[projector,stage,dance_floor,natural_light,...], half_day_rate, full_day_rate
equipment       : hotel_id, id, name, unit_price, unit(per_day|per_event)
fnb_packages    : hotel_id, id, name, meal(bfast|lunch|dinner), per_person_price, min_pax
drinks          : hotel_id, id, name, unit(per_person|per_unit), price
discount_grid   : hotel_id, id, lever, condition_expr, max_value, floor_expr, authorizer
```

### Pricing "in different conditions" = base rate + ordered modifiers

A rate is never a single number; it's a base plus a stack of conditional
modifiers resolved in order:

```python
resolve_rate(item, context):          # context = {dates, occupancy, num_rooms, nights,...}
    rate = base_rate(item, context)                    # rate_cards lookup
    for m in rate_modifiers(item) ordered by m.order:
        if eval(m.condition_expr, context):            # restricted evaluator, NOT eval()
            rate = apply(m.type, rate, m.value)         # percent | flat | override
    rate = apply_volume(rate, volume_matrix(item, context))   # rooms x nights (see below)
    return rate, applied_modifier_ids, volume_cell      # ids + cell -> provenance
```

Example modifier rows for a room (per-night surcharges):

| condition_expr | type | value | order |
|---|---|---|---|
| `dow in [FRI,SAT]` | percent | +0.08 | 1 |
| `date in PEAK` | percent | +0.25 | 2 |

`condition_expr` is a **restricted expression language** over the facts,
evaluated by a small whitelisted evaluator — never `eval()`, never an LLM. In the
table UI, ops build these with dropdowns; the UI emits the expression. One
evaluator serves both rate modifiers and rule conditions.

### The volume discount depends on rooms AND nights (a 2D matrix)

Group value is really **room-nights**, so the volume discount is not two
independent modifiers — it is a single lookup keyed on *both* dimensions at once.
Banded on each axis so exactly one cell matches (unambiguous, deterministic):

```
volume_matrix (discount % off base room rate):
                 1 night   2 nights   3+ nights
   1-49 rooms      0%         3%          5%
   50-149 rooms    8%        11%         14%
   150+ rooms     15%        19%         22%
```

```python
apply_volume(rate, cell):        # cell = matrix[room_band(num_rooms)][night_band(nights)]
    return rate * (1 - cell.discount)     # exactly one cell matches; recorded for provenance
```

This replaces the old separate "group discount (rooms)" and "LOS discount
(nights)" rows: a 50-room / 1-night booking and a 50-room / 4-night booking are
genuinely different commitments and now price differently. It's authored as an
editable 2D table (add a row band or a column band -> more granularity, no code),
and each quote line records the exact cell hit.

---

## 7. (e) SOPs — natural language, and the split

An SOP is prose written by sales/ops. Its contents map onto rule types — plus one
part that stays language:

| SOP says (natural language) | Compiles to | Layer |
|---|---|---|
| "Always get room count and dates before quoting." | field policies `MUST_ASK` | Deterministic |
| "If they don't mention a conference room, assume none." | `DEFAULT(false)` | Deterministic |
| "When they book dinner, offer our drinks packages." | cross-sell edge | Deterministic |
| "Groups over 500 rooms need GM approval." | escalation predicate | Deterministic |
| "Anything we don't have a rate for, escalate." | escalation predicate | Deterministic |
| "You may offer up to 5% off for a commit within a week." | discount-grid entry | Deterministic |
| "Warm, concise, never pushy; sign off as the events team." | prompt fragment | **AI (drafter)** |

**Voice never becomes a rule.** It's a natural-language snippet injected into
`draft_email`. The compiler routes it there.

---

## 8. (f) Compiling SOPs + tables into the deterministic layer

The single most important decision: natural-language SOPs are compiled into
deterministic rules **once, offline, and a human approves the result** — they are
**not** interpreted live by a model. That buys determinism (same enquiry -> same
price), auditability (every rule has an ID), and testability.

```
draft_ruleset = compile_sop(sop_text, known_tables):

  # STAGE 1  EXTRACT  (model-assisted, structured output only)
  candidate = LLM_extract(sop_text, schema=RULE_DSL, catalog=known_tables)
    # LLM's ONLY job: prose -> typed DSL. It invents no numbers; it references
    # item ids that must already exist in the tables.

  # STAGE 2  VALIDATE  (pure deterministic — catches the model's mistakes)
  errors  = schema_check(candidate)              # fits RULE_DSL types?
  errors += reference_check(candidate, tables)    # every referenced id exists?
  errors += conflict_check(candidate)             # dup defaults? required+default clash?
                                                  # cross-sell cycle? contradictory escalations?
  errors += coverage_check(candidate, tables)     # every affects_pricing field has a rate?
  if errors: return REJECT(errors)                # never reaches a human half-broken

  # STAGE 3  HUMAN REVIEW
  show diff(current_ruleset -> candidate)          # ops see EXACTLY what will execute
  if not approved: return HELD

  # STAGE 4  PUBLISH
  ruleset = version(candidate)                     # immutable, versioned, timestamped
  store(hotel_id, ruleset)                          # runtime loads this; SOP text archived
  return ruleset
```

**Re-validation on table change:** when a table changes (e.g. a package is
deleted), re-validate the live ruleset on save, turning a would-be runtime
escalation into an authoring-time error.

### The compiled ruleset (the DSL the runtime executes)

```yaml
version: 2026-09-01T10:00Z#7
fields:
  - {id: num_rooms,          policy: MUST_ASK, affects_pricing: true}
  - {id: dates,              policy: MUST_ASK, affects_pricing: true}
  - {id: needs_conference,   policy: DEFAULT, value: false}
  - {id: conference_dinner,  policy: OPTIONAL, depends_on: [{needs_conference: true}]}
  - {id: dinner_package,     policy: OPTIONAL, depends_on: [{conference_dinner: true}]}
cross_sell:
  - {when: {conference_dinner: true}, offer: [dinner_package]}
  - {when: {dinner_package: SET},     offer: [drinks_package]}   # nesting
escalation:
  - {id: esc_large_group, when: "num_rooms > 500",       reason: "GM sign-off > 500"}
  - {id: esc_no_rate,     when: "pricing.missing_rate",  reason: "No rate for requested item"}
negotiation:
  - {id: early_commit, lever: percent_discount, max: 0.05,
     condition: "commit_within_days <= 7", floor: "rack * 0.80"}
voice_fragment: "Warm, concise, never pushy. Sign off as 'The Events Team'."
```

The deterministic layer = **tables + this compiled ruleset**, executed by two pure
engines (pricing, rule) plus the PMS adapter.

---

## 9. Budget optimizer (client-in-the-loop, closest-to-requested)

Optimizer moves *what they get* (scope) to fit a budget. Distinct from
negotiation, which moves *what they pay* for fixed scope.

### Config it needs (hotel-supplied, compiled from SOP)

```yaml
levers:
  - {id: shift_dates,    dimension: dates,     transform: shift, range: [-10, +10]}
  - {id: downgrade_room, dimension: room_type, transform: step_down, ladder: [SUITE,DBL,STD]}
  - {id: reduce_nights,  dimension: nights,    transform: decrement, min: 1}
  - {id: drop_item,      dimension: cross_sell, transform: remove,  items: [drinks_package]}
  - {id: downgrade_pkg,  dimension: fnb,       transform: step_down, ladder: [PREMIUM,STD,BASIC]}

# what "closest to requested" MEANS, numerically (from SOP prose):
# "Prefer shifting dates over downgrading rooms. Drop drinks before dinner."
deviation_weights: {dates: 1, room_type: 5, drop_drinks: 2, drop_dinner: 10, nights: 4}
# hard-labeled dimensions get infinite weight (frozen, never touched)
```

### Algorithm

```python
optimize_to_budget(requested, B, ruleset, tables):
    q0 = pricing.quote(requested)
    if q0.total <= B:
        return [Candidate(requested, q0, deviation=0)]           # already fits

    if not state.constraint_labels:                              # need labels first
        ask_client(itemized_list(requested), "which are firm, which are flexible?")
        state.status = AWAITING_BUDGET_CONSTRAINTS
        return WAIT                                              # loop pauses, resumes on reply

    flexible = [d for d in requested.dims if labels[d] == FLEXIBLE]
    levers   = applicable_levers(flexible, tables)              # frozen dims excluded

    candidates = []
    for combo in bounded_enumerate(levers, cap=MAX_CANDIDATES):  # e.g. cap=500
        cfg = apply(requested, combo)                           # only touches flexible dims
        if not pms.check_availability(cfg).ok: continue         # candidate must be AVAILABLE too
        q   = pricing.quote(cfg)                                 # EVERY number from the engine
        if q.total <= B:
            candidates.append(Candidate(cfg, q, deviation_cost(cfg, requested)))
    if bounded_enumerate.was_capped: log("search capped at %d; not exhaustive", cap)

    if not candidates:
        escalate("budget infeasible even with all flexible levers", context)
        return ESCALATE

    return sort(candidates, by=(deviation_cost, -margin))[:3]    # top-3, human picks
```

- **No estimation** — every candidate priced by the real engine.
- **Bounded and honest** — small space (only flexible dims move); logs if capped
  (no silent truncation). Swap `bounded_enumerate` for beam search if levers
  explode.
- **Human/client owns the trade-offs** — the client labels hard/flexible; top
  options go through the approval gate. The optimizer never silently discounts to
  hit budget (that's a concession -> grid only).

### 9.1 Two date-search paths — availability vs budget

A date shift can be triggered by two different problems; route on **whether a budget
was stated**:

```
after the Deployer builds cfg + quote:
  avail = pms.check_availability(cfg)
  if avail.ok:
     if budget and quote.total > budget:  -> optimize_to_budget(cfg, budget, ...)   # over budget
     else:                                -> proceed (quote + questions / proposal)
  else:                                    # requested dates lack inventory
     if budget:  -> optimize_to_budget(cfg, budget, ...)   # search ±10 for AVAILABLE + affordable
     else:       -> find_available_dates(cfg.block, cfg.dates, window)  # AVAILABILITY path
```

**Availability path (no budget stated).** `find_available_dates` is a deterministic
PMS-driven search: for each candidate date range in the window (config, default
±10 days), query the PMS for the requested room block, keep ranges that fully fit,
rank by closeness to the requested dates, return the best few. The Email agent then
offers them ("your dates are fully committed; the closest we can host your group is
9-12 April — would that work?"). It may also offer a **room-type split** (e.g.
DLX+CLUB) as an alternative to moving dates, if config allows.

```python
find_available_dates(block, requested, window=±10):
    options = [r for r in date_ranges_within(requested, window)
                 if pms.check_availability(with_dates(block, r)).ok]
    return sort(options, by=days_shifted_from(requested))[:3]      # closest available first
```

**Budget path (budget stated).** The over-budget *and* the not-available cases both
go to `optimize_to_budget`, whose `shift_dates` lever now spans **±10 days** and
whose candidates are **availability-filtered** (§9 algorithm) — so a budget option
is always both affordable *and* bookable. If nothing in the window is available (and
affordable, when a budget applies) -> escalate.

Both are deterministic (PMS + engine); the AI only phrases the offer. Availability
is real either way — no date is suggested that we can't actually hold.

---

## 10. Discounting mechanism

Two discounts, applied at two moments, both deterministic — and a human dials the
second before it is sent. The four rules:

1. **Table #1 is baked into the quote and shown to the client.** From rooms x
   nights we already apply a volume discount, and the proposal itemizes it (rack ->
   discount -> net) so the client sees exactly what they got.
2. **Table #2 kicks in only if they ask for more.** It is an extra % on the **total
   bill**, each row condition-gated — and a condition may be volume-based (e.g.
   `num_rooms >= Z and nights >= Y -> A%`), commitment-based, or loyalty-based.
3. **Every option we propose carries its own displacement revenue + %** (the base
   quote, each optimizer alternative, each discount level).
4. **The human decides how much of Table #2 to actually give** — a dial, default
   100% of the engine's suggestion — then approves the follow-up send.

```
RACK --modifiers(weekend/peak)--> LIST --volume_matrix[rooms x nights]--> Q  (Table #1, in the quote)
Q  --Table #2 extra % on total (only if asked, condition-gated)-->  suggested
   suggested  --human dial (0..100%, default 100%)-->  granted  -->  FINAL
   bounded by CEILING = min(Z% , margin Y% , cumulative)   ; every option shows its displacement
```

### 10.1 Table #1 — volume discount, shown in the bifurcation (rule 1)

The volume_matrix (§6, rooms x nights) is applied automatically at quote time and
itemized in the proposal:

```
Guest rooms  150 rooms x 3 nights
   Published (rack + weekend/peak)              Rp 56,88,000
   Volume discount [150+ rooms, 3+ nights = 22%]  - Rp 12,51,360
   Your room charge                             Rp 44,36,640
```

No hidden pricing — the client is told the discount already granted. This is the
`Q` the first proposal quotes.

### 10.2 Table #2 — extra discount on the total bill, only if they ask (rule 2)

When the client pushes for more, the grid supplies **extra % of the total (pre-tax)
bill**. Every row is condition-gated; conditions may combine rooms + nights, or test
commitment / loyalty:

```
discount_grid  (extra % of the TOTAL bill; condition-gated; additive up to the ceiling):
 id           | condition_expr                     | extra_pct | authorizer
 vol_large    | num_rooms >= 200 and nights >= 3   | 0.04      | agent
 vol_mid      | num_rooms >= 100 and nights >= 2   | 0.02      | agent
 early_commit | commit_within_days <= 7            | 0.03      | agent
 loyalty      | is_returning == true               | 0.05      | manager
```

`suggested_extra = min( sum(eligible rows.extra_pct), ceiling_pct ) x total`. If you
want to hold some back across rounds, the suggestion can escalate by round (opening
0 -> more on pushback -> up to the ceiling); each round's suggestion is what the
human then dials (10.5).

### 10.3 Displacement per option (rule 3)

`displacement.analyze` (§11) runs on **every** priced option shown to the human —
the base quote, each optimizer alternative, and each discount level. So every card
carries Revenue / Displaced / Net Contribution / % for *that* option, and the human
compares on profitability, not just price. When the dial (10.5) moves, displacement
re-computes live so the margin impact is visible before sending.

### 10.4 The ceiling — the safety bound on Table #2

The suggested extra can never exceed the binding minimum:

```python
def discount_ceiling(cfg, subtotal_pretax, economic_floor, given_so_far=0.0):
    cap_absolute   = policy.max_discount_pct * subtotal_pretax                 # Z
    cap_floor      = max(0, subtotal_pretax - economic_floor)  # stay HEALTHY (§11 uplift floor)
    cap_cumulative = policy.cumulative_cap * subtotal_pretax - given_so_far    # across rounds
    ceiling = max(0, min(cap_absolute, cap_floor, cap_cumulative))
    return ceiling, binding   # "absolute" | "economic_floor" | "cumulative" -> audit
```

```yaml
discount_policy: { max_discount_pct: 0.12,   # Z
                   cumulative_cap: 0.12,     # floor comes from displacement economic_floor
                   default_dial: 1.0 }       # human dial defaults to 100% of suggestion
```

---

## 11. Displacement & profitability analysis

### The question
Accepting a group fills rooms that could have been sold to **transient** guests
(individual / OTA / corporate-transient), often at a higher rate. A group deal is
only good if the **total group revenue exceeds the transient room revenue it
displaces**, by enough margin to be worth the operational load. This is
decision-support shown to the manager at the approval gate (see `reference.png`:
Revenue / Displaced / Net Contribution / RevPAR, "Healthy Deal / 61% displacement
ratio").

### Inputs from the external forecast API (Tier 3 adapter: `forecast_api`)
The hotel's revenue-management/forecast system supplies, per date, the demand
picture *absent this group*:

- **Occupancy rate** (forecast) = rooms sold / rooms available
- **ADR** (Average Daily Rate, forecast) = transient room revenue / transient rooms sold
- **RevPAR** = room revenue / available rooms = ADR x Occupancy
- capacity (available rooms) and forecast transient demand (rooms)

These are inputs, not our numbers. We stamp them with provenance ("forecast as of
`<ts>` from `<api>`, confidence `c`"); the math on top is deterministic.

**v1 — hardcoded until we have the API.** Until the RM/forecast integration
exists, `forecast_api` returns **hardcoded per-hotel values** from a config table
(`{date -> capacity, forecast_occupancy, transient_ADR}`). The adapter interface
is identical to the live one, so switching to the real API later is a one-file
change and nothing downstream (the analyzer, the negotiation floor, the verdict)
is affected. Provenance for hardcoded values is stamped `source: "hardcoded"` with
low confidence, so the autonomy gate leans to manager review by default.

### The math (hotel revenue on the stay dates, with vs without the group; 2026-10-02)

Rooms + F&B on both sides. Per night n: capacity `C_n`, forecast transient demand
`D_n = occupancy_n x C_n`, group block `G`, transient value per room
`V_n = ADR_n x (1 + transient_ancillary_pct)` (v1: 25% F&B/other spend).

```
sold_with_group_n  = min(D_n, C_n - G)
displaced_rooms_n  = D_n - sold_with_group_n
revenue_without    = sum D_n x V_n                         # expected, no group
revenue_with       = sum sold_with_group_n x V_n + group_revenue   # group pre-tax: rooms + hall + F&B + AV
displacement_revenue = revenue_with - revenue_without   # incremental revenue from accepting
                       (= group_revenue - transient revenue given up)
displaced_revenue  = sum displaced_rooms_n x V_n         # transient revenue given up
uplift_pct         = displacement_revenue / revenue_without   # the displacement %
economic_floor     = (1 + healthy_uplift) x revenue_without - sum sold_with_group_n x V_n
```

If there is slack (`D_n <= C_n - G`) the group displaces nothing; if the hotel would sell out
it displaces its full block; in between, partial. Net contribution (group − displaced),
displacement ratio and contribution margin are still reported for context.

Verdict from hotel-config thresholds (on `uplift_pct`):

```yaml
displacement_thresholds:
  healthy_uplift:  0.05     # >= +5% -> HEALTHY
  marginal_uplift: 0.0      # 0..5% -> MARGINAL (manager note); < 0 -> UNPROFITABLE
transient_ancillary_pct: 0.25
```

Dates outside the forecast table reuse that month's latest pattern and are flagged
`estimated` (manager note on the draft) — never silently defaulted.

### Worked examples (Wyndham Grand Chicago demo config, USD; golden tests in `backend/tests/test_displacement_wyndham.py`)

```
TechCorp, 150 rooms, Fri 12 - Sun 14 Mar 2027, group $71,466.40 pre-tax
  demand 432 / 408 / 360 rooms, all fit beside the block (600 - 150 = 450) -> displaced $0
  without = (432x161.50 + 408x156.40 + 360x153.00) x 1.25 = $235,824.00
  with    = 235,824.00 + 71,466.40 = $307,290.40  -> uplift +30.3%  HEALTHY, floor $11,791.20

Peak night, 150 rooms, Tue 12 Jan 2027, group $18,487.50 (rooms only)
  demand 522, room for 450 -> 72 displaced x (195 x 1.25 = 243.75) = $17,550.00
  without = 522 x 243.75 = $127,237.50 ; with = 450 x 243.75 + 18,487.50 = $128,175.00
  uplift +0.74% -> MARGINAL ; economic floor = 1.05 x 127,237.50 - 109,687.50 = $23,911.88
```

### Two architectural tie-ins

1. **Economic floor for negotiation** (section 10): the `economic_floor` becomes the
   `cap_margin` input to the discount ceiling (§10.4) — Table #2 can never pull
   contribution margin below `Y`, even at a 100% human dial. Displacement gives
   negotiation an *economic* floor, not just a rate-card one.
2. **Autonomy gate**: the verdict drives review routing (the reference's NEEDS
   REVIEW / Autopilot). HEALTHY -> eligible for auto-draft; MARGINAL / UNPROFITABLE
   -> force manager review or escalate.

### Peer flags / decisions

1. **"Displacement ratio" is ambiguous industry-wide** — displaced *rooms* / group
   rooms vs displaced *revenue* / group revenue. The reference (and this design)
   use the **revenue** basis, so it's the exact complement of contribution margin.
   Denominator is a config choice; label it clearly in the UI.
2. **Net contribution here is revenue-minus-displaced, not true profit** — ignores
   variable cost (housekeeping, F&B COGS, OTA commissions). `variable_cost_pct` is
   wired (default 0) so a truer contribution isn't a retrofit.
3. **Garbage forecast -> garbage verdict.** Carry forecast provenance + confidence;
   on stale/low-confidence forecast, route to manager review rather than trusting
   the verdict.
4. **Rooms-only displacement** (v1). Function space and F&B can also be displaced
   (the ballroom could host another paying event) — later refinement.
5. **Apples-to-oranges is intentional.** We compare *total* group revenue (incl.
   F&B/space) against *displaced room* revenue, because the group brings F&B/space
   money transient wouldn't. State this in the UI so it isn't misread.

---

## 12. The orchestrator loop

```python
def handle_inbound(email, thread_id):
    state = store.load(thread_id) or EnquiryState.new(thread_id, hotel_id=route(email))
    ruleset, tables = config.load(state.hotel_id)      # compiled ruleset + tables, versioned
    state.transcript.append(email)

    # 1  EXTRACT  (AI, bounded, structured output with provenance)
    for f in ai.extract_facts(email, schema=ruleset.fields):
        if f.confidence < THRESHOLD:  state.pending_confirms.append(f)   # -> confirm, not fact
        else:                         state.facts[f.field] = f            # {value, span, msg_id}

    # 2  EVALUATE  (deterministic)
    ev  = rule_engine.evaluate(state.facts, ruleset)
    esc = escalation_check(state, ruleset)
    if esc: return escalate(state, esc)

    out = EmailDraft(voice=ruleset.voice_fragment)

    # 3  BRANCH
    if ev.missing_required or state.pending_confirms:
        out += ai.phrase_questions(ev.missing_required + state.pending_confirms)   # no quote yet
    else:
        cfg = build_config(state.facts, apply=ev.defaults)
        state.assumptions = ev.defaults
        quote = pricing.quote(cfg, tables, ruleset)     # EVERY number from the engine

        if state.budget and quote.total > state.budget.amount:      # budget path
            r = optimize_to_budget(cfg, state.budget.amount, ruleset, tables)
            if   r is WAIT:     out += ai.ask_hard_vs_flexible(cfg.items); state.status=AWAITING_BUDGET_CONSTRAINTS
            elif r is ESCALATE: return escalate(state, "budget infeasible")
            else:               quote = r[0].quote; out += ai.present_options(r)
        if state.status != AWAITING_BUDGET_CONSTRAINTS:
            state.quote = quote
            forecast = forecast_api.get_forecast(state.hotel_id, cfg.dates)     # external RM forecast
            state.displacement = displacement_analyzer.analyze(               # DET profitability math
                quote, cfg.room_block, forecast, ruleset.displacement_thresholds)
            if state.displacement.verdict != HEALTHY: state.force_manager_review = True
            out += ai.render_quote(quote, state.assumptions)         # AI renders LOCKED numbers
            out += render_displacement(state.displacement)           # profitability insight for manager
            out += ai.phrase_questions(ev.next_questions)            # optional + cross-sell
            out += render_availability(pms.check_availability(cfg))  # read only; "subject to"
            state.status = QUOTED_ROUGH

    store.save(state)
    return draft_gate(out)   # human approves -> (final proposal) pms.place_hold -> email.send
```

The model is called only through the **language tools** (section 13.B) —
`extract_facts`, `classify_message`, `phrase_questions`, `render_quote`,
`render_displacement`, `present_budget_options`, `pick_negotiation_move`,
`summarize_for_escalation`. Every number and every branch condition comes from the
deterministic engines (`rule_engine`, `pricing`, `optimizer`, `displacement`,
`escalation`).

---

## 13. Orchestrator: skills, tools & subagents

### Design stance (read first)
The orchestrator is a **single** Claude Agent SDK agent, one resumable session per
thread. Its control flow is a **guided state machine**, not free-roaming autonomy:
a deterministic outer loop always runs `extract -> evaluate -> escalation_check`,
then the agent picks the response action from the rule engine's readiness flags and
the message intent. This is safe because of the envelope: **whatever the agent
decides, it structurally cannot (a) emit a number the pricing engine didn't
produce, (b) discount below a floor, or (c) send without human approval** — the
deterministic tools and the approval gate enforce that, not the agent's good
behavior. That envelope is exactly what lets us give the agent latitude in
sequencing and language.

Consequence: the design is deliberately **subagent-light**. Splitting intake /
quoting / negotiation into separate reasoning agents would fragment thread state
and add places for a number to leak, for no gain — each "phase" is a deterministic
pipeline, not an open-ended reasoning task. One orchestrator + bounded tools is
simpler and safer. (This reaffirms the earlier call against the CTO notes'
"remove-item subagent" and "negotiation agent" — both are tools.)

### Skills — the agent's SOPs (property-agnostic playbooks)
Distinct from the **hotel's** SOPs, which compile to the per-property deterministic
ruleset (section 8). These are the **agent's** operating playbooks: shared across
all hotels, they say how to behave and use the tools — never what the numbers are.
Authored as markdown, versioned in InsForge, loaded into the agent at session start.

- `orchestrator-sop` (top-level system prompt): the role, the loop, the boundary
  ("you never author numbers — the engines do"), the safety rules, how to route
  each inbound message.
- `intake-playbook`: extract facts; confirm low-confidence before trusting; never
  conflate guests and rooms; ask only *active* questions; fire the rough quote once
  required fields are satisfied; always surface applied defaults as assumptions.
- `quoting-playbook`: render the `Quote` verbatim; never state a number not in it;
  list every assumption; mark rough quotes "subject to availability."
- `cross-sell-playbook`: follow the config's cross-sell graph and nest
  (dinner -> drinks -> ...); never offer a package not in config.
- `budget-and-negotiation-playbook`: budget stated -> optimizer flow (ask
  hard/flexible, present closest options); price pushback -> negotiation flow (grid
  moves only, respect floors incl. the displacement economic floor); phrase
  conditional concessions conditionally.
- `escalation-playbook`: when `escalation_check` fires, or anything is off-config,
  out-of-policy, a complaint, a cancellation, or ambiguous beyond a simple confirm
  -> hand to a human with a context pack; never guess.
- `email-etiquette`: general correspondence discipline (acknowledge, be concise,
  one clear ask at a time). The *brand* voice is per-hotel config (`voice_fragment`),
  layered on top.

### Tools
Three kinds. The agent chooses which to call; the deterministic ones own every
number and policy.

**A. Language tools** — each a constrained LLM call with a fixed output schema
(context-isolated: only the structured result enters the orchestrator's context):

| tool | in -> out | note |
|---|---|---|
| `extract_facts` | email, field schema -> [Fact{field,value,span,msg_id,confidence}] | provenance + confidence |
| `classify_message` | email -> intent {new_info, price_objection, accept, decline, question, off_topic} | routes the turn |
| `phrase_questions` | question specs, voice -> text | required / optional / cross-sell / confirm |
| `render_quote` | Quote, assumptions, voice -> text | renders LOCKED numbers; may not alter |
| `compose_email` (Email agent, §13.5) | quote + questions + availability + voice -> email | front-desk writer; numbers verbatim from Quote |
| `build_proposal_pdf` (Proposal agent, §13.5) | final Quote + config -> PDF | template + cover narrative; sent only when `can_final_quote` |
| `render_displacement` | DisplacementResult, voice -> text | profitability insight for the manager |
| `present_budget_options` | [Candidate], voice -> text | closest + alternatives |
| `pick_negotiation_move` | eligible_moves, context -> move_id | choose from grid; computes nothing |
| `classify_feedback` | gate feedback -> WORDING / INPUT_CHANGE / MANUAL_VALUE / CONFIG_ASK | routes the revision (§13.4) |
| `redraft` | quote, displacement, note -> text | re-render prose around the same locked quote |
| `summarize_for_escalation` | state -> text | context pack for the human |

**B. Deterministic engine tools** — pure, no model:

| tool | purpose |
|---|---|
| `rule_engine.evaluate` | missing_required, defaults, next_questions, readiness (Intake, §4.1) |
| `suggest.room_mix` / `suggest.best_hall` | deterministic best-fit recommendations (Intake, §4.2) |
| `pricing.quote` | priced Quote with line items + provenance (Deployer, §4.3) |
| `pricing.apply_extra_discount` | apply the dialed Table #2 % on the total; assert ceiling (Z / margin Y / cumulative) |
| `optimizer.optimize_to_budget` | bounded search (levers incl. date ±10, availability-filtered) -> ranked candidates / WAIT / ESCALATE |
| `find_available_dates` | no-budget availability path: nearest ±N-day ranges that fit the block (§9.1) |
| `displacement.analyze` | net contribution, ratio, verdict, economic floor |
| `escalation.check` | off-rate / out-of-policy predicate |

**C. Adapter tools** — I/O against InsForge / v1 stand-ins:

| tool | backend |
|---|---|
| `config_store.load(hotel_id)` | InsForge (ruleset + tables, versioned) |
| `state_store.load / save(thread_id)` | InsForge (structured EnquiryState) |
| `chat_memory.recall / add(thread_id)` | mem0 (conversation + revision-chat memory) |
| `email.parse_inbound / queue_for_approval / send` | inbox integration; `send` is human-gated |
| `pms.check_availability / place_hold / release_hold / confirm_hold` | dummy PMS (`DUMMY_PMS.md`) |
| `forecast_api.get_forecast` | hardcoded config (v1) |
| `audit.log` | InsForge (append-only) |

**Runtime-invoked vs agent-invoked:** `state_store.load/save`, `config_store.load`,
and `audit.log` are called by the loop wrapper (not at the agent's discretion), so
state and audit can never be "forgotten." The agent invokes the rest.

### The one subagent worth having (optional, post-v1)
`client-enrichment` — given the enquirer's email/company, research whether they are
a returning/high-value client, company size, and credit/risk signals (via
web/LinkedIn/CRM tools). This is a genuine multi-step task with its own toolset and
benefits from context isolation, so a subagent fits. Strict rule: it writes **facts
with provenance** into state (e.g. `is_returning=true`, `company_size`) that the
deterministic layer may consume (e.g. loyalty-grid eligibility) — it **never** sets
a price or a discount. Out of v1; add it when lead qualification / loyalty matters.
This is the only place the earlier "subagent" instinct is justified.

### 13.4 Revision chat — feedback at the approval gate

At the approval gate the manager sees the drafted email + quote + displacement, and a
**"Talk to the Agent"** button opens a chat (the `reference.png` affordance).
Feedback revises **this enquiry only — never the hotel config.** The manager has
override authority over anything in this email (they approve the send); two rails keep
it safe and auditable.

Levels the chat handles:

| feedback | level | what happens |
|---|---|---|
| "warmer", "shorten", "mention parking" | wording | AI re-renders prose around the **same locked quote** |
| "drop the AV", "use Riverview Hall", "give 3%", "assume 2 nights" | this deal's inputs | mapped to a structured change (fact / suggester / lever / discount dial) -> **Deployer re-runs the engine** -> new quote -> re-render |
| "make the total $78,000", "waive this line" | manual value | applied as a **`MANUAL_OVERRIDE`** {who, when, from->to, note}, warned if it breaches Y-margin / a floor |
| "weekend surcharge should be 10%" | config-sounding | **flagged** "looks like a config issue"; applied as a one-off override to THIS quote only — the property ruleset is untouched (real fix = §8) |

Two rails:

1. **The model never invents a number.** A change is either engine-recomputed from a
   re-parameterized input, or an explicit manager value recorded as a `MANUAL_OVERRIDE`
   — labeled as manual in the audit trail, never passed off as an engine number.
   ("Supreme power" is the human's, not the model's.)
2. **Scope is the enquiry.** No chat feedback edits `config_store`; property rules
   change only through the compile -> validate -> version pipeline (§8).

```python
on_gate_feedback(text, state):
    kind = ai.classify_feedback(text)     # WORDING | INPUT_CHANGE | MANUAL_VALUE | CONFIG_ASK
    if   kind == WORDING:       draft = ai.redraft(state.quote, state.displacement, note=text)
    elif kind == INPUT_CHANGE:  apply_structured_change(state, text); Deployer.recompute(state)   # engine-derived
    elif kind == MANUAL_VALUE:  ov = manual_override(state, text)     # {who,when,from->to,note}
                                if breaches_margin_or_floor(ov): warn_with_impact(ov)   # allow, don't block
    elif kind == CONFIG_ASK:    flag_config_issue(text); apply_as_deal_override(state, text)  # this quote only
    state.revision_log.append({text, kind, diff})
    return regenerate_and_return_to_gate(state)     # loop until the manager approves -> send
```

Margin/floor breach on a manual override is **warn-and-allow** (manager authority +
they approve the send), logged prominently — flip to hard-block per hotel if wanted.
Every revision is logged (feedback -> change -> quote/email diff), so an overridden
number is always traceable to a person and a reason.

The revision-chat dialogue is held in **mem0** (`chat_memory`) so the chat stays
coherent across turns and sessions; the resulting *changes* (overrides, new quote,
diffs) are written to the structured state + `revision_log` in **InsForge** — chat
memory in mem0, the audit of what changed in InsForge.

### 13.5 Email agent & Proposal agent — the two output writers

Two specialized composer roles at the output edge. Both **render around the locked
quote and never touch a number** (invariant #1) — they own *language and layout*,
not pricing.

**Email agent — the front-desk writer.** Composes every outbound *email* (the
clarifiers, the Round-2 rough quote + open questions, negotiation follow-ups) in a
warm, professional front-desk voice (the `email-etiquette` skill + the hotel's
`voice_fragment`). Input: `{locked quote + bifurcation, assumptions, open questions,
availability note}` -> one on-brand email; the numbers block is rendered verbatim
from the Quote. **The Round-2 email = the rough price quote AND a follow-up asking
the open (optional / cross-sell) questions, in one message** — the Deployer's rough
quote and the Intake's open questions, composed together.

**Proposal agent — the PDF builder.** Builds the formal **proposal PDF** from the
locked Quote + config via a template (uses the `pdf` skill). It may build a
draft/preview from partial info at any stage, but the PDF is **sent only when
`can_final_quote` is true** (every pricing-affecting question answered, exact pricing
unlocked) **and availability is confirmed/held** — then, human-approved, it goes out
as the final proposal. Line items are templated from the Quote (exact,
provenance-carrying); the agent writes only the cover narrative.

Two artifacts, two moments:
```
Rounds 2..N  -> EMAIL agent: informal rough quote in the email body
                ("subject to availability") + open questions. Fast, iterative.
Final        -> PROPOSAL agent: formal PDF, exact pricing, sent once can_final_quote
                + availability held + human-approved. The deliverable.
```

Both are bounded composer roles (single-shot render), not looping reasoning agents —
consistent with the subagent-light stance (13 opening).

---

## 14. Worked example — the 400-person April enquiry

Config from sections 6-8. Assume April dates land on weekdays (skip the weekend
modifier for clarity).

**Round 1 — original email**
> "…rooms for 400 people for a 3-day stay, 14-16 April, and a meeting room for a
> conference on the 15th…"

```
EXTRACT
  "400 people"           -> num_rooms? guests?  conf=LOW  -> pending_confirm
  "3-day stay,14-16 Apr" -> nights=3 BUT 14-16 = 2 nights conf=LOW -> pending_confirm (conflict!)
  "conference on 15th"   -> needs_conference=true (overrides DEFAULT false)
EVALUATE
  needs_conference=true -> activates which_hall (MUST_ASK), projector (OPTIONAL)
  missing_required: num_rooms, occupancy, which_hall ; can_rough_quote: false
OUTBOUND (after approve): "Confirm 400 = guests or rooms? Single or double sharing?
  Is it 2 nights (14-16) or 3 nights? HALL_A (cap 500) for the conference — projector?"
```

**Round 2 — client replies**
> "400 guests, double sharing -> 200 rooms. 3 nights, 14-17 April. HALL_A +
> projector, yes. Include dinner on the 15th."

```
EXTRACT (high conf): num_rooms=200, occupancy=double, nights=3, dates=14-17 Apr,
                     which_hall=HALL_A, projector=true, conference_dinner=true
EVALUATE: required satisfied. conference_dinner=true -> cross_sell dinner_package
          -> (nested) drinks_package queued. can_rough_quote: true
PRICE (rough; dinner tier unknown -> DEFAULT DINNER_STD, flagged)
  rooms: 200 base x1.20 peak x0.80 volume[150+ rooms, 3+ nights = 20%] = 192.00/room-night
         x 200 rooms x 3 nights                                = $115,200
  HALL_A full day (15th)                                       =   $4,000
  projector 1 day                                              =     $300
  dinner STD $85 x 400 pax   [ASSUMPTION: std tier]            =  $34,000
  ROUGH TOTAL                                                  = $153,500
AVAILABILITY: PMS read -> available (no hold, rough)
OUTBOUND: itemized quote, "$153,500, subject to availability. Dinner estimated at
  Standard tier — which tier? Shall I add a drinks package?"
```

**Round 3 — budget added that doesn't fit**
> "Keep the Standard dinner. But our all-in budget is $140,000."

```
$140,000 < $153,500 -> optimize_to_budget -> ASK hard vs flexible
> "Rooms and dinner are firm. Dates can flex, and we could drop to 2 nights."
flexible={dates,nights}  levers={shift_dates +/-5, reduce_nights min 2}
SEARCH (each candidate priced by engine):
  Option A: 3 nights, shift -5d off-peak -> 200x0.80=160.00 x600 = $96,000
            + 4,000+300+34,000 = $134,300   deviation = w[dates]1 x (5/5)   = 1.00
  Option B: keep dates(peak), 2 nights -> volume cell drops to 16% -> 200x1.20x0.84=201.60 x400 = $80,640
            + 38,300 = $118,940            deviation = w[nights]4 x (1/3) = 1.33
RANK -> A (1.00) CLOSEST, then B
NOTE: dropping to 2 nights RAISES the per-night rate (volume cell 20% -> 16%) — the
      matrix rewards longer stays, so the optimizer sees the real trade-off.
OUTBOUND: "Option A (closest): same everything, dates 9-12 Apr -> $134,300.
  Option B: your dates, 2 nights -> $118,940."
```

**Round 4 — price nudge on the chosen option**
> "Option A is perfect. Can you sharpen the price a bit?"

```
classify -> PRICE_OBJECTION -> Table #2 (extra % on the TOTAL bill; volume already priced in Q)
eligible: vol_large (num_rooms 200>=200 AND nights 3>=3) = 4%      (a volume-conditioned row)
Option A total (pre-tax) = 96,000 + 4,000 + 300 + 34,000 = 134,300
suggested_extra = min(4% , ceiling Z=12%) x 134,300 = $5,372
human dial (rule 4, default 100%) -> granted $5,372 -> NEW TOTAL $128,928
  [displacement re-runs for this option; stays >= Y margin]
  agent also dangles early_commit: "confirm this week -> +3% more"
OUTBOUND (approve -> place_hold -> send): "-$5,372 (4% volume) -> $128,928."
```

Note Round 4: the extra discount is on the **total bill** and only because the deal
clears a Table #2 condition (200 rooms x 3 nights -> `vol_large` 4%). The engine
**suggests** $5,372; the human **dials** how much of it to give (default 100%); the
number is the engine's, the give-level the human's.

### The audit artifact (invariant #3, by construction)

```json
{ "line": "Guest rooms", "amount": 96000, "qty": 200, "nights": 3,
  "unit_price": 160.00,
  "derived_from": [
     {"field":"num_rooms","value":200,"span":"200 rooms","msg_id":"m2"},
     {"field":"dates","value":"9-12 Apr","span":"dates can flex","msg_id":"m3"},
     {"field":"occupancy","value":"double","span":"double sharing","msg_id":"m2"} ],
  "rule_trace": ["rate_card:DBL/double=200", "volume_matrix[150+][3+]=-20%",
                 "optimizer:shift_dates(-5) dropped mod:peak_+20%"],
  "ruleset_version": "2026-09-01T10:00Z#7" }
```

---

## 15. Scaling & the product approach (many rules, cases, hotels)

Nothing in the codebase knows about any specific hotel. Scale comes from three
separations, each already in the design:

**1. Rules are data, not code.** Pricing = base + modifier rows; intake = field
rows; cross-sell = graph edges; escalation / negotiation = predicate rows. Adding
the 500th rule is a config row (or an SOP line -> recompile), never a deploy. The
restricted expression evaluator (section 6) executes arbitrary conditions, so new
pricing conditions need no new code.

**2. Cases (event types) are config, not branches.** Rooms, conference, F&B,
weddings, exhibitions, spa retreats are all just event types with their own fields
+ rate tables + cross-sell edges. The engines are generic over event type; a new
case is new rows, not a new code path. (A `wedding` type with mandap / decor /
catering fields ships without touching an engine.)

**3. Hotels are tenants, not forks.** Everything is scoped by `hotel_id`: one
codebase, N tenants, per-tenant tables + a per-tenant **compiled ruleset version**.
Onboarding hotel #40 = fill tables + write SOP + compile + human-approve
(section 8) -> live. Zero code.

What keeps this safe at scale (the product guardrails):

- **Validation before publish** (schema / reference / conflict / coverage checks)
  stops one tenant's bad config from shipping.
- **Versioned rulesets** -> safe per-tenant rollout and instant rollback; every
  quote records its ruleset version.
- **Property-based tests** on the engine cover infinite rule combinations once;
  per-tenant golden enquiries guard against regressions.
- **The deterministic envelope** (section 13) means adding rules / cases / hotels
  can never produce a bad number or an unapproved send — the invariants hold
  regardless of config volume.

The surfaces a hotel actually touches: the **config UI** (editable tables + NL
SOP), the **approval queue** (the `reference.png` view), and the **audit log**.
Engineering ships engines and tools; hotels ship rules. That division *is* the
scaling story. A concrete instantiation is in `WYNDHAM_GRAND_DEMO.md`.

---

## 16. Technology

**Python everywhere**, `uv`-managed. Claude Agent SDK for the orchestrator.
InsForge (Postgres) for config, structured state, holds, and audit; **mem0** for the
conversation/chat memory. **All API keys (InsForge, mem0, model) live in env**, read
by the adapters — never hardcoded. The deterministic engines are **pure functions**
(config in -> quote out; no hidden state, no LLM calls, no randomness), covered by
**property-based tests** (Hypothesis): quote is deterministic; floors never
breach; a priced field always has a rate source.

**Not Lean.** A theorem prover's only edge here (proving rules conflict-free /
complete) is already covered by the compile-time `conflict_check` /
`coverage_check` plus Hypothesis invariants — 95% of the guarantee at 5% of the
cost, without an unfamiliar language and a non-existent DB/HTTP/email ecosystem.

### Backend & database — InsForge

Backend is **InsForge** (Postgres-based BaaS: database, auth, storage, edge
functions, realtime). Project `group-sales-agent`, API base
`https://jeab6dyv.ap-southeast.insforge.app`. Setup notes in `AGENTS.md`; use the
`insforge-cli` skill for infra (tables, migrations, RLS, functions) and the
`insforge` skill for app code (`@insforge/sdk`). Credentials in `.env.local`
(client) / `.insforge/project.json` (CLI) — never hardcoded or committed.

Division of labor:

- **InsForge (Tier 3 persistence + platform):** config tables (rooms, rate cards,
  modifiers, packages, drinks, discount grid), the compiled ruleset (versioned),
  `EnquiryState`, audit log, the **dummy PMS** inventory/holds tables, and the
  hardcoded forecast table. Auth for the config/approval UI; realtime to push
  proposal updates to the dashboard (the `reference.png` view); storage for
  proposal PDFs later.
- **mem0 (chat memory):** the email-thread conversation and the revision-chat
  dialogue, giving the agent continuity across turns/sessions. mem0 holds *chat
  memory only* — never the structured facts, quote, holds, or audit (those are
  InsForge, which is exact/transactional/immutable; mem0 consolidates memories and
  is not).
- **Python (Tier 1 + Tier 2 compute):** the Claude Agent SDK orchestrator and the
  pure deterministic engines. Python talks to InsForge and mem0 via their SDKs
  (keys from env). Deterministic engines stay pure — they receive config/data
  as arguments; only the adapters do I/O.

### v1 stand-ins (swap-in later, same interface)

- **Dummy PMS** (see `DUMMY_PMS.md`): inventory + holds live in InsForge tables
  behind the `PMSAdapter` interface. Availability is "real" against the dummy;
  swapping to a vendor PMS is a new adapter implementation, nothing else changes.
- **Hardcoded forecast:** `forecast_api` returns per-hotel config values (section
  11) until the RM API exists.

---

## 17. Phasing

Two things run through **every** phase (invariants, not features; impossible to
retrofit): **provenance in the types**, and **adapter seams** for PMS/email/config.

**Phase 0 — Backend provisioning (done).**
InsForge project `group-sales-agent` created and linked; skills + `AGENTS.md`
installed; `.env.local` credentials written.

**Phase 1 — Deterministic core (no AI, no email; pure functions).**
Config schema in InsForge (tables + ruleset DSL, hand-authored for one hotel);
restricted expression evaluator; `pricing_engine`, `rule_engine`,
`escalation_check` (pure — config passed as args); Hypothesis property tests.
*Done:* feed a `facts` dict -> correct fully-traced quote + correct question set.

**Phase 2 — The agent loop, human-approved, on real email.**
Claude Agent SDK orchestrator + durable resumable `EnquiryState` (InsForge) +
`chat_memory` (mem0); AI tools (`extract_facts` with confidence->confirm,
`phrase_questions`, `render_quote`); the **Email agent** (front-desk composer,
§13.5) writing the Round-2 rough-quote-plus-open-questions email; cross-sell
nesting; escalation wired in; email adapter + thinnest approval UI (queue +
approve/edit/send) with the **revision chat** (§13.4); **Proposal agent** PDF
(§13.5), sent only when `can_final_quote`; **dummy PMS on InsForge** behind the
`PMSAdapter` interface (`DUMMY_PMS.md`).
*Done:* the 400-person email -> collect -> confirm -> Email agent sends an
engine-priced rough quote + open questions -> answers refine it -> when complete,
Proposal agent PDF -> manager approves -> sent; state survives restart.

**Phase 3 — Economics: budget optimizer + negotiation + displacement.**
Pure, depends only on Phase 1 engines. Both date-search paths (§9.1):
`find_available_dates` (no-budget availability path, PMS-driven) and the
`optimize_to_budget` ±10-day, availability-filtered search. `displacement_analyzer`
runs on the **hardcoded** forecast; the economic floor feeds negotiation.
*Done:* Round 3 (optimize) and Round 4 (negotiate, floor binds) run end to end;
a sold-out date triggers a nearest-available-dates suggestion; the Meridian
displacement card is computed and shown at the approval gate.

**Phase 4 — Real external integrations: availability + holds + forecast.**
Replace the dummy PMS with a vendor PMS adapter (inventory + holds at approval;
release on decline/expiry) and the hardcoded forecast with the real RM/forecast
API — both behind unchanged interfaces.
*Done:* a sent proposal carries a real hold; displacement uses live forecast data.

If the profitability headline is a launch requirement, `displacement_analyzer` can
be pulled forward into Phase 2 on mock forecast — it's a pure add-on to the loop.

**Phase 5 — The SOP->rules compiler (scale to hotel #40 without a code change).**
Editable-table UI + NL SOP authoring; the compile pipeline (section 8);
re-validate live ruleset on table change.
*Done:* a new hotel goes live from tables + prose, no code change, human-approved
compiled diff.

### Dependency shape

```
P1 core --+-- P2 agent loop (dummy PMS) -+-- P4 real PMS
          |                              |
          +-- P3 optimizer + negotiation +   (P3 & P4 parallelizable after P2)

P5 compiler depends only on a stable P1 DSL — build last or in parallel once the DSL settles.
```

### Recommended "first ship" line

- **v1 = Phases 1-2** (mock availability, "subject to confirmation") — already
  collapses the 1-3 day response to minutes on most enquiries; ship and learn.
- **v1.1 = Phases 3 + 4** (budget/negotiation + real holds).
- **v1.5 = Phase 5** (self-serve onboarding, when there are >2 hotels).

Trade-off if keeping everything in one v1: weeks of pre-launch build for a later
first signal, and the optimizer/PMS are where the long-tail bugs live.

---

## 18. Open decisions

**Decided:** backend + database = InsForge (project `group-sales-agent`); chat memory
= mem0; all API keys in env; PMS = dummy on InsForge until a vendor API
(`DUMMY_PMS.md`); forecast = hardcoded until an RM API; language = Python; autonomy =
human-approves-every-send; revision-chat manual override = warn-and-allow; `best_hall`
= smallest-sufficient + mention the upgrade.

**Still open:**
- Accept phasing and the "first ship" line (Phase 2, or all-in-one v1)?
- Inbox integration (Gmail API vs shared IMAP) — needed at Phase 2.
- Which vendor PMS and which RM/forecast API (Phase 4 swap-ins; not blocking).
- Displacement ratio denominator: revenue basis (default, matches reference) or rooms basis?
- Displacement on revenue basis (v1) or true contribution (needs variable-cost data)?
- Displacement margin thresholds (healthy / marginal) per hotel.
- Table #2 rows + thresholds per hotel (which volume/commitment/loyalty conditions, what extra %).
- Default human dial (100% of suggestion) — keep, or a more conservative default per hotel.
- Approval UI surface (email client plugin, web queue, Slack).
- Expected v1 scale (hotels, concurrent enquiries) — infra sizing only.
