"""Wyndham Grand Chicago demo tenant config.

Illustrative values (not Wyndham's actual pricing), in USD: converted from the original
INR demo at 83 INR = 1 USD and rounded. Downtown Chicago city hotel. Mirrors WYNDHAM_GRAND_DEMO.md.
This lives in Python for the Phase-1 pure-engine work; it moves to InsForge tables
in Step 2 without changing the engine (the engine takes config as an argument).
"""
from __future__ import annotations

HOTEL_ID = "wyndham_grand_chicago"
CURRENCY = "USD"

# room_type -> occupancy -> base per room-night
RATE_CARDS = {
    "DLX": {"double": 145, "single": 127},
    "CLUB": {"double": 217},
    "STE": {"double": 386},
}

# per-night surcharges applied before the volume discount
WEEKEND_DOW = {4, 5}  # Fri, Sat (Python weekday(): Mon=0 .. Sun=6)
WEEKEND_PCT = 0.08
PEAK_PCT = 0.25
# peak season as (month, day) inclusive ranges spanning the year end
PEAK_RANGES = [((12, 20), (12, 31)), ((1, 1), (1, 5))]

# volume discount: depends on rooms AND nights (both). Exactly one cell matches.
# room band lower bound -> night band lower bound -> discount fraction
VOLUME_MATRIX = {
    1: {1: 0.00, 2: 0.03, 3: 0.05},
    50: {1: 0.08, 2: 0.11, 3: 0.14},
    150: {1: 0.15, 2: 0.19, 3: 0.22},
}

# venues: capacity by layout + features (hard filters for best_hall) + rates
def _v(full, half, cap, features):
    return {"full_day": full, "half_day": half, "capacity": cap, "features": set(features)}

CONFERENCE_ROOMS = {
    "GRAND_BALLROOM": _v(7_830, 4_820,
        {"theatre": 1500, "banquet": 600, "classroom": 800, "reception": 2000},
        {"projector", "stage", "dance_floor", "led_wall"}),
    "SALON_1": _v(2_890, 1_810,
        {"theatre": 480, "banquet": 200, "classroom": 260, "ushape": 120, "reception": 650},
        {"projector", "dance_floor"}),
    "RIVERVIEW_HALL": _v(2_710, 1_690,
        {"theatre": 400, "banquet": 250, "classroom": 250, "ushape": 120, "reception": 500},
        {"projector", "dance_floor"}),
    "LAKESHORE_ROOM": _v(1_690, 1_080,
        {"theatre": 250, "banquet": 150, "classroom": 150, "ushape": 80, "reception": 300},
        {"projector"}),
    "BOARD_1": _v(720, 480,
        {"theatre": 40, "classroom": 30, "ushape": 30}, {"projector", "video_conf"}),
    "BOARD_2": _v(480, 300,
        {"theatre": 20, "classroom": 18, "ushape": 18}, {"projector", "video_conf"}),
    "SYNDICATE_A": _v(300, 180, {"theatre": 30, "classroom": 24, "ushape": 20}, {"projector"}),
    "RIVERFRONT_TERRACE": _v(4_220, 2_410,
        {"theatre": 1000, "banquet": 800, "reception": 1500},
        {"outdoor", "natural_light", "stage_riggable", "weather_dependent"}),
}

# event type -> default seating layout (how extracted facts pick the layout)
EVENT_TYPE_LAYOUT = {
    "conference": "theatre", "plenary": "theatre", "seminar": "theatre", "agm": "theatre",
    "training": "classroom", "workshop": "classroom",
    "board": "ushape", "meeting": "ushape",
    "gala": "banquet", "awards": "banquet", "wedding": "banquet",
    "cocktail": "reception", "networking": "reception", "launch": "reception",
}

EQUIPMENT = {  # per day
    "projector": 181,
    "pa": 96,
    "led_wall": 1_446,
}

FNB_PACKAGES = {  # per person
    "DINNER_SILVER": 27,
    "DINNER_GOLD": 39,
    "DINNER_PLATINUM": 54,
    "LUNCH_STD": 22,
    "HI_TEA": 11,
}
DEFAULT_DINNER = "DINNER_GOLD"  # mid-tier suggested when a gala dinner is requested w/o a menu

