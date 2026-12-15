# Dummy PMS — build doc

A stand-in for a real hotel Property Management System, used until we get vendor
PMS APIs. It is built on **InsForge** (Postgres tables) and sits behind the same
`PMSAdapter` interface the real PMS will implement, so swapping to a vendor later
is a new adapter class and nothing else.

See `ARCHITECTURE.md` for how the PMS fits the whole system. This doc is only the
dummy PMS.

## 1. What a PMS is (and is NOT) here

A PMS owns **inventory and bookings** — how many of each bookable resource exist
on each date, what is sold, and what is held.

- **In scope:** available counts per resource per date; place/release/confirm
  holds; hold expiry.
- **NOT in scope:** rates, discounts, packages, pricing — those are *our* config
  (rate cards, ruleset), never the PMS. The dummy PMS never returns a price.
- **Bookable resources:** guest room types (e.g. `DBL`, `STD`, `SUITE`) **and**
  function space (e.g. `HALL_A`). Both are just resources with a per-date count.

## 2. The adapter contract (Python)

The one interface both the dummy and the real PMS implement. The orchestrator and
availability step depend only on this.

```python
class PMSAdapter(Protocol):
    def check_availability(
        self, hotel_id: str, resource_id: str, dates: DateRange, qty: int
    ) -> AvailabilityResult: ...
        # per-date available count = total - sold - active_holds; is qty satisfiable each night?

    def place_hold(
        self, hotel_id: str, resource_id: str, dates: DateRange, qty: int, ttl_minutes: int
    ) -> Hold: ...
        # decrements availability by creating an ACTIVE hold; expires at now()+ttl

    def release_hold(self, hold_id: str) -> None: ...      # status -> RELEASED (idempotent)
    def confirm_hold(self, hold_id: str) -> Booking: ...   # status -> CONFIRMED (deal won)
    def get_hold(self, hold_id: str) -> Hold | None: ...

# Value objects
AvailabilityResult = {
  "available": bool,                       # qty satisfiable on EVERY night in range
  "by_night": [{ "date": date, "available": int, "requested": int }],
  "shortfall_nights": [date, ...],         # nights where available < requested
}
Hold    = { "hold_id", "hotel_id", "resource_id", "dates", "qty", "status", "expires_at" }
Booking = { "booking_id", "hold_id", "hotel_id", "resource_id", "dates", "qty" }
```

