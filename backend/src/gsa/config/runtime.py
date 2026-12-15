"""Runtime hotel config ("knowledge"): the code defaults in config/wyndham.py overlaid with
sections edited in the console (gs_hotel_config). Engines read it exactly like the module.

A section groups attributes; its stored value is {ATTR: json}. Codecs turn JSON back into the
shapes the engines expect (sets, tuples, int keys). Saving validates by pricing a sample deal.
"""
from __future__ import annotations

import copy
import time
from datetime import date

from gsa.config import wyndham

SECTIONS: dict[str, dict] = {
    "rates": {"title": "Room rates & surcharges",
              "attrs": ["RATE_CARDS", "WEEKEND_DOW", "WEEKEND_PCT", "PEAK_PCT", "PEAK_RANGES"]},
    "volume": {"title": "Volume discount matrix", "attrs": ["VOLUME_MATRIX"]},
    "venues": {"title": "Venues", "attrs": ["CONFERENCE_ROOMS", "EVENT_TYPE_LAYOUT"]},
    "fnb": {"title": "AV, food & beverage",
            "attrs": ["EQUIPMENT", "FNB_PACKAGES", "DEFAULT_DINNER", "DRINKS", "DEFAULT_BAR"]},
    "taxes": {"title": "Taxes", "attrs": ["TAX_RATES"]},
    "forecast": {"title": "Demand forecast",
                 "attrs": ["FORECAST_CAPACITY", "FORECAST_MONTHS", "FORECAST_DOW", "WEDDING_MONTHS",
                           "WEDDING_SATURDAY", "TRANSIENT_ANCILLARY_PCT"]},
    "displacement": {"title": "Displacement thresholds", "attrs": ["DISPLACEMENT_THRESHOLDS"]},
    "discount": {"title": "Discount policy", "attrs": ["DISCOUNT_POLICY"]},
    "labels": {"title": "Display labels", "attrs": ["LABELS"]},
}
READ_ONLY = ["INTAKE_FIELDS"]

_ident = (lambda v: v, lambda v: v)
CODECS = {
    "WEEKEND_DOW": (sorted, set),
    "WEDDING_MONTHS": (sorted, set),
    "PEAK_RANGES": (lambda v: [[list(a), list(b)] for a, b in v],
                    lambda v: [(tuple(a), tuple(b)) for a, b in v]),
    "VOLUME_MATRIX": (lambda v: {str(r): {str(n): p for n, p in row.items()} for r, row in v.items()},
                      lambda v: {int(r): {int(n): p for n, p in row.items()} for r, row in v.items()}),
    "CONFERENCE_ROOMS": (lambda v: {k: {**x, "features": sorted(x["features"])} for k, x in v.items()},
                         lambda v: {k: {**x, "features": set(x["features"])} for k, x in v.items()}),
    "FORECAST_MONTHS": (lambda v: {f"{y}-{m:02d}": list(x) for (y, m), x in v.items()},
                        lambda v: {(int(k[:4]), int(k[5:7])): tuple(x) for k, x in v.items()}),
    "FORECAST_DOW": (lambda v: {str(k): list(x) for k, x in v.items()},
                     lambda v: {int(k): tuple(x) for k, x in v.items()}),
    "WEDDING_SATURDAY": (list, tuple),
}


class HotelConfig:
    """Same attributes as config/wyndham.py; overrides are {section: {ATTR: json}}."""

    def __init__(self, overrides: dict[str, dict] | None = None):
        for name in dir(wyndham):
            if name.isupper():
                setattr(self, name, copy.deepcopy(getattr(wyndham, name)))
        for section, value in (overrides or {}).items():
            for attr, raw in value.items():
                if attr in SECTIONS[section]["attrs"]:
                    setattr(self, attr, CODECS.get(attr, _ident)[1](raw))
        self.FORECAST = wyndham.build_forecast(self)

    def forecast_for(self, d):
        return wyndham.forecast_on(self, d)


def section_json(cfg, section: str) -> dict:
    """A section's current values as JSON, for the console."""
    return {a: copy.deepcopy(CODECS.get(a, _ident)[0](getattr(cfg, a))) for a in SECTIONS[section]["attrs"]}


def validate(overrides: dict[str, dict]) -> None:
    """Raise ValueError if the config can't price a sample deal or read the forecast."""
    from gsa.engine.displacement import analyze
    from gsa.engine.pricing import QuoteRequest, quote
    try:
        cfg = HotelConfig(overrides)
        room, occ = next((r, o) for r, rates in cfg.RATE_CARDS.items() for o in rates)
        hall = next(iter(cfg.CONFERENCE_ROOMS))
        q = quote(cfg, QuoteRequest(40, room, occ, date(2027, 3, 12), 3, pax=60, which_hall=hall,
                                    dinner_package=cfg.DEFAULT_DINNER, drinks_package=cfg.DEFAULT_BAR))
        analyze(cfg, q.subtotal_pretax, 40, date(2027, 3, 12), 3)
        cfg.forecast_for(date(2030, 1, 1))
    except Exception as exc:  # any shape problem surfaces as one clear message
        raise ValueError(f"config check failed: {type(exc).__name__}: {exc}") from exc


_TTL = 30.0
_cache: dict[str, tuple[float, HotelConfig]] = {}


def hotel_config(db, hotel_id: str = wyndham.HOTEL_ID) -> HotelConfig:
    """Cached runtime config (30s), rebuilt from gs_hotel_config."""
    hit = _cache.get(hotel_id)
    if hit and time.monotonic() - hit[0] < _TTL:
        return hit[1]
    rows = db.select("gs_hotel_config", hotel_id=hotel_id)
    cfg = HotelConfig({r["section"]: r["value"] for r in rows if r["section"] in SECTIONS})
    _cache[hotel_id] = (time.monotonic(), cfg)
    return cfg


def invalidate(hotel_id: str = wyndham.HOTEL_ID) -> None:
    _cache.pop(hotel_id, None)
