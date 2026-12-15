"""Rule engine — intake readiness. Deterministic: facts + field schema -> what's
missing, what defaults apply, what to ask next, and whether we can quote.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Readiness:
    missing_required: list[str]
    defaults: list[tuple[str, object]]   # (field, default_value) to apply + flag
    next_questions: list[str]            # required first, then optional/cross-sell
    can_rough_quote: bool
    can_final_quote: bool


def _active(field: dict, facts: dict) -> bool:
    for dep, expected in field.get("depends_on", []):
        val = facts.get(dep)
        if expected == "SET":
            if val is None:
                return False
        elif val != expected:
            return False
    return True


def _known(fid: str, facts: dict) -> bool:
    return facts.get(fid) is not None


def evaluate(facts: dict, fields: list[dict]) -> Readiness:
    missing, defaults, optional_open = [], [], []
    for f in fields:
        if not _active(f, facts) or _known(f["id"], facts):
            continue
        kind = f["policy"][0]
        if kind == "MUST_ASK":
            missing.append(f["id"])
        elif kind == "DEFAULT":
            defaults.append((f["id"], f["policy"][1]))
        else:  # OPTIONAL
            optional_open.append(f["id"])

    can_rough = not missing
    # final = rough AND no active pricing-affecting field left open (defaults don't block)
    unresolved = [f["id"] for f in fields
                  if _active(f, facts) and f.get("affects_pricing")
                  and not _known(f["id"], facts) and f["policy"][0] == "OPTIONAL"]
    can_final = can_rough and not unresolved
    return Readiness(missing, defaults, missing + optional_open, can_rough, can_final)