DRINKS = {  # per person
    "SOFT_BEV": 7,
    "IMFL_BAR": 30,
    "PREMIUM_BAR": 48,
}
DEFAULT_BAR = "IMFL_BAR"  # standard tier when a bar is requested without a tier

# Human-readable display names for quote lines (client-facing). Internal tokens stay
# the config keys / rule_trace; this maps them to formal labels for the proposal.
LABELS = {
    # room types + occupancy
    "DLX": "Deluxe", "CLUB": "Club", "STE": "Suite",
    "double": "Double", "single": "Single",
    # venues
    "GRAND_BALLROOM": "Grand Ballroom", "SALON_1": "Grand Ballroom Salon 1", "RIVERVIEW_HALL": "Riverview Hall",
    "LAKESHORE_ROOM": "Lakeshore Room", "BOARD_1": "Boardroom 1", "BOARD_2": "Boardroom 2",
    "SYNDICATE_A": "Syndicate A", "RIVERFRONT_TERRACE": "Riverfront Terrace",
    "full_day": "full day", "half_day": "half day",
    # AV
    "projector": "Projector", "pa": "PA system", "led_wall": "LED wall",
    # F&B
    "DINNER_SILVER": "Silver Dinner", "DINNER_GOLD": "Gold Dinner",
    "DINNER_PLATINUM": "Platinum Dinner", "LUNCH_STD": "Standard Lunch", "HI_TEA": "High Tea",
    # drinks
    "SOFT_BEV": "Soft Beverages", "IMFL_BAR": "Standard Bar", "PREMIUM_BAR": "Premium Bar",
    # intake fields shown in client-facing assumptions
    "needs_conference": "Event space", "needs_av": "AV", "meal_plan": "Meal plan",
    "CP": "Breakfast included", "conference_dinner": "Dinner",
}

# Chicago-style taxes by line category: hotel accommodation tax on rooms, sales/F&B tax on
# venue, AV, food and beverage. A negotiated discount is taxed at the quote's blended rate.
TAX_RATES = {"rooms": 0.174, "other": 0.1175}

# --- forecast (hypothetical, until the RM API) -------------------------------------------
# Downtown business hotel: Mon-Thu busiest (corporate), Sunday lowest, Saturday lifted in
# the Nov-Feb holiday/wedding season. Monthly values are the Mon-Thu baseline; other days adjust.
FORECAST_CAPACITY = 600
FORECAST_MONTHS = {  # (year, month) -> (Mon-Thu occupancy, Mon-Thu transient ADR USD)
    (2026, 10): (0.78, 165), (2026, 11): (0.84, 180), (2026, 12): (0.86, 190),
    (2027, 1): (0.87, 195), (2027, 2): (0.85, 185), (2027, 3): (0.80, 170),
    (2027, 4): (0.70, 150), (2027, 5): (0.62, 140), (2027, 6): (0.66, 145),
    (2027, 7): (0.72, 155), (2027, 8): (0.75, 160), (2027, 9): (0.77, 165),
    (2027, 10): (0.79, 168), (2027, 11): (0.85, 185), (2027, 12): (0.87, 195),
    (2028, 1): (0.88, 200), (2028, 2): (0.86, 190), (2028, 3): (0.81, 175),
}
# weekday() -> (occupancy points delta, ADR multiplier); Mon=0 .. Sun=6
FORECAST_DOW = {4: (-0.08, 0.95), 5: (-0.12, 0.92), 6: (-0.20, 0.90)}
WEDDING_MONTHS = {11, 12, 1, 2}
WEDDING_SATURDAY = (0.05, 1.05)
# F&B / other spend per occupied transient room, as a share of ADR
TRANSIENT_ANCILLARY_PCT = 0.25


def build_forecast(c) -> dict:
    """Daily forecast date -> capacity, occupancy, transient_adr from c's monthly table.
    c is this module or a runtime HotelConfig with the same attributes."""
    from datetime import date, timedelta
    out = {}
    for (y, m), (occ, adr) in c.FORECAST_MONTHS.items():
        d = date(y, m, 1)
        while d.month == m:
            out[d.isoformat()] = _day(c, occ, adr, d)
            d += timedelta(days=1)
    return out


