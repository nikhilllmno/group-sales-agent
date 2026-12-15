"""Ten demo event scenarios priced end to end (normalize -> quote -> displacement).

Regression lock for the scenario table in WYNDHAM_GRAND_DEMO.md section 8. The medical
congress row is hand-checked: 222 displaced rooms x $243.75 x 4 nights = $216,450.
"""
import pytest

from gsa.agent.orchestrator import _build_request, _normalize
from gsa.config import wyndham
from gsa.config.wyndham_scenarios import SCENARIOS
from gsa.engine import rules
from gsa.engine.displacement import analyze
from gsa.engine.pricing import quote

EXPECTED = {  # id: (pre-tax group revenue, displaced, uplift, verdict, economic floor)
    "demo-pharma-jan": (104_353.00, 103_837.50, 0.0014, "MARGINAL", 122_923.12),
    "demo-wedding-feb": (83_369.30, 14_568.75, 0.2958, "HEALTHY", 26_199.47),
    "demo-it-offsite-nov": (11_822.20, 0.0, 0.0618, "HEALTHY", 9_558.00),
    "demo-board-may": (2_902.00, 0.0, 0.0446, "MARGINAL", 3_255.00),
    "demo-medical-dec": (178_927.00, 216_450.00, -0.0737, "UNPROFITABLE", 241_897.50),
    "demo-auto-launch-jun": (49_669.00, 0.0, 0.6920, "HEALTHY", 3_588.75),
    "demo-bank-summit-mar": (65_468.00, 12_750.00, 0.2584, "HEALTHY", 22_950.00),
    "demo-cricket-aug": (38_008.56, 0.0, 0.0871, "HEALTHY", 21_819.00),
    "demo-film-crew-apr": (78_201.52, 0.0, 0.1590, "HEALTHY", 24_595.88),
    "demo-awards-dec": (76_510.60, 0.0, 0.5619, "HEALTHY", 6_807.94),
}


def _price(facts):
    f = _normalize(wyndham, facts)
    ev = rules.evaluate(f, wyndham.INTAKE_FIELDS)
    assert not ev.missing_required
    w = dict(f)
    for k, v in ev.defaults:
        w.setdefault(k, v)
    req = _build_request(w)
    q = quote(wyndham, req)
    return q, analyze(wyndham, q.subtotal_pretax, req.num_rooms, req.checkin, req.nights)


@pytest.mark.parametrize("s", SCENARIOS, ids=[s["id"] for s in SCENARIOS])
def test_scenario(s):
    q, d = _price(s["facts"])
    pre, displaced, uplift, verdict, floor = EXPECTED[s["id"]]
    assert (q.subtotal_pretax, d.displaced_revenue, d.uplift_pct, d.verdict, d.economic_floor) == \
        (pre, displaced, uplift, verdict, floor)
    assert not d.estimated_dates


def test_scenarios_cover_every_verdict():
    assert {v[3] for v in EXPECTED.values()} == {"HEALTHY", "MARGINAL", "UNPROFITABLE"}


def test_unknown_room_type_in_mix_is_asked_not_crashed():
    """BT3: '40 rooms, double occupancy' extracted as room type 'Double'."""
    f = _normalize(wyndham, {"room_mix": [{"room_type": "Double", "count": 40},
                                          {"room_type": "Suite", "count": 2}], "occupancy": "double"})
    assert "room_mix" not in f and "room_type" not in f
    assert f["num_rooms"] == 42


def test_mix_block_without_category_is_asked():
    f = _normalize(wyndham, {"room_mix": [{"count": 40}, {"room_type": "Suite", "count": 2}]})
    assert "room_mix" not in f and f["num_rooms"] == 42


def test_rooms_outside_the_mix_make_category_unknown():
    """BT3 variant: '40 rooms (no category) plus 2 suites' -> num_rooms 40, mix [2 suites]."""
    f = _normalize(wyndham, {"num_rooms": 40, "room_mix": [{"room_type": "Suite", "count": 2}]})
    assert "room_mix" not in f and "room_type" not in f and f["num_rooms"] == 40


def test_best_dinner_package_is_platinum():
    assert _normalize(wyndham, {"dinner_package": "your best dinner package"})["dinner_package"] == "DINNER_PLATINUM"


def test_stated_layout_implies_event_space():
    """DEMO-T1: 'launch event for 200, reception style' without needs_conference."""
    assert _normalize(wyndham, {"layout": "reception", "guests": 200})["needs_conference"] is True
    assert _normalize(wyndham, {"layout": "reception", "needs_conference": False})["needs_conference"] is False
