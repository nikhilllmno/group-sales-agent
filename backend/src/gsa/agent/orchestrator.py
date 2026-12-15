"""The orchestrator — a guided state machine (not a free-roaming agent). Each inbound
email: extract (AI) -> normalize -> evaluate (DET) -> Deployer quote + displacement +
availability (DET) -> compose draft (AI prose around locked numbers). State in InsForge.
"""
from __future__ import annotations

import dataclasses
import re
import time
from datetime import date, datetime, timezone

from gsa.adapters.pms_insforge import InsForgePMS
from gsa.agent import compose, correct, planner, recalc
from gsa.agent.email_threads import base_subject, reply_subject, strip_quoted, transcript
from gsa.agent.extract import extract_facts, interpret_edit
from gsa.engine import displacement, rules, suggest
from gsa.engine.adjust import apply_adjustments, line_key
from gsa.engine.pricing import QuoteRequest, _room_rate, _volume_pct, quote
from gsa.engine.types import Quote, QuoteLine


def quote_from_json(qj: dict) -> Quote:
    """Rebuild a Quote from its stored JSON (for refining an existing draft)."""
    lines = tuple(QuoteLine(l["label"], l["qty"], l["unit"], l["unit_price"], l["amount"],
                            tuple(l.get("rule_trace", []))) for l in qj["lines"])
    return Quote(lines, qj["subtotal_pretax"], qj["tax"], qj["total"], qj.get("currency", "USD"))

_ROOM = {"deluxe": "DLX", "club": "CLUB", "suite": "STE", "dlx": "DLX", "ste": "STE"}
_DINNER = {"gold": "DINNER_GOLD", "silver": "DINNER_SILVER", "platinum": "DINNER_PLATINUM",
           "best": "DINNER_PLATINUM", "premium": "DINNER_PLATINUM", "top": "DINNER_PLATINUM"}
_DRINKS = {"imfl": "IMFL_BAR", "premium": "PREMIUM_BAR", "soft": "SOFT_BEV"}
_QTXT = {
    "num_rooms": "How many rooms, and single or twin sharing?",
    "dates": "What are the event dates and how many nights?",
    "occupancy": "Single or twin/double occupancy?",
    "room_type": "Which room category - Deluxe, Club, or Suite?",
    "which_hall": "Which conference venue would you like?",
    "conference_dinner": "Would you like a gala dinner?",
    "dinner_package": "Which dinner menu - Silver, Gold, or Platinum?",
    "drinks_package": "Shall we add a bar package for the gala?",
    "needs_av": "Do you need AV (projector / microphones)?",
}


def _match_hall(cfg, text: str) -> str | None:
    """Venue key for free text: the longest display name it contains wins (so "Grand Ballroom
    Salon 1" beats "Grand Ballroom"), else a distinctive word of the label."""
    if text.strip().upper() in cfg.CONFERENCE_ROOMS:
        return text.strip().upper()
    t = text.lower()
    by_label = sorted(cfg.CONFERENCE_ROOMS, key=lambda v: -len(cfg.LABELS.get(v, v)))
    for vid in by_label:
        if cfg.LABELS.get(vid, vid).lower() in t:
            return vid
    tokens = set(re.findall(r"[a-z0-9]+", t))
    generic = {"grand", "hall", "room", "ballroom", "salon", "the"}
    for vid in by_label:
        words = {w for w in cfg.LABELS.get(vid, vid).lower().split() if w not in generic}
        if any(not w.isdigit() for w in words) and words <= tokens:
            return vid
    return None


