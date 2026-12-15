"""Displacement golden tests: hotel revenue on the stay dates with vs without the group.

Value per transient room = ADR x 1.25 (25% F&B/other). Forecast from config (USD).
"""
from datetime import date

from gsa.config import wyndham
from gsa.engine.displacement import analyze


def test_forecast_business_week_and_wedding_saturday():
    f = wyndham.FORECAST
    assert f["2027-01-12"] == {"capacity": 600, "occupancy": 0.87, "transient_adr": 195}    # Tue
    assert f["2027-01-16"] == {"capacity": 600, "occupancy": 0.92, "transient_adr": 204.75}  # wedding Sat
    assert f["2027-03-13"] == {"capacity": 600, "occupancy": 0.68, "transient_adr": 156.4}   # Sat
    assert f["2027-03-14"] == {"capacity": 600, "occupancy": 0.6, "transient_adr": 153}      # Sun


def test_march_group_fits_no_displacement():
    # demand 432 / 408 / 360 all fit beside 150 group rooms (cap - group = 450)
    r = analyze(wyndham, group_revenue_pretax=71_466.4, group_rooms=150,
                checkin=date(2027, 3, 12), nights=3)
    assert r.displaced_revenue == 0
    assert r.revenue_without == 235_824         # (432x161.5 + 408x156.4 + 360x153) x 1.25
    assert r.revenue_with == 307_290.4
    assert r.uplift_pct == 0.303
    assert r.verdict == "HEALTHY"
    assert r.economic_floor == 11_791.2         # 5% of revenue_without


def test_peak_night_displaces_and_is_marginal():
    # Tue 12 Jan 2027: demand 522, room for 450 -> 72 displaced x 243.75
    r = analyze(wyndham, group_revenue_pretax=18_487.5, group_rooms=150,
                checkin=date(2027, 1, 12), nights=1)
    assert r.by_night[0]["displaced_rooms"] == 72
    assert r.displaced_revenue == 17_550
    assert r.revenue_without == 127_237.5
    assert r.revenue_with == 128_175            # 450 x 243.75 + group
    assert r.displacement_revenue == 937.5      # incremental: with - without = group - given up
    assert r.uplift_pct == 0.0074
    assert r.verdict == "MARGINAL"
    assert r.economic_floor == 23_911.88        # 1.05 x without - kept transient


def test_cheap_group_on_peak_night_is_unprofitable():
    r = analyze(wyndham, group_revenue_pretax=10_000, group_rooms=150,
                checkin=date(2027, 1, 12), nights=1)
    assert r.uplift_pct < 0
    assert r.verdict == "UNPROFITABLE"


def test_date_outside_forecast_is_flagged_estimate():
    r = analyze(wyndham, group_revenue_pretax=10_000, group_rooms=50,
                checkin=date(2029, 1, 12), nights=1)   # Fri, Jan pattern: 0.88 - 0.08
    assert r.estimated_dates == ("2029-01-12",)
    assert r.by_night[0]["occupancy"] == 0.8
