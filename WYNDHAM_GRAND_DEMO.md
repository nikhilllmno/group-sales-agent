# Wyndham Grand Chicago — demo tenant (buildable example)

A single, concrete instantiation of the group-sales agent for one property (a
downtown Chicago hotel, US), so we
can seed it, run it, and watch the whole pipeline work. Read `ARCHITECTURE.md`
first — this doc only fills in one tenant's data + a worked walkthrough.

> **Disclaimer.** All rates, inventory, and forecasts below are **illustrative
> demo values**, not Wyndham's actual pricing. Property/hall/restaurant names are used
> for flavour; treat every number as fictional test data.

`hotel_id = wyndham_grand_chicago` · `currency = USD`. (Historically, the demo values
were converted from an original INR set at 83 INR = 1 USD and rounded.)

Everything in sections 1–4 is **just config rows** (InsForge tables + one compiled
ruleset). Nothing here is code. That is the point: this is what onboarding a hotel
produces.

---

## 1. Property snapshot (demo)

- ~600 guest rooms across three categories.
- Convention space: one grand ballroom, one mid banquet hall, one boardroom.
- A downtown Chicago convention hotel: banquets and catering drive F&B, so
  F&B/cross-sell is where margin sits.

---

## 2. Config tables (structured — editable tables)

### room_types
| id | name | max_occupancy | modes |
|---|---|---|---|
| DLX | Deluxe Room | 2 | single, double |
| CLUB | Executive Club | 2 | single, double |
| STE | Suite | 3 | double |

### rate_cards (base per room-night, USD)
| room_type | occupancy | base_rate |
|---|---|---|
| DLX | double | 145 |
| DLX | single | 127 |
| CLUB | double | 217 |
| STE | double | 386 |

### rate_modifiers (per-night surcharges; condition -> adjustment)
| order | condition_expr | type | value |
|---|---|---|---|
| 1 | `dow in [FRI,SAT]` | percent | +0.08 |
| 2 | `date in PEAK` (Dec 20–Jan 5) | percent | +0.25 |

### volume_matrix (Table #1 discount)
The rooms x nights volume discount is discount **Table #1** — see the dedicated
**Discounting** section (§5). It is applied in pricing here.

### conference_rooms (full venue catalog — capacity by layout + features, for `best_hall`)
Capacities = max persons per layout. Illustrative demo values, USD.

| id | name | kind | theatre | banquet | classroom | ushape | reception | features | full_day | half_day |
|---|---|---|---:|---:|---:|---:|---:|---|---:|---:|
| GRAND_BALLROOM | Grand Ballroom Grand Ballroom | ballroom | 1,500 | 600 | 800 | — | 2,000 | pillarless, stage, dance_floor, projector, led_wall, divisible:3, foyer | 7,830 | 4,820 |
| SALON_1/2/3 | Grand Ballroom section (×3) | ballroom_section | 480 | 200 | 260 | 120 | 650 | projector, dance_floor | 2,890 | 1,810 |
| RIVERVIEW_HALL | Riverview Banquet Hall | hall | 400 | 250 | 250 | 120 | 500 | dance_floor, projector, divisible:2 | 2,710 | 1,690 |
| LAKESHORE_ROOM | Lakeshore Room | hall | 250 | 150 | 150 | 80 | 300 | projector | 1,690 | 1,080 |
| BOARD_1 | Boardroom I | boardroom | 40 | — | 30 | 30 | — | projector, video_conf | 720 | 480 |
| BOARD_2 | Boardroom II | boardroom | 20 | — | 18 | 18 | — | projector, video_conf | 480 | 300 |
| SYNDICATE_A/B/C | Syndicate rooms (×3) | breakout | 30 | — | 24 | 20 | — | projector | 300 | 180 |
| RIVERFRONT_TERRACE | Riverfront Terrace | outdoor | 1,000 | 800 | — | — | 1,500 | outdoor, natural_light, stage_riggable, weather_dependent | 4,220 | 2,410 |
| GRAND_FOYER | Grand Foyer | prefunction | — | — | — | — | 300 | registration, catering_ready | not in config | — |

### event_type -> layout map (config — how extracted facts pick the layout)
| event_type | layout |
|---|---|
| conference / plenary / seminar / AGM | theatre |
| training / workshop | classroom |
| board / exec meeting | boardroom (ushape) |
| gala / awards / wedding | banquet (+ dance_floor) |
| cocktail / networking / launch | reception |
| breakouts (N small groups) | classroom / ushape |

`best_hall(pax, layout, needs, date)` filters (capacity[layout] ≥ pax AND available
AND features ⊇ needs), ranks smallest-sufficient, recommends + mentions the upgrade;
**divisible sections are first-class candidates** (a 200-pax event lands in a
Grand Ballroom section, not the whole ballroom); **outdoor is offered only with a
weather-backup caveat**. Multi-session events (plenary + breakouts + gala) run
`best_hall` per session into a space plan with a no-double-booking check.

