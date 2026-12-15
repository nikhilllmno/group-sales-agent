"""Bounded AI call: pull structured facts from an enquiry email. Forced-tool output,
so the model can only return typed fields — never prose, never a number it invents
downstream. Low-confidence / ambiguous values go to needs_confirmation, not facts.
"""
from __future__ import annotations

from anthropic import Anthropic

from gsa.settings import env, require

_MODEL_ALIASES = {
    "sonnet": "claude-sonnet-5", "opus": "claude-opus-4-8",
    "haiku": "claude-haiku-4-5-20251001", "fable": "claude-fable-5",
}
_client: Anthropic | None = None


def _resolve(m: str) -> str:
    return _MODEL_ALIASES.get(m, m)


def _model() -> str:
    return _resolve(env("MODEL", "sonnet"))


def _c() -> Anthropic:
    global _client
    if _client is None:
        _client = Anthropic(api_key=require("ANTHROPIC_API_KEY"))
    return _client


_TOOL = {
    "name": "record_facts",
    "description": ("Record ONLY facts explicitly stated in the enquiry. Never infer "
                    "room count from guest count. If something is ambiguous (e.g. '250' "
                    "could be guests or rooms, or dates imply a different night count), "
                    "add it to needs_confirmation instead of guessing. "
                    "If a count is given as a RANGE (e.g. '200-220 rooms', '200-250 guests'), "
                    "record the field as the LOWER bound (the guaranteed block) - never leave it "
                    "blank - AND add a short needs_confirmation to firm up the exact number."),
    "input_schema": {
        "type": "object",
        "properties": {
            "guests": {"type": "integer", "description": "guest count; for a range use the lower bound"},
            "num_rooms": {"type": "integer", "description": "number of guest rooms; for a range "
                          "like '200-220' record the lower bound (200) and confirm the exact count"},
            "nights": {"type": "integer"},
            "checkin": {"type": "string", "description": "ISO YYYY-MM-DD if a start date is stated"},
            "occupancy": {"type": "string", "enum": ["single", "double", "twin"]},
            "room_type": {"type": "string", "description": "single category only (Deluxe/Club/Suite); "
                          "if several categories with counts are given, use room_mix instead"},
            "room_mix": {
                "type": "array",
                "description": "used when multiple room categories with counts are given, "
                               "e.g. '60 deluxe and 10 suites'",
                "items": {"type": "object", "properties": {
                    "room_type": {"type": "string", "description": "Deluxe, Club, or Suite only. "
                                  "Never an occupancy word (single/double/twin goes in occupancy); "
                                  "omit it when the client gave no category for that block"},
                    "count": {"type": "integer"}}},
            },
            "needs_conference": {"type": "boolean", "description": "true if any event or meeting space "
                                 "is needed: conference, meeting, launch, reception, gala, wedding, ..."},
            "event_type": {"type": "string", "description": "conference, gala, training, board, wedding, ..."},
            "conference_dinner": {"type": "boolean"},
            "dinner_package": {"type": "string"},
            "drinks_package": {"type": "string"},
            "which_hall": {"type": "string"},
            "layout": {"type": "string", "enum": ["theatre", "classroom", "ushape", "banquet", "reception"],
                       "description": "seating layout if the client states one (U-shape/boardroom style -> ushape)"},
            "needs_video_conf": {"type": "boolean", "description": "true if video conferencing is requested"},
            "lunch_guests": {"type": "integer", "description": "guests for a working lunch, if requested"},
            "lunch_days": {"type": "integer", "description": "number of days lunch is needed"},
            "event_days": {"type": "integer", "description": "number of days the meeting / event "
                           "space is needed, e.g. 'full day on March 16 and 17' -> 2"},
            "needs_av": {"type": "boolean", "description": "true if projector / mics / AV mentioned"},
            "pax": {"type": "integer", "description": "attendees for the conference session"},
            "dinner_guests": {"type": "integer", "description": "guests for the gala dinner "
                              "specifically (may exceed room guests). For 'gala dinner for 200' -> 200. "
                              "Do NOT overwrite a previously stated total with a later 'additional N'."},
            "budget": {"type": "number"},
            "company": {"type": "string"},
            "contact_name": {"type": "string"},
            "discount_requested": {"type": "boolean", "description": "true if the client asks for "
                                   "a discount / better rate / negotiation on price"},
            "needs_confirmation": {
                "type": "array", "items": {"type": "string"},
                "description": "ambiguous FACTS to confirm, each a SHORT (max ~12 words) "
                               "client-facing question. No internal notes or instructions to staff, "
                               "and NOT pricing/discount negotiation (use discount_requested for that).",
            },
        },
    },
}

