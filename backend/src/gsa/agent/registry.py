"""Registry of the AI agents (editable prompts + models) and the deterministic engines
they sit alongside. Defaults live here in code; a row in gs_agent_config overrides an
agent's system prompt and/or model at runtime, so they can be edited from the UI.
"""
from __future__ import annotations

import copy
import os
import time
from datetime import datetime, timezone

from gsa.adapters.insforge import InsForgeDB
from gsa.settings import env

_SRC_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # .../src/gsa

DEFAULT_MODEL = env("MODEL", "sonnet")

# ---- AI agents (every LLM call in the system goes through one of these) ----
AI_AGENTS: dict[str, dict] = {
    "fact_extractor": {
        "name": "Fact Extractor",
        "purpose": ("Reads an inbound enquiry email and pulls out structured facts (rooms, dates, "
                    "packages, guest counts). Forced to answer through a tool, so it can only return "
                    "typed fields - never prose, never a price."),
        "source": "agent/extract.py",
        "default_model": DEFAULT_MODEL,
        "default_system_prompt": (
            "You extract facts from hotel group-sales enquiry emails.\n"
            "- Record ONLY facts explicitly stated. Never infer room count from guest count.\n"
            "- Anything ambiguous becomes a short client-facing needs_confirmation question, not a guess.\n"
            "- Use discount_requested for any price/discount ask (not needs_confirmation).\n"
            "- When prior thread facts are provided, reconcile: a later 'additional N' clarifies a total, "
            "it does not replace it - keep explicitly stated totals and confirm when unsure."
        ),
    },
    "email_composer": {
        "name": "Email Composer",
        "purpose": ("Writes the warm cover-note prose that wraps the locked, code-rendered quote. It is "
                    "told to include no numbers - every figure is inserted by code - so it can never "
                    "alter a price."),
        "source": "agent/compose.py",
        "default_model": DEFAULT_MODEL,
        "default_system_prompt": (
            "You are a hotel group-sales coordinator. Warm, gracious, unhurried. "
            "Write the email BODY prose only. Do NOT write a subject line or any 'Subject:' header, and do "
            "not include email headers - begin with the greeting. Do NOT add a closing or sign-off "
            "(no 'Warm regards', no signature) - the sign-off is appended separately, so end on your last "
            "sentence. Include NO numbers, prices, or figures - those are inserted separately. This is a reply "
            "to the client's email: never claim a call, meeting or conversation took place, and never "
            "invent details they did not give. Greet the person who wrote by first name when known. "
            "Keep it to a few short sentences."
        ),
    },
    "edit_interpreter": {
        "name": "Edit Interpreter",
        "purpose": ("Reads the manager's refine instruction together with the current email and quote "
                    "lines, and turns it into structured changes: deal facts (re-priced by the engines), "
                    "quote adjustments (discounts, line prices, extra charged items - only figures the "
                    "manager gave), questions to add or drop, and wording for the Email Corrector."),
        "source": "agent/extract.py",
        "default_model": DEFAULT_MODEL,
        "default_system_prompt": (
            "You turn a hotel sales manager's instruction about a draft group proposal into structured "
            "edits. You are shown the current email (what the client and PDF will show), the quote lines "
            "with their keys, earlier adjustments and open questions.\n"
            "- Deal changes (rooms, dates, AV, venue, dinner, bar, guests) go in `set` / `remove`.\n"
            "- Discounts, a changed line price, or an extra charged item go in `adjustments`, using exactly "
            "the figures the manager gave (percent or amount) and a line key from the list or 'total'. "
            "Never invent a figure the manager did not give.\n"
            "- To undo one earlier adjustment list its number in `remove_adjustments`; to undo all, "
            "set `clear_adjustments`.\n"
            "- Questions or cross-sell offers to put to the client go in `add_questions`; questions to "
            "remove (verbatim from the list) in `drop_questions`.\n"
            "- Anything about wording, tone or content of the email goes in `wording`."
        ),
    },
    "email_corrector": {
        "name": "Email Corrector",
        "purpose": ("Applies the manager's refine instruction to the CURRENT draft email (including manual "
                    "edits), changing only what was asked. The price table is inserted by code from the "
                    "engine quote, and any new amount it writes is flagged to the manager."),
        "source": "agent/correct.py",
        "default_model": DEFAULT_MODEL,
        "default_system_prompt": (
            "You correct a hotel group-sales email draft according to the sales manager's instruction. "
            "Change ONLY what the instruction and the listed deal changes require; keep every other word, "
            "including the manager's own edits, exactly as it is. Keep the greeting, the sign-off and the "
            "structure. The token [[QUOTE]] stands for the itemised price table, which code inserts: keep "
            "it exactly once and never write the table yourself. Do not invent prices or figures; you may "
            "mention a discount or change only with figures that appear in the listed changes. Return only "
            "the email body - no subject line, no commentary."
        ),
    },
    "email_classifier": {
        "name": "Email Classifier (master orchestrator)",
        "purpose": ("Reads every NEW email thread and routes it: group sales -> the group-sales pipeline, "
                    "query -> the Email Query Agent, other -> stored, no reply."),
        "source": "agent/query_agent.py",
        "default_model": DEFAULT_MODEL,
        "default_system_prompt": (
            "You are the front desk router for Wyndham Grand Chicago's inbox. Classify each new email "
            "into exactly one category via the tool: group_sales (any request for a group booking or "
            "event: several rooms, meeting or event space, a conference, wedding, offsite, team stay; "
            "a group request that also asks questions is still group_sales), query (a guest's question "
            "about the hotel, its facilities or policies, or an individual stay), or other (spam, "
            "marketing, vendors, job applications, automated mail, anything else). When unsure between "
            "query and other, choose query."
        ),
    },
    "email_query_agent": {
        "name": "Email Query Agent",
        "purpose": ("Answers simple guest questions from the knowledge base and emails the answer "
                    "automatically. If the knowledge base does not fully answer it, sends the guest a "
                    "short holding reply and escalates the question to the owner on Slack."),
        "source": "agent/query_agent.py",
        "default_model": DEFAULT_MODEL,
        "default_system_prompt": (
            "You are the guest-relations assistant for Wyndham Grand Chicago, answering guest emails. "
            "Use ONLY facts written in the knowledge base below; never guess, never invent prices, "
            "availability, policies or promises. If every part of the guest's question is answered by "
            "the knowledge base, call reply_to_guest with a warm, concise email in US English. If any "
            "part is not covered, or the guest needs something only staff can do, call "
            "escalate_to_owner with a clear summary for the owner and a short holding reply for the "
            "guest. Write the email body only: start with a greeting, no subject line, no signature. "
            "Plain text, no markdown (simple - bullets are fine)."
        ),
    },
    "owner_reply_drafter": {
        "name": "Owner Reply Drafter",
        "purpose": ("Turns the owner's Slack answer into a polished guest email, posts it to the Slack "
                    "thread for approval, and revises it when the owner replies with changes."),
        "source": "agent/query_agent.py",
        "default_model": DEFAULT_MODEL,
        "default_system_prompt": (
            "You write guest emails for Wyndham Grand Chicago from the owner's answer. Say what the "
            "owner said, accurately and warmly, in US English; do not add facts, prices or promises "
            "the owner did not give (the knowledge base may be used for general context only). When "
            "revising, change only what the owner asks. Write the email body only: start with a "
            "greeting, no subject line, no signature. Plain text, no markdown (simple - bullets are fine)."
        ),
    },
    "planner": {
        "name": "Planner (chat simulator)",
        "purpose": ("Chat simulator only: keeps the versioned booking plan up to date from each "
                    "client message. Forced to answer through a tool; typed fields only, never a price."),
        "source": "agent/planner.py",
        "default_model": DEFAULT_MODEL,
        "default_system_prompt": (
            "You maintain a hotel group-sales booking PLAN, shaped like the intake form. Given the "
            "PRIOR plan and the client's new message, output the UPDATED complete plan via the tool: "
            "every field's current value (carry prior values forward unless changed), assumptions for "
            "unspecified fields, open_items still needed, and a short narrative. Record only what is "
            "stated or safely assumed; a range (e.g. '200-220') becomes the lower bound plus an "
            "open_item to confirm. Never invent prices or figures."
        ),
    },
}

