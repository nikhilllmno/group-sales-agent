# DISCOUNTING_ENGINE — design spec

The single, deterministic, auditable engine for all group-sales discounting. Every number
comes from here (never the model); every offer is logged; the manager approves every concession.
Refines the existing `engine/discount.py` + demo-tenant `DISCOUNT_GRID`/`DISCOUNT_POLICY` to the v2
decisions (see DESIGN_DOC §M). Grounded in the demo tenant config (now Wyndham Grand Chicago, `config/wyndham.py`); all values are per-hotel config.

> **Note (2026-10-02):** the worked numbers in §4 and §9 predate the move to USD and the Chicago tax
> split; they are from the original INR demo and are illustrative only. The v2 stacking described here
> is not implemented yet; recompute §9 from the engine when it is. Today's implemented ceiling is in
> ARCHITECTURE §10.4 (economic-floor based).

## 1. Principles
- **Deterministic & config-driven.** The AI only (a) classifies that the client is negotiating
  and (b) phrases the reply. Which rows are eligible, the math, and the bounds are pure code.
- **Two tables, two moments.** Table #1 (volume) is automatic and in the first quote. Table #2
  (conditions) is offered only when the client negotiates.
- **Bounded.** A deal can never be quoted below its displacement/margin floor, never exceed the
  absolute cap, never exceed the cumulative cap across rounds, and no line below its `line_floor`.
- **Human-approved every round.** The engine *recommends*; the manager approves or edits in one
  click. No auto-apply, no separate GM tier in v2.
- **Fully auditable.** Every offer (eligible rows, ceiling, recommended, granted, resulting
  margin) is appended to `gs_offers` so the agent never re-concedes or contradicts itself.
- **Both discounts shown.** Table #1 as a line in the bifurcation; Table #2 as a "Negotiated
  discount" line.

## 2. Table #1 — volume (automatic, in the quote)
`rooms × nights` → one matrix cell → % off the room rate, baked into pricing and itemised:
```
              1 night  2 nights  3+ nights
 1-49 rooms     0%       3%         5%
 50-149 rooms   8%      11%        14%
 150+ rooms    15%      19%        22%
```
Volume lives ONLY here — there is no volume row in Table #2.

## 3. Table #2 — condition grid (negotiation, on request)
Extra discount, applied to the pre-tax subtotal, **only when the client negotiates** and a
condition holds. Four conditions (per-hotel config; illustrative values):

| id               | condition (gate)                                             | extra_pct |
|------------------|--------------------------------------------------------------|-----------|
| `early_commit`   | `commit_within_days ≤ 7`                                     | 3%        |
| `low_displacement`| `displacement_ratio (displaced ÷ group) < 0.35`            | 4%        |
| `loyalty`        | `is_returning == true`                                       | 5%        |
| `fnb_attach`     | F&B (dinner+bar) pre-tax ≥ `fnb_attach_min` (e.g. ₹5,00,000) | 3%        |

Notes: `commit_within_days`, `is_returning` come from facts/CRM; `displacement_ratio` from the
displacement engine; `fnb_attach` from the quote itself. All four now route to **manager
approval** (the old `auth: agent/manager` field becomes advisory only).

## 4. Stacking — sequential (multiplicative)
Eligible rows apply **one after another on the running total**, in the grid's declared order
(fixed & config-ordered for determinism):
```
factor         = Π over eligible rows (1 − extra_pct)          # e.g. (1−.03)(1−.05)=0.9215
stacked_concession = subtotal_pretax × (1 − factor)
```
This is strictly ≤ additive, so it's conservative and predictable.

## 5. Ceiling & floor (the guardrails)
```
discount_policy:  max_discount_pct Z = 12% | cumulative_cap = 12%   (floor = displacement economic_floor)
line_floors:      rooms rack×0.78 | banquet rack×0.85 | fnb cost

cap_absolute   = Z × subtotal_pretax
cap_floor      = subtotal_pretax − economic_floor                  # stay HEALTHY (≥ +5% uplift)
cap_cumulative = cumulative_cap × subtotal_pretax − given_so_far   # across all rounds
CEILING        = max(0, min(cap_absolute, cap_floor, cap_cumulative))
binding        = whichever cap is smallest (shown to the manager)
```
`cap_floor` couples discounting to displacement: the discounted group revenue can never fall
below the economic floor, i.e. the deal stays at ≥ +5% hotel revenue uplift on those dates
(ARCHITECTURE §11). `line_floors` guard Table #1 authoring and any per-line allocation.