# The intake-form field properties (reused by the Planner). Excludes the extraction-only
# meta fields (needs_confirmation, discount_requested) which the planner defines itself.
_EXTRACT_PROPS = {k: v for k, v in _TOOL["input_schema"]["properties"].items()
                  if k not in ("needs_confirmation", "discount_requested")}


def extract_facts(email_body: str, prior_facts: dict | None = None, history: str = "") -> dict:
    """Pull structured facts from one email. prior_facts (facts already known from earlier
    in the thread) are given as context so the model reconciles deltas - e.g. a later
    'additional 70 guests' becomes the running total, not a replacement."""
    import json
    context = (f"Earlier messages in this email thread (oldest first, context only - extract "
               f"from the NEW email):\n{history}\n\n") if history else ""
    if prior_facts:
        context += ("Facts already known from earlier in this thread (JSON):\n"
                   f"{json.dumps(prior_facts)}\n\n"
                   "Reconcile the new email with these. Prefer explicitly stated totals and do "
                   "NOT recompute a number already known: if a total is known (e.g. gala dinner "
                   "guests), a later 'additional N' usually clarifies composition, not a new total "
                   "- leave that field out (keep the known value) and add a short needs_confirmation "
                   "to confirm the total. Only change a known number when the email states a new "
                   "explicit value. Return only fields the new email states or that you are updating.\n\n")
    from gsa.agent import registry  # deferred: registry references this module's _TOOL
    cfg = registry.effective("fact_extractor")
    msg = _c().messages.create(
        model=_resolve(cfg["model"]), max_tokens=1024,
        system=cfg["system_prompt"],
        tools=[registry.tool("record_facts")], tool_choice={"type": "tool", "name": "record_facts"},
        messages=[{"role": "user",
                   "content": f"{context}Extract facts from this hotel group-sales enquiry:\n\n{email_body}"}],
    )
    for block in msg.content:
        if block.type == "tool_use":
            return {k: v for k, v in block.input.items() if v not in (None, "", [])}
    return {}


_EDIT_TOOL = {
    "name": "apply_edit",
    "description": ("Split a sales manager's instruction about a draft into (a) changes to the deal "
                    "facts and (b) wording changes. Only include facts the instruction changes."),
    "input_schema": {
        "type": "object",
        "properties": {
            "set": {"type": "object", "properties": _EXTRACT_PROPS,
                    "description": "facts to set or change, e.g. needs_av false to drop AV, "
                                   "drinks_package to add a bar, num_rooms to resize the block"},
            "remove": {"type": "array", "items": {"type": "string", "enum": sorted(_EXTRACT_PROPS)},
                       "description": "optional items to drop entirely, e.g. drinks_package, dinner_package"},
            "add_questions": {"type": "array", "items": {"type": "string"},
                              "description": "short client-facing questions or cross-sell offers to add, "
                                             "e.g. 'Would you like breakfast on arrival?'"},
            "clear_adjustments": {"type": "boolean",
                                  "description": "true to remove all earlier manager adjustments"},
            "remove_adjustments": {"type": "array", "items": {"type": "integer"},
                                   "description": "numbers (from the list) of earlier adjustments to undo, "
                                                  "e.g. removing a custom item or a discount"},
            "adjustments": {"type": "array", "description": "quote changes with the manager's own figures",
                            "items": {"type": "object", "required": ["kind"], "properties": {
                                "kind": {"type": "string", "enum": ["discount", "price", "custom"],
                                         "description": "discount (percent or amount off a line or the "
                                                        "total), price (new total for a line), custom "
                                                        "(an extra charged item)"},
                                "target": {"type": "string", "description": "line key from the list, or "
                                                                            "'total' (discounts only)"},
                                "percent": {"type": "number"},
                                "amount": {"type": "number", "description": "dollars"},
                                "label": {"type": "string", "description": "custom item name, or an "
                                                                           "optional discount label"}}}},
            "wording": {"type": "string", "description": "tone / content instruction for the email "
                        "prose only (e.g. 'warmer', 'mention parking'); empty if none"},
        },
        "required": ["set", "remove", "wording"],
    },
}