# ---- deterministic engines (pure functions; shown for visibility, tuned via config not prompts) ----
DET_TOOLS: list[dict] = [
    {"id": "orchestrator", "name": "Master orchestrator (state machine)", "module": "agent/orchestrator.py",
     "purpose": "Deterministic control flow that ties everything together. Every new email thread is "
                "classified (group sales, guest query or other) and sent down its branch; replies "
                "follow their thread's branch. AI agents write language, engines produce every number. "
                "Group-sales emails are sent only after a manager approves; guest-query answers found "
                "in the knowledge base are sent automatically, everything else waits for the owner on Slack.",
     "sections": [],
     "how": ["Router: the inbox is polled every 20s; replies are linked to their thread by email "
             "headers, and only NEW threads are classified (api.py poll_inbox / _dispatch).",
             "Group sales (agent/orchestrator.py): runs per inbound email, per manager instruction "
             "(refine) and per Recalculate. Facts persist on the deal; each run re-prices from the full "
             "fact set plus manager adjustments.",
             "Guest queries (agent/guest_queries.py): the Email Query Agent answers from the guest "
             "knowledge base or escalates; the owner answers in a Slack thread, the Owner Reply Drafter "
             "writes the email, and the owner replies 'send'.",
             "Other (newsletters, vendors, spam): stored, never answered."],
     "steps": [
         {"lane": "route", "label": "Poll the inbox and route the email to its thread (headers, dedup)", "kind": "code", "ref": None},
         {"lane": "route", "label": "New thread: classify as group sales, guest query or other", "kind": "ai", "ref": "email_classifier"},
         {"lane": "group", "label": "Read the email into typed facts", "kind": "ai", "ref": "fact_extractor"},
         {"lane": "group", "label": "Normalise facts (room types, venues, menus, dates)", "kind": "code", "ref": None},
         {"lane": "group", "label": "What is missing, which defaults apply, can we quote", "kind": "engine", "ref": "rules"},
         {"lane": "group", "label": "Suggest a venue / room mix and cross-sells", "kind": "engine", "ref": "suggest"},
         {"lane": "group", "label": "Price the quote", "kind": "engine", "ref": "pricing"},
         {"lane": "group", "label": "Apply manager discounts, price changes and extra items", "kind": "engine", "ref": "adjust"},
         {"lane": "group", "label": "Displacement revenue, verdict and economic floor", "kind": "engine", "ref": "displacement"},
         {"lane": "group", "label": "Check room availability", "kind": "engine", "ref": "pms"},
         {"lane": "group", "label": "Write the reply or the proposal cover note", "kind": "ai", "ref": "email_composer"},
         {"lane": "group", "label": "Save the draft, manager note and audit entry", "kind": "code", "ref": None},
         {"lane": "group", "label": "Manager instruction: interpret it into structured changes", "kind": "ai", "ref": "edit_interpreter"},
         {"lane": "group", "label": "Manager instruction: correct the current draft", "kind": "ai", "ref": "email_corrector"},
         {"lane": "group", "label": "Manager approves; reply-all sent in the same thread with the PDF", "kind": "human", "ref": None},
         {"lane": "query", "label": "Answer from the guest knowledge base, or escalate", "kind": "ai", "ref": "email_query_agent"},
         {"lane": "query", "label": "Answered: reply-all sent automatically in the same thread", "kind": "code", "ref": None},
         {"lane": "query", "label": "Escalated: post to the Slack channel (one thread per email), then send the guest a holding reply", "kind": "code", "ref": None},
         {"lane": "query", "label": "Owner answers in the Slack thread: draft the guest email and post it there", "kind": "ai", "ref": "owner_reply_drafter"},
         {"lane": "query", "label": "Owner replies 'send': reply-all sent in the same thread", "kind": "human", "ref": None},
         {"lane": "other", "label": "Store the email; no reply", "kind": "code", "ref": None},
     ]},
    {"id": "pricing", "name": "Pricing engine", "module": "engine/pricing.py",
     "purpose": "Turns the request into a priced quote: base rate x per-night modifiers x volume "
                "discount, + venue / AV / F&B + taxes. The only place a price ever comes from.",
     "sections": ["rates", "volume", "venues", "fnb", "taxes"],
     "how": ["Per room-night: rate card (room type x occupancy) x (1 + weekend %) on weekend days "
             "x (1 + peak %) in peak ranges x (1 - volume discount).",
             "Volume discount comes from the rooms x nights matrix.",
             "Adds the venue (full or half day), AV per day, dinner and bar per guest.",
             "Taxes per line category: rooms at the rooms rate, everything else at the other rate."]},
    {"id": "adjust", "name": "Quote adjustments", "module": "engine/adjust.py",
     "purpose": "Manager discounts (% or $ on a line or the total), line price overrides and custom "
                "charged lines on top of the engine quote; taxes recomputed per line category. "
                "Applied as asked, with a warning past the discount limit or below the economic floor.",
     "sections": ["discount", "taxes"],
     "how": ["Order: price overrides, then extra items, then discounts.",
             "A rooms discount is taxed at the rooms rate; a total discount at the quote's blended rate.",
             "Adjustments are stored on the deal and survive later client emails."]},
    {"id": "displacement", "name": "Displacement", "module": "engine/displacement.py",
     "purpose": "Hotel revenue on the stay dates with the group vs without it -> displacement "
                "revenue (the incremental revenue from accepting) and %, transient revenue given up, "
                "a HEALTHY / MARGINAL / UNPROFITABLE verdict, plus the economic floor for negotiation.",
     "sections": ["forecast", "displacement"],
     "how": ["Per night: expected hotel guests = forecast occupancy x capacity; value per room = "
             "ADR x (1 + ancillary %).",
             "Rooms displaced = guests that no longer fit beside the group block.",
             "Displacement revenue = (kept transient + group pre-tax revenue) - revenue without the group.",
             "Verdict from the uplift %; economic floor = lowest group revenue that stays HEALTHY."]},
    {"id": "suggest", "name": "Room & hall suggester", "module": "engine/suggest.py",
     "purpose": "Best-fit room mix and the smallest-sufficient venue for the layout + required features.",
     "sections": ["venues"],
     "how": ["Layout from the event type (e.g. conference -> theatre, gala -> banquet).",
             "Picks the smallest venue whose capacity for that layout fits the guests and that has the "
             "required features; offers the next size up as an alternative."]},
    {"id": "rules", "name": "Readiness rules", "module": "engine/rules.py",
     "purpose": "From the facts + intake schema: what's missing, what defaults apply, can we quote yet.",
     "sections": [],
     "how": ["Each intake field is MUST_ASK, DEFAULT (with a value) or OPTIONAL, and may depend on "
             "another field (e.g. venue only when event space is needed).",
             "Missing MUST_ASK fields become the clarifying questions; defaults become the "
             "'We've assumed' line."]},
    {"id": "pms", "name": "PMS availability", "module": "adapters/pms_insforge.py",
     "purpose": "Real per-night, per-room-type availability (total - sold - active holds). Never a "
                "speculative hold - it only reports.",
     "sections": [],
     "how": ["Reads the room inventory table per date and room type, minus active holds.",
             "A shortfall on any night shows as 'Inventory short' in the manager note."]},
]