Invariant tie-in (`ARCHITECTURE.md` #6, no speculative holds): the loop calls
`check_availability` freely (read-only) on rough quotes, and only calls
`place_hold` at the **human-approval** step on a real proposal. `confirm_hold` runs
when the deal is won; `release_hold` on decline; expiry auto-releases the rest.

## 3. Data model (InsForge / Postgres)

Provision with the `insforge-cli` skill. Three tables, all scoped by `hotel_id`.

```
pms_inventory
  hotel_id      text        # FK-ish to our hotels config
  resource_id   text        # 'DBL' | 'STD' | 'SUITE' | 'HALL_A' ...
  resource_kind text        # 'room' | 'space'
  date          date
  total         int         # physical capacity of this resource on this date
  sold          int         # committed transient/other bookings (dummy: seeded)
  PRIMARY KEY (hotel_id, resource_id, date)

pms_holds
  hold_id       uuid  PK
  hotel_id      text
  resource_id   text
  start_date    date
  end_date      date        # exclusive (nights = end - start)
  qty           int
  status        text        # 'ACTIVE' | 'RELEASED' | 'CONFIRMED' | 'EXPIRED'
  expires_at    timestamptz
  created_at    timestamptz default now()

pms_bookings
  booking_id    uuid  PK
  hold_id       uuid        # the hold this was confirmed from
  hotel_id      text
  resource_id   text
  start_date    date
  end_date      date
  qty           int
  created_at    timestamptz default now()
```

RLS: service role (our Python backend) has full access; the config/approval UI
gets read-only on inventory. Keep it simple — this is a stand-in.

## 4. Availability computation

For each night `d` in `[start_date, end_date)`:

```
active_held(d)  = sum(qty) from pms_holds
                   where resource matches, status='ACTIVE', expires_at > now(),
                         and d in [start_date, end_date)
available(d)    = total(d) - sold(d) - active_held(d)
satisfiable(d)  = available(d) >= requested_qty
```

`check_availability` returns `available = all(satisfiable(d) for d in nights)` plus
the per-night breakdown and any `shortfall_nights`.

Expired holds must not count. Two ways to handle expiry (pick one):
- **Lazy (recommended, simplest):** the query filters `expires_at > now()`, so
  expired holds simply stop reducing availability. A periodic sweep flips their
  status to `EXPIRED` for cleanliness.
- **Sweep:** an InsForge scheduled function flips `ACTIVE -> EXPIRED` every minute.

### 4.1 Divisible / overlapping function space (units)

Counted guest rooms use the model above. A **divisible** space (a ballroom *is* its
sections) can't: the sections and the whole are the same physical space, so booking
one must block the others. Model space as **units** — the smallest indivisible
pieces — and map every bookable space resource to the units it occupies.

```
space_units (config):
  GRAND_BALLROOM -> {GB1,GB2,GB3}   SALON_1 -> {GB1}  SALON_2 -> {GB2}  SALON_3 -> {GB3}
  RIVERVIEW_HALL     -> {RV1,RV2}       RIVERVIEW_1 -> {RV1}      RIVERVIEW_2 -> {RV2}
  LAKESHORE_ROOM -> {LKS}   BOARD_1 -> {BR1}   BOARD_2 -> {BR2}   SYNDICATE_A/B/C -> {SYA}/{SYB}/{SYC}
  RIVERFRONT_TERRACE -> {TER}
```

A unit is occupied over a window if **any** active hold whose resource *contains*
that unit overlaps the window:

```python
space_available(resource, window):
    occupied = { u for h in active_holds_overlapping(window)
                   for u in space_units[h.resource] }
    return space_units[resource].isdisjoint(occupied)
# place_hold(resource, window): the hold records `resource`; every unit in
# space_units[resource] is thereby occupied for that window.
```

So a hold on `GRAND_BALLROOM` occupies {GB1,GB2,GB3} → every section unavailable; a
hold on `SALON_1` occupies {GB1} → the whole ballroom (and any combo using
section 1) is unavailable, but SALON_2/3 stay free. `pms_inventory` for spaces is
seeded **per unit** (`total = 1`); the composite resources live in the `space_units`
map. Space holds also carry a **time window** (see §4.2) — two events can share a
unit if their windows don't overlap.

### 4.2 Space holds carry a time window

Guest-room holds are per-night. Space holds are per **time window** within a day
(`start_ts, end_ts`), because a room can host different sessions at different times.
Add `start_ts`/`end_ts` to `pms_holds` for `resource_kind='space'`; overlap is
window-vs-window, not just date-vs-date. This is what lets the space plan (§4.2 of
`ARCHITECTURE.md`) reuse a room across non-overlapping sessions.

## 5. Holds lifecycle

```
place_hold   -> INSERT pms_holds (status=ACTIVE, expires_at=now()+ttl)
                (guard: re-check availability in the same transaction to avoid oversell)
release_hold -> UPDATE status=RELEASED where hold_id=? and status='ACTIVE'  (idempotent)
confirm_hold -> UPDATE status=CONFIRMED; INSERT pms_bookings; (optionally sold += qty)
expiry       -> status=EXPIRED (lazy filter or scheduled sweep)
```

Oversell guard: `place_hold` must re-check availability inside the write so two
concurrent holds can't both take the last rooms. With InsForge, do the check +
insert in one edge function / transaction, or use a conditional insert.

## 6. Seeding a pilot hotel

Insert `pms_inventory` rows for the pilot property across the date window you want
to demo (e.g. Mar–Apr 2027), for each room type and function space. Vary `sold`
per date so availability is realistic (some near-sellout nights, some slack) —
this also makes the displacement demo meaningful.

Example (illustrative):
```
DBL   2027-04-14  total=220  sold=120
DBL   2027-04-15  total=220  sold=180
DBL   2027-04-16  total=220  sold=90
HALL_A 2027-04-15 total=1    sold=0     resource_kind='space'
```

## 7. How the Python adapter talks to InsForge

`DummyPMSAdapter(PMSAdapter)` uses `@insforge/sdk` / REST against the project API
base (see `.env.local` / `AGENTS.md`). Reads for availability; writes for holds.
Keep all SQL/HTTP inside the adapter — the engines and orchestrator only see the
`PMSAdapter` methods. Use the `insforge` skill for the SDK calls and `insforge-cli`
for the table migrations.

## 8. Swap-to-real checklist (Phase 4)

When a vendor PMS API arrives:
1. Write `VendorPMSAdapter(PMSAdapter)` implementing the same five methods against
   the vendor API.
2. Map the vendor's availability/hold semantics into `AvailabilityResult` / `Hold`.
3. Flip the adapter binding (config/DI). No orchestrator, engine, or state change.
4. Retire `pms_inventory` / `pms_holds` (or keep for local dev/tests).

## 9. Non-goals

No rates or pricing (our config owns that). No guest profiles, folios, check-in/out,
housekeeping, or channel management. No real financial records. This is inventory +
holds only, just enough to make "availability is real" true against a controllable
store and to exercise the hold lifecycle end to end.
