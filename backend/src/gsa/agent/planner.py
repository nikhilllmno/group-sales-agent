"""Planner — maintains the versioned booking PLAN (the single source of truth, shaped like the
intake form). Every turn: (prior plan + new client message) -> the UPDATED complete plan. Facts
are read from the plan downstream; the deployer gates on it. Forced-tool output, so the model
returns typed fields only (never prose in the fields, never a price).
"""
from __future__ import annotations

import json

from gsa.agent.extract import _EXTRACT_PROPS, _c, _resolve
from gsa.agent import registry
from gsa.agent.registry import effective

# The plan is the intake-form fields (reused from extraction) + assumptions/open/narrative.
_PLAN_TOOL = {
    "name": "write_plan",
    "description": ("Emit the COMPLETE updated booking plan (not a delta): the current value of "
                    "every field known so far, assumptions for anything unspecified, open items "
                    "still needed, and a one-line narrative. Carry forward prior values unless the "
                    "new message changes them. Ranges -> lower bound + an open item. Never invent "
                    "prices or numbers not stated."),
    "input_schema": {
        "type": "object",
        "properties": {
            **_EXTRACT_PROPS,
            "assumptions": {"type": "array", "items": {"type": "string"},
                            "description": "assumptions made for unspecified fields, e.g. "
                                           "'conference room: none assumed'"},
            "open_items": {"type": "array", "items": {"type": "string"},
                           "description": "short client-facing questions for what is still needed/ambiguous"},
            "narrative": {"type": "string", "description": "one-line summary of what the guest wants"},
            "discount_requested": {"type": "boolean"},
        },
    },
}


def update_plan(prior_fields: dict | None, message: str) -> dict:
    """Return the full updated plan: {fields, assumptions, open_items, narrative, discount_requested}."""
    prior = json.dumps(prior_fields) if prior_fields else "{}"
    cfg = effective("planner")
    msg = _c().messages.create(
        model=_resolve(cfg["model"]), max_tokens=1500,
        system=cfg["system_prompt"],
        tools=[registry.tool("write_plan")], tool_choice={"type": "tool", "name": "write_plan"},
        messages=[{"role": "user",
                   "content": f"PRIOR plan (fields):\n{prior}\n\nClient's new message:\n{message}"}],
    )
    for block in msg.content:
        if block.type == "tool_use":
            d = {k: v for k, v in block.input.items() if v not in (None, "", [])}
            return {
                "assumptions": d.pop("assumptions", []),
                "open_items": d.pop("open_items", []),
                "narrative": d.pop("narrative", ""),
                "discount_requested": bool(d.pop("discount_requested", False)),
                "fields": d,  # everything else = the intake-form values
            }
    return {"fields": prior_fields or {}, "assumptions": [], "open_items": [], "narrative": "", "discount_requested": False}


def render_plan_md(plan: dict, version: int) -> str:
    """Deterministic markdown rendering of the plan (plan_vN.md)."""
    f = plan.get("fields", {})
    lines = [f"# Booking plan v{version}", ""]
    if plan.get("narrative"):
        lines += [f"_{plan['narrative']}_", ""]
    lines.append("## Requirements")
    for k, v in f.items():
        lines.append(f"- **{k}**: {v if not isinstance(v, (dict, list)) else json.dumps(v)}")
    if not f:
        lines.append("- _(nothing captured yet)_")
    if plan.get("assumptions"):
        lines += ["", "## Assumptions"] + [f"- {a}" for a in plan["assumptions"]]
    if plan.get("open_items"):
        lines += ["", "## Still needed"] + [f"- {o}" for o in plan["open_items"]]
    if plan.get("discount_requested"):
        lines += ["", "> Client asked about a discount."]
    return "\n".join(lines)
