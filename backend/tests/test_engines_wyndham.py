"""Golden tests for rules, suggesters, discounting, and the optimizer (Wyndham)."""
from datetime import date

from gsa.config import wyndham
from gsa.engine import discount, optimizer, rules, suggest
from gsa.engine.pricing import QuoteRequest, quote


# ---------------- rules / intake readiness ----------------
def test_round1_needs_required_fields():
    facts = {"dates": "2027-03-12/3", "needs_conference": True}
    r = rules.evaluate(facts, wyndham.INTAKE_FIELDS)
    assert {"num_rooms", "occupancy", "room_type", "which_hall"} <= set(r.missing_required)
    assert not r.can_rough_quote


def _round2_facts(**extra):
    f = {"num_rooms": 150, "nights": 3, "dates": "2027-03-12/3", "occupancy": "double",
         "room_type": "DLX", "needs_conference": True, "which_hall": "GRAND_BALLROOM",
         "needs_av": True, "conference_dinner": True, "dinner_package": "DINNER_GOLD"}
    f.update(extra)
    return f


def test_round2_can_rough_not_final_until_drinks():
    r = rules.evaluate(_round2_facts(), wyndham.INTAKE_FIELDS)
    assert r.can_rough_quote
    assert not r.can_final_quote
    assert "drinks_package" in r.next_questions


def test_round3_final_after_drinks():
    r = rules.evaluate(_round2_facts(drinks_package="IMFL_BAR"), wyndham.INTAKE_FIELDS)
    assert r.can_final_quote


# ---------------- suggesters ----------------
def test_room_mix_double_occupancy():
    p = suggest.room_mix(wyndham, 250, "double", {"DLX": 300, "CLUB": 150, "STE": 50})
    assert p.rooms_needed == 125
    assert p.allocation == (("DLX", 125),)
    assert p.shortfall == 0


def test_room_mix_splits_and_flags_shortfall():
    p = suggest.room_mix(wyndham, 250, "double", {"DLX": 90, "CLUB": 10})
    assert p.allocation == (("DLX", 90), ("CLUB", 10))
    assert p.shortfall == 25


def test_best_hall_smallest_sufficient():
    assert suggest.best_hall(wyndham, 300, "theatre").recommend == "RIVERVIEW_HALL"


def test_best_hall_feature_filter_excludes_kaveri():
    # 150 banquet with no needs -> smallest is LAKESHORE (150)
    assert suggest.best_hall(wyndham, 150, "banquet").recommend == "LAKESHORE_ROOM"
    # requiring a dance_floor filters LAKESHORE out -> next smallest that has one
    pick = suggest.best_hall(wyndham, 150, "banquet", {"dance_floor"})
    assert pick.recommend != "LAKESHORE_ROOM"


# ---------------- discounting (Table #2) ----------------
def test_discount_offer_and_apply():
    q = quote(wyndham, QuoteRequest(150, "DLX", "double", date(2027, 3, 12), 3, pax=250,
                                which_hall="GRAND_BALLROOM", av=("projector", "pa"),
                                dinner_package="DINNER_GOLD"))
    off = discount.offer(wyndham, q, economic_floor=11_791.2, facts={"num_rooms": 150, "nights": 3})
    assert "vol_mid" in off.eligible and "vol_large" not in off.eligible
    assert off.binding == "absolute"                 # 12% of 71,466.40 < subtotal - floor
    assert off.suggested == 1_429.33                 # 2% of 71,466.40
    new = discount.apply_extra(wyndham, q, off.suggested)
    assert new.tax == 11_197.76                      # discount taxed at the blended 15.99%
    assert new.total == 81_235.16


def test_discount_never_crosses_economic_floor():
    q = quote(wyndham, QuoteRequest(150, "DLX", "double", date(2027, 3, 12), 3, pax=250,
                                which_hall="GRAND_BALLROOM", av=("projector", "pa"),
                                dinner_package="DINNER_GOLD"))
    off = discount.offer(wyndham, q, economic_floor=70_000, facts={"num_rooms": 150, "nights": 3})
    assert off.binding == "economic_floor"
    assert off.ceiling == 1_466.4                    # 71,466.40 - 70,000


# ---------------- optimizer (budget + availability) ----------------
def test_optimizer_shifts_dates_to_fit_budget():
    req = QuoteRequest(150, "DLX", "double", date(2027, 3, 12), 3, pax=250,
                       which_hall="GRAND_BALLROOM", av=("projector", "pa"),
                       dinner_package="DINNER_GOLD")
    assert quote(wyndham, req).total == 82_892.63         # over budget
    cands = optimizer.optimize_to_budget(wyndham, req, budget=82_000, flexible={"dates"})
    assert cands, "expected at least one affordable candidate"
    assert cands[0].total <= 82_000
    assert cands[0].total == 81_299.28                # Sat-Mon: one weekend night, not two
    assert cands[0].request.checkin != req.checkin


# ---------------- venue name matching ----------------
def test_match_hall_by_name():
    from gsa.agent.orchestrator import _match_hall
    assert _match_hall(wyndham, "the Grand Ballroom") == "GRAND_BALLROOM"
    assert _match_hall(wyndham, "Grand Ballroom Salon 1 please") == "SALON_1"
    assert _match_hall(wyndham, "riverview") == "RIVERVIEW_HALL"
    assert _match_hall(wyndham, "Riverfront Terrace") == "RIVERFRONT_TERRACE"
    assert _match_hall(wyndham, "Wyndham Grand Chicago") is None
