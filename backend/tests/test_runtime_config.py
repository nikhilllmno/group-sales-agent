"""Runtime hotel config: DB JSON overlays behave exactly like config/wyndham.py."""
import json
from datetime import date

import pytest

from gsa.config import runtime, wyndham
from gsa.engine.displacement import analyze
from gsa.engine.pricing import QuoteRequest, quote

REQ = QuoteRequest(150, "DLX", "double", date(2027, 3, 12), 3, pax=250,
                   which_hall="GRAND_BALLROOM", av=("projector", "pa"), dinner_package="DINNER_GOLD")


def all_sections_as_json():
    # through real JSON, as the DB would store it
    return json.loads(json.dumps({s: runtime.section_json(wyndham, s) for s in runtime.SECTIONS}))


def test_full_json_round_trip_prices_like_the_module():
    cfg = runtime.HotelConfig(all_sections_as_json())
    assert quote(cfg, REQ).total == quote(wyndham, REQ).total == 82_892.63
    r = analyze(cfg, 18_487.5, 150, date(2027, 1, 12), 1)
    assert (r.displaced_revenue, r.economic_floor) == (17_550, 23_911.88)
    assert cfg.forecast_for(date(2029, 1, 12)) == wyndham.forecast_for(date(2029, 1, 12))


def test_edited_rate_changes_the_price():
    rates = runtime.section_json(wyndham, "rates")
    rates["RATE_CARDS"]["DLX"]["double"] = 150
    q = quote(runtime.HotelConfig({"rates": rates}), REQ)
    # $150 x (1.08 + 1.08 + 1.00) x 150 rooms = 71,100 less 22% volume
    assert q.lines[0].amount == 55_458


def test_edited_forecast_month_changes_displacement():
    fc = runtime.section_json(wyndham, "forecast")
    fc["FORECAST_MONTHS"]["2027-01"] = [0.95, 195]   # Tue 12 Jan: 570 guests, room for 450
    r = analyze(runtime.HotelConfig({"forecast": fc}), 18_487.5, 150, date(2027, 1, 12), 1)
    assert r.by_night[0]["displaced_rooms"] == 120


def test_validation_rejects_malformed_sections():
    with pytest.raises(ValueError):
        runtime.validate({"rates": {"RATE_CARDS": "not a table"}})
    with pytest.raises(ValueError):
        runtime.validate({"forecast": {"FORECAST_MONTHS": {"bad": [1]}}})
    runtime.validate({"taxes": {"TAX_RATES": {"rooms": 0.15, "other": 0.1}}})   # valid passes