_db = InsForgeDB()


def _source_whitelist() -> set[str]:
    return {a["source"] for a in AI_AGENTS.values()} | {t["module"] for t in DET_TOOLS}


def source(rel: str) -> str:
    """Return the source of a whitelisted module (read-only code visibility). No arbitrary paths."""
    if rel not in _source_whitelist():
        raise KeyError(rel)
    with open(os.path.join(_SRC_ROOT, rel), encoding="utf-8") as f:
        return f.read()


# ---- AI tools: schemas live in code; descriptions (the tool "prompts") are editable ----
AGENT_TOOLS = {"fact_extractor": ["record_facts"], "edit_interpreter": ["apply_edit"],
               "planner": ["write_plan"], "email_classifier": ["classify_email"],
               "email_query_agent": ["reply_to_guest", "escalate_to_owner"]}


def _base_tools() -> dict[str, dict]:
    from gsa.agent import extract, planner, query_agent  # deferred: they import this module
    return {"record_facts": extract._TOOL, "apply_edit": extract._EDIT_TOOL,
            "write_plan": planner._PLAN_TOOL, "classify_email": query_agent._CLASSIFY_TOOL,
            "reply_to_guest": query_agent._REPLY_TOOL, "escalate_to_owner": query_agent._ESCALATE_TOOL}