Example (the walkthrough): 300-pax plenary (theatre) -> Riverview (400) and Grand Ballroom both
fit -> recommend **Riverview** + mention Grand Ballroom; the client upgraded to Grand Ballroom. A
250-pax gala needs *banquet + dance_floor* -> Riverview (banquet 250, has dance_floor)
fits exactly; Lakeshore is filtered out (no dance_floor).

### equipment
| id | name | unit_price | unit |
|---|---|---|---|
| projector | Projector + screen | 181 | per_day |
| pa | PA / mic set | 96 | per_day |
| led_wall | LED wall | 1,446 | per_day |

### fnb_packages (per person, min 50 pax)
| id | name | meal | per_person |
|---|---|---|---|
| DINNER_SILVER | Silver menu | dinner | 27 |
| DINNER_GOLD | Gold menu | dinner | 39 |
| DINNER_PLATINUM | Platinum menu | dinner | 54 |
| LUNCH_STD | Working lunch | lunch | 22 |
| HI_TEA | Hi-tea | snack | 11 |

### drinks
| id | name | unit | price |
|---|---|---|---|
| SOFT_BEV | Soft beverage package | per_person | 7 |
| IMFL_BAR | Standard Bar | per_person | 30 |
| PREMIUM_BAR | Premium bar package | per_person | 48 |