def _normalize(cfg, facts: dict) -> dict:
    f = dict(facts)
    if isinstance(f.get("room_mix"), list) and f["room_mix"]:
        mix = []
        for it in f["room_mix"]:
            rt = _ROOM.get(str(it.get("room_type") or "").strip().lower(), it.get("room_type"))
            if it.get("count"):
                mix.append({"room_type": rt, "count": int(it["count"])})
        stated = int(f.get("num_rooms") or 0)
        if any(m["room_type"] not in cfg.RATE_CARDS for m in mix) or stated > sum(m["count"] for m in mix):
            # e.g. "40 rooms, double occupancy" read as room type "Double": keep the room count,
            # drop the mix so the category is asked instead of guessed (and pricing never crashes)
            f.setdefault("num_rooms", sum(m["count"] for m in mix))
            f.pop("room_mix")
            mix = []
        if mix:
            f["room_mix"] = mix
            f.setdefault("num_rooms", sum(m["count"] for m in mix))
            f.setdefault("room_type", mix[0]["room_type"])  # satisfies MUST_ASK room_type
    if isinstance(f.get("room_type"), str):
        f["room_type"] = _ROOM.get(f["room_type"].strip().lower(), f["room_type"])
    if f.get("needs_conference") is None and (f.get("layout") or f.get("which_hall")):
        f["needs_conference"] = True  # a seating layout or a named venue means event space is needed
    if isinstance(f.get("which_hall"), str):
        f["which_hall"] = _match_hall(cfg, f["which_hall"]) or f["which_hall"]
    if isinstance(f.get("dinner_package"), str):
        dp = f["dinner_package"].lower()
        f["dinner_package"] = next((v for k, v in _DINNER.items() if k in dp), f["dinner_package"])
    if isinstance(f.get("drinks_package"), str):
        dp = f["drinks_package"].lower()
        # a bare "bar package" (no tier) -> the standard tier; client already said yes
        f["drinks_package"] = next((v for k, v in _DRINKS.items() if k in dp), cfg.DEFAULT_BAR)
    if f.get("occupancy") == "twin":
        f["occupancy"] = "double"
    if f.get("checkin") and f.get("nights"):
        f["dates"] = f"{f['checkin']}+{f['nights']}n"  # satisfies the 'dates' required field
    # defensive: drop any config-keyed value that didn't resolve, so pricing never crashes
    # on a bad key - the field simply becomes unknown again (re-asked / re-suggested).
    if f.get("room_type") and not f.get("room_mix") and f["room_type"] not in cfg.RATE_CARDS:
        f.pop("room_type")
    if f.get("dinner_package") and f["dinner_package"] not in cfg.FNB_PACKAGES:
        f.pop("dinner_package")
    if f.get("drinks_package") and f["drinks_package"] not in cfg.DRINKS:
        f.pop("drinks_package")
    if f.get("which_hall") and f["which_hall"] not in cfg.CONFERENCE_ROOMS:
        f.pop("which_hall")
    if f.get("which_hall"):
        f["needs_conference"] = True  # a booked venue means event space is needed
    return f


def _describe_changes(edit: dict, q, old_q) -> str:
    """Plain list of what the deal/pricing step changed, for the Email Corrector."""
    out = [f"- set {k} = {v}" for k, v in edit["set"].items()]
    out += [f"- removed {k}" for k in edit["remove"]]
    out += [f"- remove this question from the email: {x}" for x in edit["drop_questions"]]
    out += [f"- add this question to the email's confirm list: {x}" for x in edit["add_questions"]]
    if q is not None:
        old = {l.label for l in old_q.lines} if old_q else set()
        out += [f"- quote line now present: {l.label} ({compose._inr(l.amount)})"
                for l in q.lines if l.label not in old]
        if old_q and q.total != old_q.total:
            out.append(f"- quote total changed from {compose._inr(old_q.total)} to {compose._inr(q.total)}")
    if edit["wording"]:
        out.append(f"- wording: {edit['wording']}")
    return "\n".join(out) or "- none (wording only)"


def _fmt(L, v) -> str:
    """Client-facing value: config keys -> labels, booleans -> Yes/No."""
    if isinstance(v, bool):
        return "Yes" if v else "No"
    return L(v) if isinstance(v, str) else str(v)


def _build_request(f: dict) -> QuoteRequest:
    alloc = tuple((m["room_type"], int(m["count"])) for m in f.get("room_mix") or [])
    return QuoteRequest(
        num_rooms=int(f["num_rooms"]), room_type=f.get("room_type", "DLX"),
        occupancy=f.get("occupancy", "double"),
        checkin=date.fromisoformat(f["checkin"]), nights=int(f["nights"]),
        room_alloc=alloc,
        pax=int(f.get("pax") or f.get("guests") or 0),
        which_hall=f.get("which_hall"),
        av=("projector", "pa") if f.get("needs_av") else (),
        event_days=max(1, int(f.get("event_days") or 1)),
        lunch_pax=int(f.get("lunch_guests") or 0),
        lunch_days=max(1, int(f.get("lunch_days") or f.get("event_days") or 1)),
        dinner_package=f.get("dinner_package"), drinks_package=f.get("drinks_package"),
        dinner_pax=int(f.get("dinner_guests") or 0),
    )