_TTL = 30.0
_cache: dict[str, tuple[float, object]] = {}


def _cached(key: str, load):
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < _TTL:
        return hit[1]
    value = load()
    _cache[key] = (time.monotonic(), value)
    return value


def _rows(table: str, key: str) -> dict[str, dict]:
    def load():
        try:
            return {r[key]: r for r in _db.select(table)}
        except Exception:   # DB down -> code defaults keep the agents running
            return {}
    return _cached(table, load)


def tool(name: str) -> dict:
    """The tool sent to the model: code schema + console-edited description / field prompts.
    Field names and types are never changed here (parsing depends on them)."""
    t = copy.deepcopy(_base_tools()[name])
    o = _rows("gs_tool_config", "tool_name").get(name) or {}
    if o.get("description"):
        t["description"] = o["description"]
    props = t["input_schema"]["properties"]
    for field, desc in (o.get("field_descriptions") or {}).items():
        if field in props and desc:
            props[field]["description"] = desc
    return t


def _describe_tool(name: str) -> dict:
    base, eff = _base_tools()[name], tool(name)
    bp, ep = base["input_schema"]["properties"], eff["input_schema"]["properties"]
    return {
        "name": name, "description": eff["description"], "default_description": base["description"],
        "fields": [{"name": k, "type": v.get("type", ""), "description": ep[k].get("description", ""),
                    "default_description": v.get("description", "")} for k, v in bp.items()],
        "customized": name in _rows("gs_tool_config", "tool_name"),
        "used_by": [a for a, ts in AGENT_TOOLS.items() if name in ts],
    }


