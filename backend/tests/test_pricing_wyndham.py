"""Golden test — reproduces the WYNDHAM_GRAND_DEMO.md worked numbers exactly.

If the pure engine prints these from the Round-2 facts, the pricing core is correct.
"""
from datetime import date

from gsa.config import wyndham
from gsa.engine.pricing import QuoteRequest, quote


def _round2_request(**overrides) -> QuoteRequest:
    base = dict(
        num_rooms=150, room_type="DLX", occupancy="double",
        checkin=date(2027, 3, 12), nights=3, pax=250,
        which_hall="GRAND_BALLROOM", av=("projector", "pa"),
        dinner_package="DINNER_GOLD",
    )
    base.update(overrides)
    return QuoteRequest(**base)


def test_march_12_2027_is_friday():
    # the demo assumes 12=Fri, 13=Sat (weekend surcharge), 14=Sun
    assert date(2027, 3, 12).weekday() == 4  # Fri
    assert date(2027, 3, 13).weekday() == 5  # Sat
    assert date(2027, 3, 14).weekday() == 6  # Sun


def test_rooms_line_volume_discount_baked_in():
    q = quote(wyndham, _round2_request())
    rooms = q.lines[0]
    # $145 x (1.08 Fri + 1.08 Sat + 1.00 Sun) x 150 rooms = 68,730, less 22% volume
    assert rooms.amount == 53_609.4


def test_round2_rough_quote_total():
    q = quote(wyndham, _round2_request())
    assert q.subtotal_pretax == 71_466.4  # rooms + hall 7,830 + AV 277 + Gold dinner 39 x 250
    assert q.tax == 11_426.23             # rooms 53,609.40 x 17.4% + other 17,857 x 11.75%
    assert q.total == 82_892.63


def test_round3_after_drinks_cross_sell():
    q = quote(wyndham, _round2_request(drinks_package="IMFL_BAR"))
    assert q.subtotal_pretax == 78_966.4  # + standard bar $30 x 250
    assert q.tax == 12_307.48             # other rises to 25,357 x 11.75%
    assert q.total == 91_273.88


def test_every_line_is_traceable():
    q = quote(wyndham, _round2_request())
    for line in q.lines:
        assert line.rule_trace, f"line {line.label!r} has no rule_trace"