def _day(c, occ: float, adr: float, d) -> dict:
    delta, mult = (c.WEDDING_SATURDAY if d.weekday() == 5 and d.month in c.WEDDING_MONTHS
                   else c.FORECAST_DOW.get(d.weekday(), (0.0, 1.0)))
    return {"capacity": c.FORECAST_CAPACITY, "occupancy": round(min(1.0, occ + delta), 4),
            "transient_adr": round(adr * mult, 2)}


def forecast_on(c, d) -> tuple[dict, bool]:
    """(forecast, is_estimate) for a date. Outside the table, reuse that month's latest year
    pattern for the same weekday and flag it as an estimate."""
    key = d.isoformat()
    if key in c.FORECAST:
        return c.FORECAST[key], False
    years = [y for (y, m) in c.FORECAST_MONTHS if m == d.month]
    occ, adr = c.FORECAST_MONTHS[(max(years), d.month)]
    return _day(c, occ, adr, d), True


_self = __import__("sys").modules[__name__]
FORECAST = build_forecast(_self)


def forecast_for(d) -> tuple[dict, bool]:
    return forecast_on(_self, d)

# verdict on hotel-level uplift: (revenue with group - without) / without, on those dates
DISPLACEMENT_THRESHOLDS = {"healthy_uplift": 0.05, "marginal_uplift": 0.0}

# --- intake form (the DB-driven schema; policy = MUST_ASK | (DEFAULT,val) | OPTIONAL) ---
# depends_on: [(field, expected)]; expected may be a literal or "SET". affects_pricing gates final quote.
INTAKE_FIELDS = [
    {"id": "num_rooms", "policy": ("MUST_ASK",), "affects_pricing": True, "suggest": "room_mix"},
    {"id": "dates", "policy": ("MUST_ASK",), "affects_pricing": True},
    {"id": "occupancy", "policy": ("MUST_ASK",), "affects_pricing": True},
    {"id": "room_type", "policy": ("MUST_ASK",), "affects_pricing": True, "suggest": "room_mix"},
    {"id": "needs_conference", "policy": ("DEFAULT", False), "affects_pricing": True},
    {"id": "which_hall", "policy": ("MUST_ASK",), "depends_on": [("needs_conference", True)],
     "affects_pricing": True, "suggest": "best_hall"},
    {"id": "needs_av", "policy": ("DEFAULT", False), "depends_on": [("needs_conference", True)],
     "affects_pricing": True},
    {"id": "conference_dinner", "policy": ("OPTIONAL",), "depends_on": [("needs_conference", True)],
     "affects_pricing": True, "cross_sell": "dinner_package"},
    {"id": "dinner_package", "policy": ("OPTIONAL",), "depends_on": [("conference_dinner", True)],
     "affects_pricing": True, "cross_sell": "drinks_package"},
    {"id": "drinks_package", "policy": ("OPTIONAL",), "depends_on": [("dinner_package", "SET")],
     "affects_pricing": True},
    {"id": "meal_plan", "policy": ("DEFAULT", "CP"), "affects_pricing": True},
]

# --- Table #2 negotiation grid (extra % on the total bill; condition-gated) ---
DISCOUNT_GRID = [
    {"id": "vol_large", "extra_pct": 0.04, "auth": "agent",
     "cond": lambda f: f.get("num_rooms", 0) >= 200 and f.get("nights", 0) >= 3},
    {"id": "vol_mid", "extra_pct": 0.02, "auth": "agent",
     "cond": lambda f: f.get("num_rooms", 0) >= 100 and f.get("nights", 0) >= 2},
    {"id": "early_commit", "extra_pct": 0.03, "auth": "agent",
     "cond": lambda f: f.get("commit_within_days", 999) <= 7},
    {"id": "loyalty", "extra_pct": 0.05, "auth": "manager",
     "cond": lambda f: bool(f.get("is_returning", False))},
]
DISCOUNT_POLICY = {"max_discount_pct": 0.12,  # floor comes from displacement economic_floor
                   "cumulative_cap": 0.12, "default_dial": 1.0}

# --- budget optimizer levers + deviation weights (lower weight = preferred) ---
LEVERS = {
    "shift_dates": {"range": (-10, 10)},
    "reduce_nights": {"min": 2},
    "downgrade_dinner": {"ladder": ["DINNER_PLATINUM", "DINNER_GOLD", "DINNER_SILVER"]},
}
DEVIATION_WEIGHTS = {"dates": 1, "nights": 4, "dinner": 6, "room_type": 5}