def interpret_edit(facts: dict, instruction: str, open_questions: list[str] | None = None,
                   email: str = "", quote_lines: list[dict] | None = None,
                   adjustments: list[dict] | None = None) -> dict:
    """Manager copilot instruction -> structured edits: {"set", "remove", "drop_questions",
    "add_questions", "adjustments", "clear_adjustments", "wording"}. The model sees the current
    email (what the client and PDF show) and the quote lines; it never prices anything itself:
    facts are re-priced by the engine and adjustments carry only the manager's own figures."""
    import json
    from gsa.agent import registry  # deferred: registry references this module's _TOOL
    open_questions = list(open_questions or [])
    quote_lines = list(quote_lines or [])
    keys = sorted({l["key"] for l in quote_lines}) + ["total"]
    base = registry.tool("apply_edit")   # code schema + console-edited prompts
    props = dict(base["input_schema"]["properties"])
    props["drop_questions"] = {"type": "array", "items": {"type": "string", "enum": open_questions or [""]},
                               "description": "open questions (verbatim from the list) that the "
                                              "instruction says to remove, or that it answers"}
    adj = props["adjustments"]
    props["adjustments"] = {**adj, "items": {**adj["items"], "properties": {
        **adj["items"]["properties"], "target": {"type": "string", "enum": keys}}}}
    tool = {**base, "input_schema": {**base["input_schema"], "properties": props}}
    cfg = registry.effective("edit_interpreter")
    msg = _c().messages.create(
        model=_resolve(cfg["model"]), max_tokens=1500,
        system=cfg["system_prompt"],
        tools=[tool], tool_choice={"type": "tool", "name": "apply_edit"},
        messages=[{"role": "user", "content": (
            f"Current deal facts (JSON):\n{json.dumps(facts)}\n\n"
            f"Quote lines (key, label, amount):\n{json.dumps(quote_lines)}\n\n"
            f"Earlier manager adjustments (number: adjustment):\n"
            f"{json.dumps(dict(enumerate(adjustments or [])))}\n\n"
            f"Open questions in the draft (JSON):\n{json.dumps(open_questions)}\n\n"
            f"Current email (the PDF carries the same cover note and quote):\n<<<\n{email}\n>>>\n\n"
            f"Manager instruction: {instruction}")}],
    )
    for block in msg.content:
        if block.type == "tool_use":
            out = block.input
            return {"set": {k: v for k, v in (out.get("set") or {}).items() if v not in (None, "")},
                    "remove": list(out.get("remove") or []),
                    "drop_questions": [q for q in out.get("drop_questions") or [] if q in open_questions],
                    "add_questions": [q for q in out.get("add_questions") or [] if q.strip()],
                    "adjustments": [a for a in out.get("adjustments") or [] if a.get("kind")],
                    "clear_adjustments": bool(out.get("clear_adjustments")),
                    "remove_adjustments": [i for i in out.get("remove_adjustments") or []
                                           if isinstance(i, int) and 0 <= i < len(adjustments or [])],
                    "wording": (out.get("wording") or "").strip().strip('"\'').strip()}
    return {"set": {}, "remove": [], "drop_questions": [], "add_questions": [], "adjustments": [],
            "clear_adjustments": False, "remove_adjustments": [], "wording": instruction}