### discounting config (Table #2, line_floors, discount_policy)
All negotiation discount config — `discount_grid` (Table #2), `line_floors`, and
`discount_policy` — lives in the dedicated **Discounting** section (§5).

### taxes (deterministic, config-driven — Chicago hotel + sales tax)
| applies_to | tax | rate |
|---|---|---|
| rooms | hotel accommodation tax | 0.174 |
| venue, AV, banquet F&B, drinks | sales / F&B tax | 0.1175 |
| negotiated discount line (Table #2) | at the quote's blended rate | — |
| standalone restaurant F&B | not modelled in v1 | — |

The v1 engine taxes each line at its category rate (`TAX_RATES = {"rooms": 0.174,
"other": 0.1175}`), taxes a negotiated discount line at the quote's blended rate
(`compute_tax` in `engine/pricing.py`), and rounds total tax to the cent.

### displacement_thresholds
`healthy_uplift: 0.05` · `marginal_uplift: 0.0` · `transient_ancillary_pct: 0.25`

Verdict is on the hotel-level **uplift** on the stay dates: HEALTHY if uplift ≥ 5%,
MARGINAL if 0–5%, else UNPROFITABLE. Each transient room is valued at
**ADR × 1.25** (the 25% covers transient F&B / other spend per occupied room).

### forecast (HARDCODED v1 — generated from config, not an API)
18 months, Oct 2026 – Mar 2028, capacity **600** every night. Business-hotel
pattern: the monthly row is the **Mon–Thu** baseline; other days adjust from it.

| month | Mon–Thu occupancy | Mon–Thu transient ADR (USD) |
|---|---:|---:|
| 2026-10 | 0.78 | 165 |
| 2026-11 | 0.84 | 180 |
| 2026-12 | 0.86 | 190 |
| 2027-01 | 0.87 | 195 |
| 2027-02 | 0.85 | 185 |
| 2027-03 | 0.80 | 170 |
| 2027-04 | 0.70 | 150 |
| 2027-05 | 0.62 | 140 |
| 2027-06 | 0.66 | 145 |
| 2027-07 | 0.72 | 155 |
| 2027-08 | 0.75 | 160 |
| 2027-09 | 0.77 | 165 |
| 2027-10 | 0.79 | 168 |
| 2027-11 | 0.85 | 185 |
| 2027-12 | 0.87 | 195 |
| 2028-01 | 0.88 | 200 |
| 2028-02 | 0.86 | 190 |
| 2028-03 | 0.81 | 175 |

Weekday adjustments (occupancy points, ADR multiplier):

| day | occupancy | ADR |
|---|---:|---:|
| Mon–Thu | +0.00 | ×1.00 |
| Fri | −0.08 | ×0.95 |
| Sat | −0.12 | ×0.92 |
| Sat in wedding season (Nov–Feb) | +0.05 | ×1.05 |
| Sun | −0.20 | ×0.90 |

Occupancy is capped at 1.0. Dates outside the table reuse the latest year's row for
that month and are flagged as estimates. Example nights: Fri 12 Mar 2027 → 0.72 /
$161.50; Sat 13 Mar → 0.68 / $156.40; Sun 14 Mar → 0.60 / $153.00; Tue 12 Jan 2027
→ 0.87 / $195.00; wedding Sat 16 Jan 2027 → 0.92 / $204.75.

### dummy PMS seed (`pms_inventory`, illustrative)
All three room categories (totals 380 + 180 + 40 = **600**, matching forecast
capacity) plus the bookable function spaces, seeded across the requested nights.

| resource | kind | date | total | sold | (available) |
|---|---|---|---|---|---|
| DLX | room | 2027-03-12 | 380 | 300 | 80 |
| DLX | room | 2027-03-13 | 380 | 330 | 50 |
| DLX | room | 2027-03-14 | 380 | 210 | 170 |
| CLUB | room | 2027-03-12 | 180 | 120 | 60 |
| CLUB | room | 2027-03-13 | 180 | 140 | 40 |
| CLUB | room | 2027-03-14 | 180 | 90 | 90 |
| STE | room | 2027-03-12 | 40 | 28 | 12 |
| STE | room | 2027-03-13 | 40 | 32 | 8 |
| STE | room | 2027-03-14 | 40 | 20 | 20 |
| GB1 · GB2 · GB3 | space-unit | 2027-03-13 | 1 each | 0 | 1 |
| RV1 · RV2 | space-unit | 2027-03-13 | 1 each | 0 | 1 |
| LKS · BR1 · BR2 · SYA/B/C · TER | space-unit | 2027-03-13 | 1 each | 0 | 1 |

Spaces are seeded **per unit** (`DUMMY_PMS.md` §4.1): `GRAND_BALLROOM={GB1,GB2,GB3}`,
so holding the whole ballroom blocks all three sections and vice-versa. Space holds
carry a **time window**, so Riverview can host a theatre plenary by day and a banquet gala
by night. (Seed the mid-week window 2027-03-10..12 similarly for Variant B.)

> `sold` here is **on-the-books** inventory (for the real availability check); the
> `forecast` table above is **projected final occupancy** for those dates (for
> displacement). They legitimately differ. Note: with the generated forecast the
> 13th shows 502/600 on-books (~84%) against a 68% (408-room) transient demand
> forecast, so this seed is not yet consistent with the forecast (see §6).

---

## 3. Intake field schema (config — the DB-driven form, ARCHITECTURE §4.1)

The Intake agent loads this form from the DB per turn and tracks given / left /
assumed. `datatype` and `suggest` (deterministic best-fit) are per field.

| field | datatype | policy | depends_on | affects_pricing | suggest | cross_sell |
|---|---|---|---|---|---|---|
| num_rooms | int | MUST_ASK | — | yes | `room_mix` | — |
| dates | daterange | MUST_ASK | — | yes | — | — |
| occupancy | enum(single,double) | MUST_ASK | — | yes | — | — |
| room_type | enum(DLX,CLUB,STE) | MUST_ASK | — | yes | `room_mix` | — |
| needs_conference | bool | DEFAULT false | — | yes | — | — |
| which_hall | enum(halls) | MUST_ASK | needs_conference=true | yes | `best_hall` | — |
| needs_av | bool | DEFAULT false | needs_conference=true | yes | — | — |
| conference_dinner | bool | OPTIONAL | needs_conference=true | yes | — | dinner_package |
| dinner_package | enum(SILVER,GOLD,PLATINUM) | OPTIONAL | conference_dinner=true | yes | — | drinks_package |
| drinks_package | enum(SOFT,IMFL,PREMIUM) | OPTIONAL | dinner_package=SET | yes | — | — |
| meal_plan | enum(CP,MAP,AP) | DEFAULT CP | — | yes | — | — |

`CP` = breakfast included (no extra line).

**Suggesters (deterministic, §4.2) for this property:**
- `room_mix(guests, occupancy)` — smallest combination that houses the guests, e.g.
  250 guests double -> **125 DLX twin-share** (client may override).
- `best_hall(pax, layout)` — recommends the smallest sufficient hall **and mentions
  the upgrade**: 300 pax -> propose **RIVERVIEW_HALL (400, $2,710)** and note *"or the
  GRAND_BALLROOM Ballroom (1,500, $7,830) if you'd like more space/prestige."*

---

## 4. SOP prose -> compiled ruleset (shows (e) and (f) concretely)

**What the Wyndham Grand Chicago sales team writes (natural language):**

> Always confirm room count, dates, room category and occupancy before quoting —
> and never assume delegate count equals room count. If they mention a conference,
> ask which hall and whether they need AV; otherwise assume no conference. On any
> conference day, offer a gala dinner; if they take dinner, offer a bar package.
> Groups above 300 rooms, or any request for a hall we don't have, or any date
> inside a blackout, must go to the Director of Sales. You may offer up to 5% for a
> commitment within a week, or 8% for 150+ rooms; returning corporates up to 10%
> with manager sign-off. Warm, gracious, unhurried; sign off as "Wyndham Grand
> Chicago — Groups & Conventions."

**Compiles to (the ruleset the engines execute):**

```yaml
version: 2027-01-10T09:00Z#3
hotel_id: wyndham_grand_chicago
fields:            # (as section 3, with policies + depends_on)
cross_sell:
  - {when: {conference_dinner: true}, offer: [dinner_package]}
  - {when: {dinner_package: SET},     offer: [drinks_package]}
escalation:
  - {id: esc_large_group, when: "num_rooms > 300",      reason: "Director sign-off > 300 rooms"}
  - {id: esc_no_rate,     when: "pricing.missing_rate",  reason: "Requested item has no rate"}
  - {id: esc_blackout,    when: "date in BLACKOUT",      reason: "Date in blackout window"}
negotiation:        # -> discount_grid rows
voice_fragment: "Warm, gracious, unhurried. Sign off as 'Wyndham Grand Chicago — Groups & Conventions'."
```

Skills (the agent's playbooks from `ARCHITECTURE.md` §13) are shared across all
tenants; only `voice_fragment` above is Wyndham-specific.

---

## 5. Discounting (Table #1 + Table #2 + human dial)

How discounting works for Wyndham Grand Chicago — the single reference. **Two discounts,
two moments; the human dials the second.** (Mechanism: ARCHITECTURE §10.)

1. **Table #1 (volume)** is baked into the quote and **shown** in the bifurcation.
2. **Table #2 (extra % on the total bill)** applies **only if the client asks**, and
   only when a **condition** holds (volume, commitment, or loyalty).
3. **Every option** we propose carries its **own displacement** revenue + %.
4. **The human dials** how much of Table #2 to actually give (default 100%), then
   approves the follow-up.

```
RACK --weekend/peak--> LIST --Table #1 volume_matrix[rooms x nights]--> Q   (in the quote)
Q --Table #2 extra % on total (on request, condition-gated)--> suggested
  suggested --human dial 0..100% (default 100%)--> granted --> FINAL
  bounded by CEILING = min(Z 12% of Q , Q - economic_floor , cumulative 12%)
```

### Table #1 — volume discount (rooms x nights), automatic, in the quote

```
volume_matrix (discount % off the room rate; exactly one cell matches):
              1 night  2 nights  3+ nights
 1-49 rooms     0%       3%         5%
 50-149 rooms   8%      11%        14%
 150+ rooms    15%      19%        22%
```

Shown to the client in the bifurcation — e.g. TechCorp (150 rooms x 3 nights -> 22%):
```
Guest rooms  DLX/double, 150 x 3 nights
  Published (rack + weekend +8% Fri/Sat)          68,730.00
  Volume discount [150+ rooms, 3+ nights = 22%]  -15,120.60
  Net room charge                                 53,609.40
```
`line_floors` (no line may be authored/discounted below): rooms `rack*0.78`,
banquet `rack*0.85`, fnb `cost`.

### Table #2 — extra % on the total bill, only on request, condition-gated

```
discount_grid (extra % of the TOTAL pre-tax bill; additive up to the ceiling):
 id           | condition_expr                    | extra_pct | authorizer
 vol_large    | num_rooms >= 200 and nights >= 3  | 4%        | agent
 vol_mid      | num_rooms >= 100 and nights >= 2  | 2%        | agent
 early_commit | commit_within_days <= 7           | 3%        | agent
 loyalty      | is_returning == true              | 5%        | manager

discount_policy:  max_discount_pct Z=12% | cumulative_cap 12% | default_dial 100%
                  (floor = displacement economic_floor, not a config margin)
```

### Ceiling + human dial — worked (TechCorp: Q = $71,466.40 pre-tax, economic floor $11,791.20)

The economic floor is the minimum group revenue that keeps the deal HEALTHY (uplift
≥ 5%) on those dates; it comes from `displacement.analyze` (§6). Under the current
forecast the March TechCorp dates displace nothing, so the floor is low and the
absolute 12% cap binds.

```
eligible on first ask: vol_mid (150>=100 AND 3>=2) = 2%
CEILING = min( Z 12% x Q = 8,575.97 , Q - floor = 71,466.40 - 11,791.20 = 59,675.20 ,
               cumulative 12% x Q - 0 = 8,575.97 )
        = 8,575.97   (binding: absolute)
suggested_extra = 2% x Q = 1,429.33                                  (well under the ceiling)

human dial (rule 4, default 100%) — each setting re-priced with its own displacement (rule 3);
the granted amount is rounded to the whole dollar and taxed at the quote's blended 15.99%:
  f = 1.00  -> granted 1,429 -> subtotal 70,037.40 -> tax 11,197.76 -> TOTAL 81,235.16 ; uplift +29.7% HEALTHY
  f = 0.50  -> granted   715 -> subtotal 70,751.40 -> tax 11,311.92 -> TOTAL 82,063.32 ; uplift +30.0% HEALTHY

dangle (conditional): "confirm within 7 days -> +3% (early_commit)"
beyond ceiling / loyalty (5%, needs is_returning) -> manager sign-off ; else hold firm
```

When the dates do displace, the floor binds instead. For the Tue 12 Jan 2027 case in §6
(Q = $18,487.50, floor $23,911.88) Q is already below the floor, so CEILING = 0
(binding: economic_floor) and no extra discount is offered.

Guarantees: never exceeds **Z = 12%** of the bill, never takes group revenue below
the **economic floor** (the revenue that keeps uplift ≥ 5%), and the human can only
dial **down** from a safe suggestion. The AI only selects eligible rows and phrases;
the numbers are the engine's.

---

## 6. Worked walkthrough — a real enquiry, end to end

### Round 1 — enquiry arrives
> From: paige@techcorp.example
> "Planning TechCorp's annual leadership offsite at Wyndham Grand Chicago — about 250
> delegates, 3 nights from 12 March 2027. We'll need rooms, the main ballroom for a
> plenary on the 13th, and a gala dinner. Please share a proposal."

```
INTAKE AGENT (loads the DB form, §4.1):
 extract_facts:
   delegates=250 (guests, high conf)        dates: check-in 12 Mar, 3 nights -> nights 12,13,14
   needs_conference=true ("ballroom")       conference_date=13 Mar
   conference_dinner=true ("gala dinner")   "main ballroom" -> GRAND_BALLROOM (explicit)
 rule_engine.evaluate:
   missing_required: num_rooms, occupancy, room_type   (which_hall given explicitly)
   (delegates != rooms -> DO NOT infer num_rooms)
 suggesters (§4.2, deterministic, only for UNKNOWN fields):
   room_mix(250 guests, double) -> suggest 125 DLX twin-share
   best_hall not needed (hall was explicit)
   cross_sell: conference_dinner=true -> offer dinner tier, then drinks
 escalation.check: none
 -> phrase_questions + suggestions (voice: gracious)
```
Outbound (after manager approves the clarifier): "For 250 delegates we'd suggest
**125 twin-share Deluxe rooms** — confirm or adjust? Category? The Grand Ballroom
is noted for the plenary — projector/mics? And for the gala dinner, which menu tier
(Silver / Gold / Platinum)?" (delegate≠room made explicit; the room count is a
*suggestion*, not an assumption.)

### Round 2 — client answers
> "150 rooms, twin sharing, Deluxe is fine. Yes, Grand Ballroom. Gala dinner —
> the Gold menu, vegetarian-friendly. We'll need a projector and mics."

```
INTAKE AGENT:
 extract_facts: num_rooms=150 (OVERRIDES the 125 suggestion), occupancy=double, room_type=DLX,
                which_hall=GRAND_BALLROOM, needs_av=true, conference_dinner=true,
                dinner_package=DINNER_GOLD, dietary="veg-friendly" (note)
 rule_engine.evaluate: all MUST_ASK satisfied -> can_rough_quote = TRUE
   still-open OPTIONAL: drinks_package (cross-sell) -> keep offering
DEPLOYER AGENT (§4.3): can_rough_quote -> build a deterministic quote NOW from the
 minimum required (drinks still outstanding) -> fires the rough quote below.
```

**pricing.quote — Table #1 volume discount baked in and itemized (rule 1):**
```
Guest rooms  DLX/double, 150 x 3 nights
  Published (rack + weekend +8% Fri/Sat)          68,730.00
     [Fri/Sat 156.60 x150 x2 = 46,980.00 ; Sun 145.00 x150 = 21,750.00]
  Volume discount [150+ rooms, 3+ nights = 22%]  -15,120.60
  Net room charge                                 53,609.40
Grand Ballroom, full day (13th)                 7,830.00
Gala dinner GOLD, 39 x 250 pax                     9,750.00
AV: projector 181 + PA 96                            277.00
--------------------------------------------------------------
Subtotal (pre-tax) = Q                            71,466.40
Tax: rooms 53,609.40 @17.4% + other 17,857.00 @11.75%  11,426.23
GRAND TOTAL                                       82,892.63
```
The client is told they already have $15,120.60 (22%) off rooms — no hidden pricing.

**displacement.analyze (forecast for 12–14 Mar; capacity 600, group 150, C−G=450;
value per transient room = ADR x 1.25):**
```
Fri 12: demand 432 (0.72), fits in 450 -> displaced 0   value 161.50 x 1.25 = 201.875
Sat 13: demand 408 (0.68), fits        -> displaced 0   value 156.40 x 1.25 = 195.50
Sun 14: demand 360 (0.60), fits        -> displaced 0   value 153.00 x 1.25 = 191.25
Displaced transient revenue                                  =          0.00
Without group = 432x201.875 + 408x195.50 + 360x191.25
              = 87,210 + 79,764 + 68,850                     =    235,824.00
With group    = all transient kept 235,824.00 + Q 71,466.40  =    307,290.40
Uplift        = (307,290.40 - 235,824.00) / 235,824.00       =        +30.3%   (>= 5%) -> HEALTHY
Economic floor (min pre-tax group rev to stay HEALTHY)
              = 1.05 x 235,824.00 - 235,824.00 kept          =     11,791.20
```
Under the generated forecast, March is a softer month (Mon–Thu 80%, weekends lower),
so the 150-room TechCorp block **no longer displaces anything**: every night's
transient demand fits beside the group. The deal is still HEALTHY, but now because it
is pure incremental revenue, not because it out-earns displaced guests.

**A displacing case (same engine, peak business night).** 150 DLX double on
**Tue 12 Jan 2027, 1 night**, rooms only: $145 x 150 less 15% (150+ rooms / 1 night)
= group revenue **$18,487.50**.
```
Tue 12 Jan: demand 522 (0.87 x 600), room for 450 -> displaced 72
            value 195.00 x 1.25 = 243.75 ; displaced 72 x 243.75 =  17,550.00
Without group = 522 x 243.75                                 =    127,237.50
With group    = 450 x 243.75 + 18,487.50 = 109,687.50 + 18,487.50 = 128,175.00
Uplift        = (128,175.00 - 127,237.50) / 127,237.50       =        +0.74%  (0-5%) -> MARGINAL
Economic floor = 1.05 x 127,237.50 - 109,687.50              =     23,911.88
```
The group only just beats the transient guests it pushes out; it would need $23,911.88
to be HEALTHY.

**The card the manager sees (mirrors `reference.png`):**
```
Revenue $71,466.40   Displaced $0.00   Net Contribution $71,466.40   Uplift +30.3%
[HEALTHY DEAL · +30.3% uplift]  Every night's forecast transient demand fits beside
the group, so the whole group revenue is incremental (floor $11,791.20).
```

**EMAIL AGENT (front-desk writer, §13.5)** composes the Round-2 email: the rough
price quote **plus** the follow-up open questions, in one warm on-brand message —
itemised quote "$82,892.63 incl. tax, **subject to availability**", the assumptions
(breakfast/CP included; standard PA with hall), and the open/cross-sell question:
*offer a bar package for the gala?* (Standard Bar $30 ×250 = $7,500 pre-tax, if
taken). Manager approves the email -> send. **No hold yet** — this is a rough quote,
not the final proposal (invariant #6); the hold is placed with the proposal PDF.

Availability sanity check against dummy PMS seed: DLX available = total − sold −
holds = 12th 80, 13th 50, 14th 170 -> 150 DLX **not** available on the 13th (only
50). Route on whether a budget was stated (ARCHITECTURE §9.1):
- **No budget (this thread)** -> `find_available_dates(150 DLX x 3n, ±10)` scans
  nearby ranges for full availability and offers the nearest that fits, e.g.
  *"the 12–15 Mar block is tight on the 13th; the closest we can hold all 150 is
  9–12 April — would that work?"* (or a DLX+CLUB split: 90 of 150 on the 13th).
- **Budget stated (Variant B)** -> `optimize_to_budget` searches ±10 days for dates
  that are **both available and within budget**, pricing each.
Either way, no date is offered that we cannot actually hold.

### Round 3 — client answers the cross-sell; the Deployer recalculates
> "Yes, add the standard bar for the gala."

```
INTAKE AGENT: extract_facts: drinks_package = IMFL_BAR
DEPLOYER AGENT (§4.3): a new optional answer landed -> RECALCULATE the same quote:
  + Drinks: Standard Bar (IMFL_BAR)  30 x 250 pax = 7,500.00  (pre-tax, taxed @11.75%)
  Subtotal 71,466.40 + 7,500.00 = 78,966.40 -> tax 12,307.48 -> TOTAL 91,273.88
  displacement re-runs: displaced 0 ; with 235,824.00 + 78,966.40 = 314,790.40
                        -> uplift +33.49% (HEALTHY)
```
The Deployer did not wait for the drinks answer to quote (Round 2 already sent a real
number); it simply tightened the quote when the answer arrived. That is the rough ->
refine loop split across Intake (kept asking) and Deployer (kept repricing).

### Manager revises at the approval gate (revision chat, §13.4)
Before approving, the manager clicks **Talk to the Agent**: *"Warmer tone, and waive
the AV as a courtesy."*
```
"warmer tone"   -> WORDING      -> redraft prose; SAME locked quote
"waive the AV"  -> INPUT_CHANGE -> drop the AV line -> Deployer recomputes
                   78,966.40 - 277.00 = 78,689.40 -> tax 12,274.94 -> TOTAL 90,964.34
                   (uplift +33.37%, HEALTHY)
                   logged in revision_log; scoped to THIS email; property config untouched
```
Had the manager instead typed *"just make the total $54,000"*, that is a
`MANUAL_OVERRIDE` (recorded {who, when, from->to, note}); the adjustment is taxed at
the Round-3 quote's blended rate (12,307.48 / 78,966.40), so pre-tax = 54,000 /
(1 + 12,307.48 / 78,966.40) = 46,718.57 (tax 7,281.43), still above the $11,791.20
economic floor -> uplift +19.8%, HEALTHY, so on
these March dates it is recorded **without a warning**. An override that takes pre-tax
below the economic floor (e.g. under $23,911.88 on the 12 Jan night above) is
**warned but allowed** — the manager owns it and approves the send.

### Final — proposal PDF (Proposal agent, §13.5)
Once every pricing-affecting question is answered (rooms, dates, hall, AV, dinner,
drinks) -> `can_final_quote = TRUE` and exact pricing is unlocked. The **Proposal
agent** builds the formal **proposal PDF** from the locked final Quote + config
(line items templated exactly, cover narrative written front-desk style). On the
manager's approval of this real proposal, `pms.place_hold` fires (150 DLX 12–15 Mar
+ Grand Ballroom Salon 13th) and the PDF is sent. The email rough quotes were "subject to
availability"; the PDF is the committed deliverable with the hold behind it.

*Variants B and C are alternative branches from the Round-2 base quote
($82,892.63; Q = $71,466.40 pre-tax, before the drinks add-on) — not continuations
of Round 3.*

### Variant B — client had said "budget $82,000"
```
rough 82,892.63 > 82,000 -> optimize_to_budget -> ask hard/flexible
client: "dates are flexible."  flexible = {dates}
lever shift_dates +1d -> check in Sat 13 Mar, nights Sat-Sun-Mon
  (one weekend-surcharge night instead of two; volume cell still 150+/3+ = 22%):
  rooms (156.60 + 145.00 + 145.00) x 0.78 = 348.35 x150 = 52,252.20 ; subtotal 70,109.20 ;
  tax 11,190.08 ; total = 81,299.28  (< 82,000)

Each option scored with its OWN displacement (rule 3):
  Requested dates   : displaced 0.00 -> uplift +30.3% (HEALTHY) -- but over budget
  Option A (Sat 13) : Sat 13 / Sun 14 fit ; Mon 15 demand 480 (0.80) -> 30 displaced
                      x 212.50 = 6,375.00 ; without 250,614.00 ; with 314,348.20
                      -> uplift +25.4% (HEALTHY), floor 18,905.70, AND within budget
-> Option A (closest: dates only, deviation 0.1) fits the budget and stays HEALTHY.
```
The lower tax lets a one-day shift fit the budget: dropping just the Friday surcharge
night is enough. Moving the stay onto a busy Monday business night still **displaces**
some transient demand, so Option A earns the hotel less uplift than the requested dates
(+25.4% vs +30.3%). It is not "cheaper AND more profitable" — it is the closest
affordable option that remains HEALTHY. (Runners-up from the optimizer: check-in Sun 14
Mar, $79,705.93, displacing $12,750.00 for +20.5% uplift; or Wed 10 Mar, $81,299.28,
displacing $12,750.00 for +19.7% uplift.)

### Variant C — extra discount on request (applies the Discounting section §5)

Client: *"the room discount is good — can you do a bit better overall?"*
`classify -> PRICE_OBJECTION -> Table #2`. Following §5 for this deal (150 rooms,
3 nights, Q = $71,466.40, economic floor $11,791.20):

```
eligible NOW: vol_mid (150>=100 and 3>=2) = 2%   -> suggested $1,429.33 (< ceiling $8,575.97)
human dial default 100% -> granted $1,429 -> TOTAL $81,235.16 (uplift +29.7% HEALTHY; each dial level shown live)
dangle "confirm within 7 days -> +3% (early_commit)" ; loyalty (5%) -> manager sign-off
```

Nothing exceeds Z = 12% or takes group revenue below the economic floor; the human
dials only down. Full worked ceiling + dial + guarantees are in **§5 (Discounting)**.

Every dollar above traces to a rate-card row + modifier IDs + the ruleset version —
the audit artifact in `ARCHITECTURE.md` §12.

---

## 7. How to build & run this demo

1. **Provision tables** (InsForge, `insforge-cli` skill): the config tables in §2,
   the intake schema §3, the compiled ruleset §4, plus `pms_inventory` / `pms_holds`
   / `pms_bookings` from `DUMMY_PMS.md`, and a `forecast` table (§2).
2. **Seed** the rows above for `wyndham_grand_chicago` (Phase 1 fixture).
3. **Engines** (Python, pure): `pricing.quote`, `rule_engine.evaluate`,
   `displacement.analyze` — feed the Round-2 facts, assert the numbers in §6.
   This is the Phase-1 "done" check, runnable with no AI and no email.
4. **Loop** (Phase 2): wire `extract_facts` + `phrase_questions` + `render_quote` +
   the dummy PMS + the approval queue + the revision chat; structured state + audit
   in InsForge, chat memory in **mem0**; replay Rounds 1–3 over email. Keys from env.
5. **Economics** (Phase 3): add optimizer + the §5 discount mechanism + displacement;
   replay Variants B and C.

Because the numbers in §6 are fixed by the config in §2–§5, they double as the
demo's golden test: if the engine prints $82,892.63 and a HEALTHY +30.3% uplift from
the Round-2 facts (with the volume cell 150+/3+ = 22%), the core is correct.

## 8. Ten event scenarios (displacement across seasons)

Data: `backend/src/gsa/config/wyndham_scenarios.py`. Golden tests: `backend/tests/test_scenarios_wyndham.py`.
Seed them as dashboard leads with `uv run python scripts/seed_scenarios.py` (from `backend/`; drafts are
written by the agent, and nothing is sent because demo addresses use `.example`). Group revenue is pre-tax
(rooms after the volume discount, plus hall, AV, F&B). **Displacement revenue** = hotel revenue on the
stay dates with the group − without it (the incremental revenue from accepting) = group revenue −
transient revenue given up. % = displacement revenue / revenue without the group.

| # | Scenario | Rooms x nights, check-in | Group revenue | Transient given up | Displacement revenue | % | Verdict | Economic floor |
|---|---|---|---|---|---|---|---|---|
| 1 | Helix Pharma sales conference | 220 DLX x 3, Tue 19 Jan 2027 | $104,353.00 | $103,837.50 | $515.50 | +0.14% | MARGINAL | $122,923.12 |
| 2 | Hartwell-Carter wedding | 120 CLUB x 2, Fri 12 Feb 2027 | $83,369.30 | $14,568.75 | $68,800.55 | +29.58% | HEALTHY | $26,199.47 |
| 3 | KiteCloud team offsite | 40 DLX x 2, Sun 15 Nov 2026 | $11,822.20 | $0.00 | $11,822.20 | +6.18% | HEALTHY | $9,558.00 |
| 4 | Northstar Ventures board meeting | 15 DLX x 1, Mon 10 May 2027 | $2,902.00 | $0.00 | $2,902.00 | +4.46% | MARGINAL | $3,255.00 |
| 5 | Midwest Cardiology Society congress | 300 DLX x 4, Mon 6 Dec 2027 | $178,927.00 | $216,450.00 | −$37,523.00 | −7.37% | UNPROFITABLE | $241,897.50 |
| 6 | Volt Motors EV launch | 80 DLX x 1, Thu 17 Jun 2027 | $49,669.00 | $0.00 | $49,669.00 | +69.20% | HEALTHY | $3,588.75 |
| 7 | Meridian Bank leadership summit | 150 CLUB x 2, Wed 10 Mar 2027 | $65,468.00 | $12,750.00 | $52,718.00 | +25.84% | HEALTHY | $22,950.00 |
| 8 | Chicago Blaze team stay | 60 DLX x 5, Mon 9 Aug 2027 | $38,008.56 | $0.00 | $38,008.56 | +8.71% | HEALTHY | $21,819.00 |
| 9 | Lotus Films crew long stay | 100 DLX x 7, Sun 11 Apr 2027 | $78,201.52 | $0.00 | $78,201.52 | +15.90% | HEALTHY | $24,595.88 |
| 10 | Midwest Business Awards gala | 50 DLX x 1, Sat 12 Dec 2026 | $76,510.60 | $0.00 | $76,510.60 | +56.19% | HEALTHY | $6,807.94 |

Hand check (#5): Mon–Thu in Dec 2027 forecast 87% → demand 522, room for 300 → 222 displaced x
($195 x 1.25 = $243.75) x 4 nights = $216,450. Without = 522 x 243.75 x 4 = $508,950; with = 300 x 243.75
x 4 + 178,927 = $471,427 → −7.37%. The congress pays less than the peak-week business it pushes out.

Reading the table:
- Large groups on peak weekday nights (#1, #5) displace heavily; F&B-rich events (#6, #10) and
  off-peak or weekend stays (#3, #8, #9) displace nothing.
- #4 is MARGINAL with zero displacement: uplift is measured against the whole hotel's revenue on
  those dates, so a group adding under ~5% of that revenue stays MARGINAL even with no displacement.
- Note the hall is charged once per event, even for multi-day events (#1, #5); this is current engine behaviour.