## 6. The algorithm (per negotiation round)
1. Reply Classifier flags `negotiate` (or the client states a target).
2. `eligible = [row for row in grid if row.gate(facts, quote, displacement)]`.
3. `stacked_concession` via sequential-multiplicative (§4).
4. `CEILING, binding` via §5 (using `given_so_far` from `gs_offers`).
5. **Opening recommendation** = `min(stacked_concession, CEILING)` (full eligible stack, capped).
6. Engine returns `{eligible, ceiling, binding, recommended, remaining_room, resulting_margin}`.
7. Manager **one-click approves or edits** (may dial down, or up to CEILING; never past it).
8. `apply`: add a "Negotiated discount" line = −granted; **allocate pro-rata across taxable
   lines** so per-category taxes (rooms vs other) apply to discounted amounts; recompute totals.
9. Append the offer to `gs_offers`; `given_so_far += granted`.
10. If the client's ask **exceeds CEILING**, or needs a condition not met (e.g. loyalty without
    `is_returning`) → **escalate** (block auto-drafting, flag the manager) per DESIGN_DOC §H.

## 7. Multi-round behaviour
Each round recomputes with the updated `given_so_far`, so `cap_cumulative` shrinks and the
engine ratchets toward the floor — never past it. The manager decides how far to move each
round; the offer ledger prevents re-conceding or contradicting a prior offer.

## 8. Data model — `gs_offers` (append-only, in the audit)
```
gs_offers(id, thread_id, round, eligible[], stacked_pct, ceiling, binding,
          recommended, granted, given_so_far_after, margin_after, verdict, created_at)
```

## 9. Worked example (original INR demo, illustrative; see note at top)
Deal: 150 DLX twin × 3 nights + Grand Ballroom plenary + Gold gala.
`subtotal_pretax Q = ₹59,09,640`, `displaced = ₹29,82,000`, `displacement_ratio = 50.5%`.

**Round 1** — client asks for a discount, commits within 7 days, is a returning account.
```
eligible: early_commit (3%), loyalty (5%)      # low_displacement NO (ratio 50.5% ≥ 35%); fnb_attach NO
factor = 0.97 × 0.95 = 0.9215
stacked_concession = 59,09,640 × (1 − 0.9215) = ₹4,63,907

cap_absolute   = 12% × 59,09,640          = ₹7,09,157
cap_margin     = 59,09,640 − 29,82,000/0.75 = ₹19,33,640
cap_cumulative = 12% × 59,09,640 − 0       = ₹7,09,157
CEILING = min(...) = ₹7,09,157   (binding: absolute / cumulative)

recommended = min(4,63,907 , 7,09,157) = ₹4,63,907          # under ceiling
manager approves in full → subtotal 54,45,733
margin = (54,45,733 − 29,82,000)/54,45,733 = 45.2% ≥ 25%  → HEALTHY
given_so_far = 4,63,907
```
**Round 2** — client pushes for more and adds a Premium bar (F&B now ≥ min → `fnb_attach`).
```
remaining ceiling = cap_cumulative = 7,09,157 − 4,63,907 = ₹2,45,250
fnb_attach (3%) on running subtotal 54,45,733 = ₹1,63,372  (< 2,45,250 → OK)
recommended = ₹1,63,372 → subtotal 52,82,361 ; margin 43.5% → still HEALTHY
given_so_far = 6,27,279  (of the 7,09,157 cap — ~0.82 lakh of room left)
```
**Round 3** — client wants 15% total. 15% × Q = ₹8,86,446 > CEILING ₹7,09,157 → **escalate**
(over the ceiling); the agent holds firm / offers the conditional dangle, manager decides.

## 10. Deltas vs the current `engine/discount.py`
- Stacking additive → **sequential-multiplicative** (§4).
- Grid rows: drop `vol_large`/`vol_mid`; add `low_displacement`, `fnb_attach` (§3).
- `auth` tiers → **advisory only** (manager approves all).
- `apply_extra` single visible line → keep the line **and pro-rata allocate across tax categories** (§6.8).
- Add the **`gs_offers` ledger** + `given_so_far` sourced from it (§7,8).
- Recommendation = **full eligible stack capped** (already close; make explicit).

## 11. Resolved defaults (per-hotel config, tunable)
- `fnb_attach_min = ₹5,00,000`; `low_displacement` qualifies at `displacement_ratio < 0.35`.
- Over-ceiling asks → **escalate WITH a conditional dangle** (offer the extra % *if* they commit
  early / attach F&B), not a pure block; the manager decides.
