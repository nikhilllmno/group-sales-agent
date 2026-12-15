"""Manager quote adjustments, hand-checked on the Brightline quote
(40 Deluxe double x Tue-Wed 9-10 Mar 2027 = 11,600 less 3% volume = $11,252.00, rooms only)."""
from datetime import date

import pytest

from gsa.config import wyndham
from gsa.engine.adjust import apply_adjustments, line_key
from gsa.engine.pricing import QuoteRequest, quote

BASE = quote(wyndham, QuoteRequest(40, "DLX", "double", date(2027, 3, 9), 2))


def test_base_quote():
    assert (BASE.subtotal_pretax, BASE.tax, BASE.total) == (11_252, 1_957.85, 13_209.85)
    assert line_key(BASE.lines[0]) == "rooms"


def test_ten_percent_off_rooms_is_taxed_at_room_rate():
    q = apply_adjustments(wyndham, BASE, [{"kind": "discount", "target": "rooms", "percent": 10}])
    assert q.lines[-1].label == "Discount: 10% off Guest rooms, Deluxe Double"
    assert q.lines[-1].amount == -1_125.2
    assert q.subtotal_pretax == 10_126.8
    assert q.tax == 1_762.06          # 10,126.80 x 17.4%
    assert q.total == 11_888.86


def test_fixed_discount_on_total_uses_blended_rate():
    q = apply_adjustments(wyndham, BASE, [{"kind": "discount", "target": "total", "amount": 500}])
    assert q.subtotal_pretax == 10_752
    assert q.tax == 1_870.85          # 1,957.848 - 500 x 17.4%
    assert q.total == 12_622.85


def test_custom_line_taxed_as_other():
    q = apply_adjustments(wyndham, BASE, [{"kind": "custom", "label": "Airport transfers", "amount": 600}])
    assert q.subtotal_pretax == 11_852
    assert q.tax == 2_028.35          # 1,957.848 + 600 x 11.75%
    assert q.total == 13_880.35


def test_price_override_replaces_line():
    q = apply_adjustments(wyndham, BASE, [{"kind": "price", "target": "rooms", "amount": 10_000}])
    assert q.lines[0].amount == 10_000
    assert (q.subtotal_pretax, q.tax, q.total) == (10_000, 1_740, 11_740)


def test_unknown_line_target_is_rejected():
    with pytest.raises(ValueError):
        apply_adjustments(wyndham, BASE, [{"kind": "discount", "target": "drinks:IMFL_BAR", "percent": 5}])


def test_multi_day_event_prices_venue_and_av_per_day():
    """BT1: 'full day on March 16 and 17' -> venue and per-day AV charged for 2 days."""
    q = quote(wyndham, QuoteRequest(num_rooms=60, room_type="DLX", occupancy="double",
                                    checkin=date(2027, 3, 15), nights=3, which_hall="LAKESHORE_ROOM",
                                    av=("projector",), event_days=2))
    hall = next(l for l in q.lines if "Lakeshore" in l.label)
    av = next(l for l in q.lines if l.label.startswith("AV"))
    assert (hall.qty, hall.amount, av.amount) == (2, 2 * 1_690, 2 * 181)
    assert line_key(hall) == "conference_rooms:LAKESHORE_ROOM"


def test_single_occupancy_in_double_only_category_uses_room_rate():
    """BT4: 30 Club rooms single occupancy (Club has only a double rate)."""
    q = quote(wyndham, QuoteRequest(num_rooms=35, room_type="CLUB", occupancy="single",
                                    checkin=date(2027, 6, 8), nights=3,
                                    room_alloc=(("CLUB", 30), ("STE", 5))))
    club = q.lines[0]
    assert "Club Single" in club.label and "occupancy:single at double rate" in club.rule_trace


def test_working_lunch_priced_per_guest_per_day():
    q = quote(wyndham, QuoteRequest(num_rooms=25, room_type="DLX", occupancy="single",
                                    checkin=date(2027, 5, 18), nights=3, lunch_pax=25, lunch_days=2))
    lunch = q.lines[-1]
    assert lunch.label == "Standard Lunch (25 guests x 2 days)" and lunch.amount == 25 * 2 * 22


def test_stated_layout_and_video_conf_pick_a_fitting_room():
    from gsa.engine.suggest import best_hall
    assert best_hall(wyndham, 30, "ushape", {"projector", "video_conf"}).recommend == "BOARD_1"
    assert best_hall(wyndham, 25, "classroom", {"projector"}).recommend != "SYNDICATE_A"