def _quote_json(q):
    return {"lines": [dataclasses.asdict(l) | {"rule_trace": list(l.rule_trace)} for l in q.lines],
            "subtotal_pretax": q.subtotal_pretax, "tax": q.tax, "total": q.total, "currency": q.currency}


class GroupSalesAgent:
    def __init__(self, db, cfg, hotel_id: str = "wyndham_grand_chicago"):
        """cfg is a config object, or a callable returning the current one (console edits)."""
        self.db, self._cfg, self.hotel_id = db, cfg, hotel_id
        self.pms = InsForgePMS(db, hotel_id)

    @property
    def cfg(self):
        return self._cfg() if callable(self._cfg) else self._cfg

    def _load(self, thread_id: str) -> dict | None:
        rows = self.db.select("gs_enquiries", thread_id=thread_id)
        return rows[0] if rows else None

    def _catalog(self) -> str:
        """What the hotel offers (names only, NO prices/numbers) so the agent can answer
        'what do you have?' style questions."""
        cfg = self.cfg
        L = lambda t: cfg.LABELS.get(t, t)
        rooms = ", ".join(L(k) for k in cfg.RATE_CARDS)
        halls = sorted(cfg.CONFERENCE_ROOMS.items(),
                       key=lambda kv: -(kv[1]["capacity"].get("theatre") or kv[1]["capacity"].get("banquet") or 0))
        hall_names = ", ".join(L(k) for k, _ in halls)
        dinners = ", ".join(L(k) for k in cfg.FNB_PACKAGES if str(k).startswith("DINNER"))
        bars = ", ".join(L(k) for k in cfg.DRINKS)
        return (f"Guest room categories: {rooms}. Event venues (largest to smallest): {hall_names}. "
                f"Gala dinner menus: {dinners}. Bar packages: {bars}. AV available: projector, PA, LED wall.")

    def _suggest(self, facts: dict, wfacts: dict, event: str,
                 missing: list[str]) -> tuple[list[str], list[str]]:
        """Fill open pricing-affecting fields with deterministic best-fit proposals.
        Mutates wfacts + missing; returns (assumption_lines, cross_sell_questions)."""
        cfg = self.cfg
        L = lambda t: cfg.LABELS.get(t, t)
        suggestions: list[str] = []

        # venue: needed but not chosen (or client asked for options) -> recommend best fit
        if facts.get("needs_conference") and not facts.get("which_hall"):
            layout = facts.get("layout") or cfg.EVENT_TYPE_LAYOUT.get(event, "theatre")
            pax = int(facts.get("pax") or facts.get("guests") or facts.get("num_rooms") or 0)
            needs = ({"projector"} if facts.get("needs_av") else set()) | (
                {"video_conf"} if facts.get("needs_video_conf") else set())
            pick = suggest.best_hall(cfg, pax, layout, needs)
            if pick.recommend:
                wfacts["which_hall"] = pick.recommend
                if "which_hall" in missing:
                    missing.remove("which_hall")
                alt = f" ({L(pick.upgrade)} also available for a larger setup)" if pick.upgrade else ""
                suggestions.append(f"Suggested venue: {L(pick.recommend)}{alt}")

        # cross-sell: a gala dinner was requested but no menu chosen -> propose a tier
        if facts.get("conference_dinner") and not facts.get("dinner_package"):
            wfacts["dinner_package"] = cfg.DEFAULT_DINNER
            suggestions.append(f"Gala dinner quoted at {L(cfg.DEFAULT_DINNER)} "
                               f"(Silver / Platinum also available)")

        # cross-sell: offer a bar package alongside the gala dinner (still optional)
        cross_sell: list[str] = []
        if wfacts.get("dinner_package") and not wfacts.get("drinks_package"):
            cross_sell.append(_QTXT["drinks_package"])
        return suggestions, cross_sell

    def run_pipeline(self, facts: dict, adjustments: list[dict] | None = None) -> dict:
        """Deterministic core (steps 3-8): normalize -> readiness -> suggest -> quote ->
        manager adjustments -> displacement -> availability. Pure over config + PMS reads; no AI,
        no writes, no send. Shared by the live agent (handle_inbound) and the pipeline inspector."""
        facts = _normalize(self.cfg, facts)
        ev = rules.evaluate(facts, self.cfg.INTAKE_FIELDS)
        wfacts = dict(facts)
        for fid, val in ev.defaults:
            wfacts.setdefault(fid, val)
        event = facts.get("event_type") or ("conference" if facts.get("needs_conference") else "event")
        missing = list(ev.missing_required)
        suggestions, cross_sell = self._suggest(facts, wfacts, event, missing)
        can_quote = (not missing) and all(facts.get(k) for k in ("num_rooms", "checkin", "nights"))
        q = disp = avail = None
        warnings: list[str] = []
        if can_quote:
            req = _build_request(wfacts)
            base = quote(self.cfg, req)
            q = apply_adjustments(self.cfg, base, adjustments or [])
            disp = displacement.analyze(self.cfg, q.subtotal_pretax, req.num_rooms, req.checkin, req.nights)
            warnings = self._discount_warnings(base, q, disp)
            alloc = req.room_alloc or ((req.room_type, req.num_rooms),)
            avail = self.pms.check_alloc(alloc, req.checkin, req.nights)
        return {"facts": facts, "wfacts": wfacts, "event": event, "ev": ev, "missing": missing,
                "suggestions": suggestions, "cross_sell": cross_sell, "can_quote": can_quote,
                "quote": q, "displacement": disp, "availability": avail, "warnings": warnings}

    @staticmethod
    def _manager_notes(p: dict, discount_req: bool) -> list[str]:
        """Manager-facing flags for a priced draft; never sent to the client."""
        avail, disp = p["availability"], p["displacement"]
        mgr = (["Rooms confirmed available for the requested dates."] if avail.available else
               [f"Inventory short for {', '.join(avail.shortfall_nights)} - confirm before sending."])
        if discount_req:
            mgr.append("Client requested a discount - apply one with an instruction before sending.")
        mgr.append(f"Displacement {disp.verdict}: displacement revenue ${disp.displacement_revenue:,.0f} "
                   f"({disp.uplift_pct * 100:+.1f}%) on these dates; economic floor ${disp.economic_floor:,.0f}.")
        if disp.estimated_dates:
            mgr.append(f"Forecast estimated (outside table) for {', '.join(disp.estimated_dates)}.")
        return mgr + (p.get("warnings") or [])

    def _discount_warnings(self, base, q, disp) -> list[str]:
        """Manager adjustments are applied as asked; flag when they pass the policy limits."""
        out = []
        cut = round(base.subtotal_pretax - q.subtotal_pretax, 2)
        limit = self.cfg.DISCOUNT_POLICY["max_discount_pct"]
        if cut > limit * base.subtotal_pretax:
            out.append(f"Adjustments reduce the pre-tax total by ${cut:,.2f} "
                       f"({cut / base.subtotal_pretax:.1%}), above the {limit:.0%} discount limit.")
        if q.subtotal_pretax < disp.economic_floor:
            out.append(f"Pre-tax total ${q.subtotal_pretax:,.2f} is below the economic floor "
                       f"${disp.economic_floor:,.2f}.")
        return out

    def _finalize(self, thread_id: str, from_addr: str, subject: str, company: str, p: dict,
                  confirms: list, discount_req: bool, state, audit_extra=None,
                  client_message: str = "", catalog: str = "", history: str = "",
                  channel: str = "email", instruction: str = "") -> dict:
        """Steps 9-10: compose the draft from a pipeline result, persist enquiry + draft, audit."""
        facts, event = p["facts"], p["event"]
        L = lambda t: self.cfg.LABELS.get(t, t)
        patch = {"facts": facts, "pending_confirms": confirms}
        orig_subject = (state or {}).get("subject") or base_subject(subject)
        draft = {"thread_id": thread_id, "to": from_addr}
        contact = p["facts"].get("contact_name")  # greet the person who wrote, not the company
        to_whom = f"{contact} at {company}" if contact and company != "your team" else (contact or company)
        if p["can_quote"]:
            q, disp, avail = p["quote"], p["displacement"], p["availability"]
            open_q = p["cross_sell"] + confirms
            assumptions = p["suggestions"] + [f"{L(k)}: {_fmt(L, v)}" for k, v in p["ev"].defaults]
            # Discount is a human decision (the negotiation dial), never auto-applied.
            instr = ("The client asked about a discount. Warmly acknowledge that we'll gladly review "
                     "the best possible rate for a group of this size and follow up, but do NOT quote "
                     "or promise any figure or percentage.") if discount_req else ""
            instr = " ".join(x for x in (instr, instruction) if x)
            body_out, html_out = compose.build_proposal(to_whom, event, q, open_q, assumptions,
                                                        instruction=instr, history=history)
            status = "QUOTED_FINAL" if not p["cross_sell"] else "QUOTED_ROUGH"
            mgr = self._manager_notes(p, discount_req)
            if mgr:
                draft["manager_note"] = " ".join(mgr)
            patch |= {"status": status, "quote": _quote_json(q),
                      "displacement": dataclasses.asdict(disp)}
            draft |= {"status": status,
                      "subject": reply_subject(orig_subject),
                      "body": body_out, "html": html_out, "quote": _quote_json(q),
                      "displacement": dataclasses.asdict(disp),
                      "availability": dataclasses.asdict(avail)}
        else:
            needed = [_QTXT.get(x, x) for x in p["missing"]] + confirms
            if client_message:  # conversational reply: answer the client's question, then ask
                body_out, html_out = compose.compose_reply(to_whom, event, client_message, catalog,
                                                           needed, history=history,
                                                           instruction=instruction)
            else:
                body_out, html_out = compose.compose_clarifier(to_whom, event, needed)
            patch |= {"status": "COLLECTING"}
            draft |= {"status": "COLLECTING", "subject": reply_subject(orig_subject),
                      "body": body_out, "html": html_out}
        patch["draft"] = {"subject": draft["subject"], "body": draft["body"],
                          "html": draft.get("html"), "to": draft["to"],
                          "manager_note": draft.get("manager_note")}
        create = {"hotel_id": self.hotel_id, "client_email": from_addr, "company": company,
                  "subject": orig_subject, "channel": channel}
        if state:
            self.db.update("gs_enquiries", patch, thread_id=thread_id)
        else:
            self.db.insert("gs_enquiries", [{"thread_id": thread_id, **create, **patch}])
        self.db.insert("gs_audit", [{"thread_id": thread_id, "event": "turn",
                       "payload": {"status": draft["status"], "discount_requested": discount_req,
                                   **(audit_extra or {})}}])
        return draft

    def handle_inbound(self, thread_id: str, from_addr: str, subject: str, body: str,
                       to_addr: str | None = None, cc: list[str] | tuple = (),
                       message_id: str | None = None, in_reply_to: str | None = None,
                       references: list[str] | tuple = (), sent_at: str | None = None) -> dict:
        """One inbound email on a thread: store it with its threading headers, update facts,
        redraft the reply."""
        state = self._load(thread_id)
        facts = dict(state["facts"]) if state else {}
        history = transcript(self.db.select("gs_emails", thread_id=thread_id, order="created_at.asc"))
        new_text = strip_quoted(body) or body
        now = sent_at or datetime.now(timezone.utc).isoformat()
        self.db.insert("gs_emails", [{"thread_id": thread_id, "direction": "inbound",
                       "from_addr": from_addr, "to_addr": to_addr, "cc_addrs": list(cc),
                       "subject": subject, "body": body, "sent_at": now,
                       "message_id": message_id, "in_reply_to": in_reply_to,
                       "refs": list(references)}])
        extracted = extract_facts(new_text, prior_facts=facts or None, history=history)
        confirms = extracted.pop("needs_confirmation", [])
        discount_req = bool(extracted.pop("discount_requested", False))
        facts.update(extracted)
        p = self.run_pipeline(facts, (state or {}).get("overrides") or [])
        company = p["facts"].get("company") or (state or {}).get("company") or "your team"
        return self._finalize(thread_id, from_addr, subject, company, p, confirms, discount_req,
                              state, audit_extra={"extracted": extracted},
                              client_message=new_text, catalog=self._catalog(), history=history)

    def refine(self, thread_id: str, instruction: str) -> dict:
        """Correction agent: apply the manager's instruction to the CURRENT draft (manual edits
        included). The Edit Interpreter turns it into deal changes, quote adjustments and question
        changes; the engines re-price; the Email Corrector edits only what was asked while code
        re-inserts the price table. Returns the draft + what was applied."""
        state = self._load(thread_id)
        draft = state.get("draft") or {}
        if not draft.get("body"):
            raise ValueError("no draft to refine")
        old_q = quote_from_json(state["quote"]) if state.get("quote") else None
        open_qs = state.get("pending_confirms") or []
        before = state.get("overrides") or []
        edit = interpret_edit(
            dict(state["facts"]), instruction, open_qs, email=draft["body"],
            quote_lines=[{"key": line_key(l), "label": l.label, "amount": l.amount}
                         for l in (old_q.lines if old_q else ())],
            adjustments=before)
        facts = {**state["facts"], **edit["set"]}
        for k in edit["remove"]:
            facts.pop(k, None)
        kept = [] if edit["clear_adjustments"] else [a for i, a in enumerate(before)
                                                      if i not in edit["remove_adjustments"]]
        adjs = kept + edit["adjustments"]
        errors = []
        try:
            p = self.run_pipeline(facts, adjs)
        except ValueError as exc:  # an adjustment named a line the quote no longer has
            errors.append(f"Not applied: {exc}.")
            adjs = list(before)
            p = self.run_pipeline(facts, adjs)
        questions = ([x for x in open_qs if x not in edit["drop_questions"]]
                     + [x for x in edit["add_questions"] if x not in open_qs])
        q, disp = p["quote"], p["displacement"]
        body_now = correct.tokenize(draft["body"], old_q)
        text = correct.correct_email(body_now, instruction, _describe_changes(edit, q, old_q),
                                     has_quote=q is not None)
        plain, html = correct.render(text, q)
        flags = correct.unknown_amounts(text, q, body_now)
        notes = (self._manager_notes(p, False) if q else []) + errors
        if flags:
            notes.append("Check: " + ", ".join(correct.money(f) for f in flags) + " in the text is not in the quote.")
        status = ("QUOTED_FINAL" if not p["cross_sell"] else "QUOTED_ROUGH") if q else "COLLECTING"
        new_draft = {"subject": draft.get("subject") or reply_subject(state.get("subject")),
                     "body": plain, "html": html, "to": draft.get("to") or state.get("client_email"),
                     "manager_note": " ".join(notes) or None,
                     "manually_edited": draft.get("manually_edited", False)}
        self.db.update("gs_enquiries", {
            "facts": p["facts"], "overrides": adjs, "pending_confirms": questions, "status": status,
            "quote": _quote_json(q) if q else None,
            "displacement": dataclasses.asdict(disp) if disp else None, "draft": new_draft},
            thread_id=thread_id)
        self.db.insert("gs_audit", [{"thread_id": thread_id, "event": "refine",
                       "payload": {"refine": instruction, "edit": edit, "flags": flags, "errors": errors}}])
        return new_draft | {"edit": edit, "flags": flags, "warnings": p["warnings"] + errors}

    def _request(self, facts: dict) -> QuoteRequest:
        f = _normalize(self.cfg, facts)
        w = dict(f)
        for k, v in rules.evaluate(f, self.cfg.INTAKE_FIELDS).defaults:
            w.setdefault(k, v)
        return _build_request(w)

    def insight(self, thread_id: str) -> dict:
        """Internal per-night view for the manager: forecast occupancy + transient ADR, rooms
        available per type vs requested, and the group's room rate vs ADR. Never sent."""
        e = self._load(thread_id)
        if not e or not e.get("quote") or not e.get("displacement"):
            return {"ready": False}
        req, disp, cfg = self._request(e["facts"]), e["displacement"], self.cfg
        base = quote(cfg, req)
        now = quote_from_json(e["quote"])
        rooms = lambda q: sum(l.amount for l in q.lines if line_key(l) == "rooms")
        factor = rooms(now) / rooms(base) if rooms(base) else 1.0
        alloc = req.room_alloc or ((req.room_type, req.num_rooms),)
        main = alloc[0][0]
        vol = _volume_pct(cfg, req.num_rooms, req.nights)
        avail = self.pms.room_availability(req.checkin, req.nights)
        nights = []
        for n in disp["by_night"]:
            d = date.fromisoformat(n["date"])
            rate = round(_room_rate(cfg, cfg.RATE_CARDS[main][req.occupancy], d, vol)[0] * factor, 2)
            nights.append({**n, "weekday": d.strftime("%a"), "available": avail.get(n["date"], {}),
                           "group_rate": rate, "rate_vs_adr": round(rate / n["transient_adr"] - 1, 4)})
        return {"ready": True, "room_types": sorted(cfg.RATE_CARDS), "requested": dict(alloc),
                "group_room_type": main, "summary": {k: disp[k] for k in (
                    "displacement_revenue", "uplift_pct", "verdict", "economic_floor", "revenue_without",
                    "revenue_with", "displaced_revenue", "group_revenue")}, "nights": nights}

    def recalculate(self, thread_id: str) -> dict:
        """Apply the prices typed into a hand-edited draft (as quote adjustments), re-price,
        re-render the table so text and PDF match, and refresh displacement + insight."""
        e = self._load(thread_id)
        draft = e.get("draft") or {}
        old_q = quote_from_json(e["quote"]) if e.get("quote") else None
        adjs, applied = list(e.get("overrides") or []), []
        if old_q and draft.get("body"):
            adjs, applied = recalc.edits_to_adjustments(draft["body"], old_q, adjs, line_key)
        p = self.run_pipeline(e["facts"], adjs)
        q, disp = p["quote"], p["displacement"]
        patch = {"overrides": adjs, "quote": _quote_json(q) if q else None,
                 "displacement": dataclasses.asdict(disp) if disp else None}
        if q and draft.get("body"):
            plain, html = correct.render(correct.replace_table(draft["body"]), q)
            patch["draft"] = {**draft, "body": plain, "html": html,
                              "manager_note": " ".join(self._manager_notes(p, False)) or None}
        self.db.update("gs_enquiries", patch, thread_id=thread_id)
        self.db.insert("gs_audit", [{"thread_id": thread_id, "event": "recalculate",
                       "payload": {"applied": applied, "adjustments": adjs}}])
        return {"applied": applied, "warnings": p["warnings"], "insight": self.insight(thread_id)}

    def _latest_plan(self, deal_id: str) -> dict | None:
        rows = self.db.select("gs_plans", deal_id=deal_id, order="version.desc", limit=1)
        return rows[0] if rows else None

    def chat_turn(self, deal_id: str, message: str) -> dict:
        """Plan-centric turn: the Planner updates the versioned plan from the message; facts are
        read from the plan; the deployer/pipeline builds a quote when the plan has the minimum."""
        state = self._load(deal_id)
        prior = self._latest_plan(deal_id)
        prior_fields = (prior or {}).get("fields") or (state or {}).get("facts") or {}
        version = ((prior or {}).get("version") or 0) + 1
        now = datetime.now(timezone.utc).isoformat()
        self.db.insert("gs_emails", [{"thread_id": deal_id, "direction": "inbound",
                       "from_addr": deal_id, "subject": "chat", "body": message, "sent_at": now}])

        trace: list[dict] = []
        ts = time.perf_counter()
        plan = planner.update_plan(prior_fields, message)
        trace.append({"step": "Planner (LLM)", "kind": "llm", "ms": round((time.perf_counter() - ts) * 1000),
                      "detail": f"{len(plan['fields'])} fields captured; {len(plan['open_items'])} open item(s)"})
        facts = _normalize(self.cfg, plan["fields"])
        md = planner.render_plan_md({**plan, "fields": facts}, version)

        ts = time.perf_counter()
        p = self.run_pipeline(facts)  # deployer readiness + quote when min fields present
        trace.append({"step": "Deployer readiness", "kind": "tool", "ms": round((time.perf_counter() - ts) * 1000),
                      "detail": "ready to quote" if p["can_quote"] else ("missing: " + ", ".join(p["missing"]) if p["missing"] else "collecting")})
        for s in p["suggestions"]:
            trace.append({"step": "Suggest / cross-sell", "kind": "code", "ms": 0, "detail": s})
        if p["can_quote"]:
            trace.append({"step": "Pricing engine", "kind": "code", "ms": 0, "detail": f"total ${p['quote'].total:,.0f}"})
            if p["displacement"]:
                trace.append({"step": "Displacement", "kind": "code", "ms": 0,
                              "detail": f"{p['displacement'].verdict} ({p['displacement'].uplift_pct * 100:+.1f}% uplift)"})
            if p["availability"]:
                a = p["availability"]
                trace.append({"step": "Availability (PMS)", "kind": "tool", "ms": 0,
                              "detail": "available" if a.available else "short: " + ", ".join(a.shortfall_nights)})

        company = facts.get("company") or (state or {}).get("company") or "your team"
        ts = time.perf_counter()
        draft = self._finalize(deal_id, deal_id, "chat", company, p, plan["open_items"],
                               plan["discount_requested"], state, audit_extra={"plan_version": version},
                               client_message=message, catalog=self._catalog(), channel="chat")
        trace.append({"step": f"Compose {'proposal' if p['can_quote'] else 'reply'} (LLM)", "kind": "llm",
                      "ms": round((time.perf_counter() - ts) * 1000), "detail": draft["status"]})

        self.db.insert("gs_plans", [{"deal_id": deal_id, "version": version, "fields": facts,
                       "assumptions": plan["assumptions"], "open_items": plan["open_items"],
                       "narrative": plan["narrative"], "plan_md": md, "trace": trace}])
        draft["plan_version"] = version
        draft["plan_md"] = md
        draft["trace"] = trace
        return draft

    def revert_plan(self, deal_id: str, version: int) -> int:
        """Go back to a previous plan: clone that version into a new latest version and
        recompute the deal's facts/quote from it (no new client reply)."""
        rows = self.db.select("gs_plans", deal_id=deal_id, version=version)
        if not rows:
            raise ValueError("plan version not found")
        src = rows[0]
        latest = self._latest_plan(deal_id)
        new_v = ((latest or {}).get("version") or 0) + 1
        fields = src.get("fields") or {}
        plan = {"fields": fields, "assumptions": src.get("assumptions") or [],
                "open_items": src.get("open_items") or [],
                "narrative": (src.get("narrative") or "") + f" (reverted from v{version})"}
        md = planner.render_plan_md(plan, new_v)
        self.db.insert("gs_plans", [{"deal_id": deal_id, "version": new_v, "fields": fields,
                       "assumptions": plan["assumptions"], "open_items": plan["open_items"],
                       "narrative": plan["narrative"], "plan_md": md}])
        p = self.run_pipeline(_normalize(self.cfg, fields))
        patch = {"facts": p["facts"]}
        if p["can_quote"]:
            patch |= {"status": "QUOTED_ROUGH", "quote": _quote_json(p["quote"]),
                      "displacement": dataclasses.asdict(p["displacement"])}
        else:
            patch |= {"status": "COLLECTING", "quote": None, "displacement": None}
        if self._load(deal_id):
            self.db.update("gs_enquiries", patch, thread_id=deal_id)
        self.db.insert("gs_audit", [{"thread_id": deal_id, "event": "plan_revert",
                       "payload": {"reverted_from": version, "new_version": new_v}}])
        return new_v

    def apply_facts(self, thread_id: str, facts: dict) -> dict:
        """Inspector 'commit': re-run the pipeline on manager-edited facts and regenerate the
        draft (persisted). No new inbound email, no AI extraction - facts are the source."""
        state = self._load(thread_id)
        to = (state or {}).get("client_email") or thread_id
        company = facts.get("company") or (state or {}).get("company") or "your team"
        subject = ((state or {}).get("draft") or {}).get("subject") or "Re: your enquiry"
        confirms = (state or {}).get("pending_confirms") or []
        p = self.run_pipeline(facts, (state or {}).get("overrides") or [])
        return self._finalize(thread_id, to, subject, company, p, confirms, discount_req=False,
                              state=state, audit_extra={"edited": True})