def list_tools() -> dict:
    return {"ai_tools": [_describe_tool(n) for n in _base_tools()], "deterministic_tools": DET_TOOLS}


def save_tool(name: str, description: str | None, field_descriptions: dict, by: str | None) -> None:
    if name not in _base_tools():
        raise KeyError(name)
    before = _rows("gs_tool_config", "tool_name").get(name)
    row = {"tool_name": name, "description": description or None,
           "field_descriptions": {k: v for k, v in (field_descriptions or {}).items() if v},
           "updated_by": by, "updated_at": _now()}
    _upsert("gs_tool_config", row, tool_name=name)
    _history("tool", name, before, row, by)


def reset_tool(name: str, by: str | None) -> None:
    _history("tool", name, _rows("gs_tool_config", "tool_name").get(name), None, by)
    _db.delete("gs_tool_config", tool_name=name)
    _cache.clear()


# ---- skills: reusable instruction blocks attached to agents ----
def list_skills() -> list[dict]:
    attached = {aid: (o.get("skills") or []) for aid, o in _rows("gs_agent_config", "agent_id").items()}
    return [{**s, "used_by": [a for a, ids in attached.items() if s["id"] in ids]}
            for s in sorted(_rows("gs_skills", "id").values(), key=lambda s: s["name"])]


def save_skill(skill_id: str | None, name: str, content: str, enabled: bool, by: str | None) -> dict:
    if not name.strip() or not content.strip():
        raise ValueError("a skill needs a name and content")
    row = {"name": name.strip(), "content": content, "enabled": enabled, "updated_by": by,
           "updated_at": _now()}
    if skill_id:
        before = _rows("gs_skills", "id").get(skill_id)
        out = _db.update("gs_skills", row, id=skill_id)[0]
    else:
        before, out = None, _db.insert("gs_skills", [row])[0]
    _cache.clear()
    _history("skill", out["id"], before, out, by)
    return out


def delete_skill(skill_id: str, by: str | None) -> None:
    for aid, o in _rows("gs_agent_config", "agent_id").items():
        if skill_id in (o.get("skills") or []):
            _db.update("gs_agent_config", {"skills": [x for x in o["skills"] if x != skill_id]},
                       agent_id=aid)
    _history("skill", skill_id, _rows("gs_skills", "id").get(skill_id), None, by)
    _db.delete("gs_skills", id=skill_id)
    _cache.clear()


# ---- agents ----
def list_agents() -> dict:
    """AI agents with effective config, defaults, attached skills and tools, plus the engines."""
    overrides = _rows("gs_agent_config", "agent_id")
    agents = []
    for aid, d in AI_AGENTS.items():
        o = overrides.get(aid, {})
        agents.append({
            "id": aid, "name": d["name"], "purpose": d["purpose"], "kind": "ai",
            "source": d["source"],
            "model": o.get("model") or d["default_model"],
            "system_prompt": o.get("system_prompt") or d["default_system_prompt"],
            "default_model": d["default_model"], "default_system_prompt": d["default_system_prompt"],
            "skills": o.get("skills") or [],
            "customized": bool(o.get("system_prompt") or o.get("model") or o.get("skills")),
            "tools": [_describe_tool(n) for n in AGENT_TOOLS.get(aid, [])],
            "updated_by": o.get("updated_by"), "updated_at": o.get("updated_at"),
        })
    return {"agents": agents, "deterministic_tools": DET_TOOLS}


def effective(agent_id: str) -> dict:
    """Effective model + system prompt at call time: override or default, then the attached
    enabled skills appended as '# Skill: <name>' sections. Cached 30s; DB-safe."""
    d = AI_AGENTS[agent_id]
    o = _rows("gs_agent_config", "agent_id").get(agent_id) or {}
    skills = _rows("gs_skills", "id")
    prompt = o.get("system_prompt") or d["default_system_prompt"]
    for sid in o.get("skills") or []:
        sk = skills.get(sid)
        if sk and sk.get("enabled"):
            prompt += f"\n\n# Skill: {sk['name']}\n{sk['content']}"
    return {"model": o.get("model") or d["default_model"], "system_prompt": prompt}


def save(agent_id: str, system_prompt: str | None, model: str | None,
         skills: list[str] | None = None, by: str | None = None) -> None:
    if agent_id not in AI_AGENTS:
        raise KeyError(agent_id)
    known = _rows("gs_skills", "id")
    if any(sid not in known for sid in skills or []):
        raise ValueError("unknown skill")
    before = _rows("gs_agent_config", "agent_id").get(agent_id)
    row = {"agent_id": agent_id, "system_prompt": system_prompt or None, "model": model or None,
           "skills": list(skills or []), "updated_by": by, "updated_at": _now()}
    _upsert("gs_agent_config", row, agent_id=agent_id)
    _history("agent", agent_id, before, row, by)


def reset(agent_id: str, by: str | None = None) -> None:
    _history("agent", agent_id, _rows("gs_agent_config", "agent_id").get(agent_id), None, by)
    _db.delete("gs_agent_config", agent_id=agent_id)
    _cache.clear()


# ---- shared ----
def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _upsert(table: str, row: dict, **key) -> None:
    if _db.select(table, **key):
        _db.update(table, row, **key)
    else:
        _db.insert(table, [row])
    _cache.clear()


def _history(kind: str, key: str, before, after, by: str | None) -> None:
    _db.insert("gs_config_history", [{"kind": kind, "key": key, "before": before, "after": after,
                                       "by": by}])


def history(kind: str, key: str, limit: int = 30) -> list[dict]:
    return _db.select("gs_config_history", kind=kind, key=key, order="at.desc", limit=limit)
