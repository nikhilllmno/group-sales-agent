"""FastAPI surface for the Group Sales A screen + the email loop.

- GET  /api/enquiries                 list deals (for the leads table)
- GET  /api/enquiries/{tid}           one deal + its email thread
- POST /api/enquiries/{tid}/approve   send the current draft to the client (real email)
- POST /api/poll                      pull new client emails -> run the agent -> draft
- GET  /api/health
"""
from __future__ import annotations

import asyncio
import json
import threading
import dataclasses
import traceback
import uuid
from datetime import datetime, timezone

import requests
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from gsa.adapters import slack
from gsa.adapters.email_gmail import GmailEmailAdapter
from gsa.adapters.insforge import InsForgeDB
from gsa.agent import compose, correct, query_agent, registry
from gsa.agent.guest_queries import QueryDesk
from gsa.agent.outbox import send_in_thread
from gsa.agent.email_threads import base_subject, reply_envelope, route_message, strip_quoted
from gsa.agent.pdf import build_proposal_pdf
from gsa.agent.orchestrator import GroupSalesAgent, _quote_json, quote_from_json
from gsa.auth import current_user
from gsa.config import runtime
from gsa.settings import env, insforge_conn, require


class RefineIn(BaseModel):
    instruction: str = ""


class DraftIn(BaseModel):
    subject: str
    body: str


class FactsIn(BaseModel):
    facts: dict


class ChatIn(BaseModel):
    text: str


class AgentIn(BaseModel):
    system_prompt: str | None = None
    model: str | None = None
    skills: list[str] | None = None


class SectionIn(BaseModel):
    value: dict


class ToolIn(BaseModel):
    description: str | None = None
    field_descriptions: dict[str, str] = {}


class SkillIn(BaseModel):
    name: str
    content: str
    enabled: bool = True


def _serialize_pipeline(raw_facts: dict, p: dict) -> dict:
    """Turn a run_pipeline result into JSON for the step-by-step inspector."""
    ev = p["ev"]
    return {
        "raw_facts": raw_facts,
        "normalized_facts": p["facts"],
        "working_facts": p["wfacts"],
        "event": p["event"],
        "readiness": {
            "missing_required": p["missing"],
            "defaults": [[k, v] for k, v in ev.defaults],
            "next_questions": list(ev.next_questions),
            "can_quote": p["can_quote"],
        },
        "suggestions": p["suggestions"],
        "cross_sell": p["cross_sell"],
        "quote": _quote_json(p["quote"]) if p["quote"] else None,
        "displacement": dataclasses.asdict(p["displacement"]) if p["displacement"] else None,
        "availability": dataclasses.asdict(p["availability"]) if p["availability"] else None,
    }

app = FastAPI(title="Group Sales Agent", dependencies=[Depends(current_user)])
_ORIGINS = [o.strip() for o in (env("GSA_CONSOLE_ORIGIN") or "").split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=_ORIGINS + ["http://localhost:5173", "http://localhost:5174"],
                   allow_methods=["*"], allow_headers=["*"])

db = InsForgeDB()
agent = GroupSalesAgent(db, lambda: runtime.hotel_config(db))
email = GmailEmailAdapter()
desk = QueryDesk(db, email, slack)


@app.get("/gsa/api/health")
def health():
    return {"ok": True}


@app.api_route("/gsa/dbrelay/{path:path}", methods=["GET", "POST", "PATCH", "DELETE"])
async def db_relay(path: str, request: Request):
    """Forward database REST calls for a client whose network blocks the InsForge host.
    Only callers holding the InsForge admin key (sent as the Bearer token) are relayed."""
    base, key = insforge_conn()
    if request.headers.get("authorization") != f"Bearer {key}":
        raise HTTPException(401, "relay: bad key")
    headers = {k: v for k, v in request.headers.items() if k.lower() in ("authorization", "content-type", "prefer")}
    r = await asyncio.to_thread(requests.request, request.method, f"{base}/{path}",
                                params=list(request.query_params.multi_items()), headers=headers,
                                data=await request.body(), timeout=30)
    return Response(r.content, status_code=r.status_code, media_type=r.headers.get("content-type"))


@app.get("/gsa/api/hold")
async def hold():
    """A never-ending slow stream. The backend keeps one open to its own public URL so the hosting
    proxy always sees an active request and never auto-stops the machine (and the inbox poller)."""
    async def beat():
        while True:
            yield b" "
            await asyncio.sleep(20)
    return StreamingResponse(beat(), media_type="text/plain")


def _hold_open(url: str) -> None:
    with requests.get(f"{url}/gsa/api/hold", stream=True, timeout=(10, 60)) as r:
        for _ in r.iter_content(1):
            pass


@app.on_event("startup")
async def _stay_awake():
    """Hosted only (GSA_PUBLIC_URL set): hold a connection through the proxy, reopening it if dropped."""
    url = env("GSA_PUBLIC_URL")
    if not url:
        return

    async def loop():
        while True:
            try:
                await asyncio.to_thread(_hold_open, url)
            except Exception:
                traceback.print_exc()
            await asyncio.sleep(5)

    asyncio.create_task(loop())


@app.get("/gsa/api/agents")
def list_agents():
    """AI agents (editable prompt/model + tools) and the deterministic engines, for visibility."""
    return registry.list_agents()


@app.get("/gsa/api/me")
def me(user: str | None = Depends(current_user)):
    return {"email": user}


@app.put("/gsa/api/agents/{aid}")
def update_agent(aid: str, body: AgentIn, user: str | None = Depends(current_user)):
    try:
        registry.save(aid, body.system_prompt, body.model, body.skills, user)
    except KeyError:
        raise HTTPException(404, "unknown agent")
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"ok": True}


@app.post("/gsa/api/agents/{aid}/reset")
def reset_agent(aid: str, user: str | None = Depends(current_user)):
    registry.reset(aid, user)
    return {"ok": True}


# ---- console: tools, skills, knowledge, history ----
@app.get("/gsa/api/tools")
def list_tools():
    return registry.list_tools()


@app.put("/gsa/api/tools/{name}")
def update_tool(name: str, body: ToolIn, user: str | None = Depends(current_user)):
    try:
        registry.save_tool(name, body.description, body.field_descriptions, user)
    except KeyError:
        raise HTTPException(404, "unknown tool")
    return {"ok": True}


@app.post("/gsa/api/tools/{name}/reset")
def reset_tool(name: str, user: str | None = Depends(current_user)):
    registry.reset_tool(name, user)
    return {"ok": True}


@app.get("/gsa/api/skills")
def list_skills():
    return registry.list_skills()


@app.post("/gsa/api/skills")
def create_skill(body: SkillIn, user: str | None = Depends(current_user)):
    try:
        return registry.save_skill(None, body.name, body.content, body.enabled, user)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.put("/gsa/api/skills/{sid}")
def update_skill(sid: str, body: SkillIn, user: str | None = Depends(current_user)):
    try:
        return registry.save_skill(sid, body.name, body.content, body.enabled, user)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.delete("/gsa/api/skills/{sid}")
def delete_skill(sid: str, user: str | None = Depends(current_user)):
    registry.delete_skill(sid, user)
    return {"ok": True}


def _overrides() -> dict[str, dict]:
    return {r["section"]: r for r in db.select("gs_hotel_config", hotel_id=runtime.wyndham.HOTEL_ID)}


@app.get("/gsa/api/config/sections")
def config_sections():
    """Knowledge: every editable hotel-config section with its current values."""
    cfg, rows = runtime.hotel_config(db), _overrides()
    return {"sections": [{"id": s, "title": d["title"], "value": runtime.section_json(cfg, s),
                          "customized": s in rows, "updated_by": (rows.get(s) or {}).get("updated_by"),
                          "updated_at": (rows.get(s) or {}).get("updated_at")}
                         for s, d in runtime.SECTIONS.items()],
            "read_only": {a: getattr(cfg, a) for a in runtime.READ_ONLY}}


@app.put("/gsa/api/config/sections/{section}")
def update_section(section: str, body: SectionIn, user: str | None = Depends(current_user)):
    if section not in runtime.SECTIONS:
        raise HTTPException(404, "unknown section")
    unknown = set(body.value) - set(runtime.SECTIONS[section]["attrs"])
    if unknown:
        raise HTTPException(400, f"unknown fields: {', '.join(sorted(unknown))}")
    rows = _overrides()
    try:
        runtime.validate({**{s: r["value"] for s, r in rows.items()}, section: body.value})
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    key = {"hotel_id": runtime.wyndham.HOTEL_ID, "section": section}
    row = {**key, "value": body.value, "updated_by": user,
           "updated_at": datetime.now(timezone.utc).isoformat()}
    if section in rows:
        db.update("gs_hotel_config", row, **key)
    else:
        db.insert("gs_hotel_config", [row])
    db.insert("gs_config_history", [{"kind": "config", "key": section,
                                      "before": (rows.get(section) or {}).get("value"),
                                      "after": body.value, "by": user}])
    runtime.invalidate()
    return {"ok": True}


@app.delete("/gsa/api/config/sections/{section}")
def reset_section(section: str, user: str | None = Depends(current_user)):
    rows = _overrides()
    if section in rows:
        db.delete("gs_hotel_config", hotel_id=runtime.wyndham.HOTEL_ID, section=section)
        db.insert("gs_config_history", [{"kind": "config", "key": section,
                                          "before": rows[section]["value"], "after": None, "by": user}])
    runtime.invalidate()
    return {"ok": True}


@app.get("/gsa/api/pms/availability")
def pms_availability(start: str, nights: int = 7):
    """Rooms available per type per night (total - sold - active holds), for the PMS page."""
    from datetime import date
    if not 1 <= nights <= 31:
        raise HTTPException(400, "nights must be 1-31")
    return agent.pms.room_availability(date.fromisoformat(start), nights)


# ---- guest queries + Slack owner loop ----
@app.get("/gsa/api/queries")
def list_queries():
    """Guest-query and 'other' emails (group sales are under /enquiries)."""
    rows = db.select("gs_enquiries", order="updated_at.desc", limit=200, channel="email")
    return [r for r in rows if r.get("kind") in ("query", "other")]


class KbIn(BaseModel):
    content: str


@app.get("/gsa/api/kb")
def get_kb():
    rows = db.select("gs_kb_docs", hotel_id=runtime.wyndham.HOTEL_ID)
    return rows[0] if rows else {"content": "", "updated_by": None, "updated_at": None}


@app.put("/gsa/api/kb")
def put_kb(body: KbIn, user: str | None = Depends(current_user)):
    key = {"hotel_id": runtime.wyndham.HOTEL_ID}
    rows = db.select("gs_kb_docs", **key)
    row = {**key, "content": body.content, "updated_by": user,
           "updated_at": datetime.now(timezone.utc).isoformat()}
    if rows:
        db.update("gs_kb_docs", row, **key)
    else:
        db.insert("gs_kb_docs", [row])
    db.insert("gs_config_history", [{"kind": "kb", "key": "guest_kb", "by": user,
                                      "before": {"content": rows[0]["content"]} if rows else None,
                                      "after": {"content": body.content}}])
    return {"ok": True}


@app.post("/gsa/api/slack/events")
async def slack_events(request: Request, background: BackgroundTasks):
    """Slack Events API. Authenticated by Slack's signature (not console login). Acks at once and
    handles the owner's reply in the background; Slack retries are ignored."""
    raw = await request.body()
    if not slack.verify(request.headers.get("x-slack-signature", ""),
                        request.headers.get("x-slack-request-timestamp", ""), raw):
        raise HTTPException(401, "bad slack signature")
    payload = json.loads(raw)
    if payload.get("type") == "url_verification":
        return {"challenge": payload.get("challenge")}
    if request.headers.get("x-slack-retry-num"):
        return {"ok": True}
    ev = payload.get("event") or {}
    if (ev.get("type") != "message" or ev.get("subtype") or ev.get("bot_id")
            or not ev.get("thread_ts") or ev.get("thread_ts") == ev.get("ts")):
        return {"ok": True}
    try:
        db.insert("gs_slack_events", [{"event_id": payload.get("event_id")}])
    except Exception:   # already handled (unique event_id)
        return {"ok": True}
    background.add_task(_slack_reply, ev["thread_ts"], ev.get("user", ""), ev.get("text", ""))
    return {"ok": True}


def _slack_reply(thread_ts: str, user: str, text: str) -> None:
    try:
        desk.on_owner_message(thread_ts, user, text)
    except Exception as exc:
        traceback.print_exc()
        try:
            slack.post(f"Something went wrong: {exc}", thread_ts=thread_ts)
        except Exception:
            pass


@app.get("/gsa/api/history")
def config_history(kind: str, key: str):
    return registry.history(kind, key)


@app.get("/gsa/api/agents/source")
def agent_source(rel: str):
    """Read-only source of a whitelisted module (code visibility)."""
    try:
        return {"module": rel, "source": registry.source(rel)}
    except KeyError:
        raise HTTPException(404, "not a viewable module")


@app.get("/gsa/api/config/values")
def config_values():
    """The key deterministic config the engines read (current, including console edits)."""
    c = runtime.hotel_config(db)
    return {
        "rate_cards": c.RATE_CARDS,
        "volume_matrix": c.VOLUME_MATRIX,
        "weekend_pct": c.WEEKEND_PCT, "peak_pct": c.PEAK_PCT, "tax_rates": c.TAX_RATES,
        "displacement_thresholds": c.DISPLACEMENT_THRESHOLDS,
        "equipment": c.EQUIPMENT, "fnb_packages": c.FNB_PACKAGES, "drinks": c.DRINKS,
        "halls": {k: {"full_day": v["full_day"], "half_day": v["half_day"],
                      "capacity": v["capacity"]} for k, v in c.CONFERENCE_ROOMS.items()},
    }


@app.get("/gsa/api/overview")
def overview():
    """Value-weighted pipeline command-center, computed from real deals. Every number is real;
    stages with no deals report zero (no synthetic fill). All values are USD."""
    rows = db.select("gs_enquiries", limit=500, channel="email")
    now = datetime.now(timezone.utc)

    def parse(ts):
        try:
            return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        except Exception:
            return None

    def age_h(r):
        d = parse(r.get("updated_at"))
        return (now - d).total_seconds() / 3600 if d else 0.0

    def est_value(r):
        """A deal in collection has no quote yet -> estimate its potential pipeline value
        from the facts so the funnel reflects real opportunity, not zero."""
        q = (r.get("quote") or {}).get("total")
        if q:
            return q
        f = r.get("facts") or {}
        rooms = f.get("num_rooms") or 0
        nights = f.get("nights") or 1
        base = rooms * nights * 14000
        if f.get("needs_conference"):
            base += 250000
        base += (f.get("dinner_guests") or 0) * 2500
        return base

    def bucket():
        return {"count": 0, "value": 0}

    active, inactive = bucket(), bucket()          # COLLECTING, split by 48h staleness
    auto_approved = bucket()                        # sent with no human — always 0 (human approves every send)
    needs_review = bucket()                         # QUOTED, awaiting a manager decision
    awaiting = bucket()                             # SENT, awaiting the client
    booked = bucket()                               # CONFIRMED
    collection_days = []                            # created -> quoted, for deals that reached a quote

    for r in rows:
        st = r.get("status")
        total = (r.get("quote") or {}).get("total") or 0
        if st == "COLLECTING":
            tgt = active if age_h(r) < 48 else inactive
            tgt["count"] += 1
            tgt["value"] += est_value(r)
        elif st in ("QUOTED_ROUGH", "QUOTED_FINAL"):
            needs_review["count"] += 1; needs_review["value"] += total
        elif st == "SENT":
            awaiting["count"] += 1; awaiting["value"] += total
        elif st == "CONFIRMED":
            booked["count"] += 1; booked["value"] += total
        if st in ("QUOTED_ROUGH", "QUOTED_FINAL", "SENT", "CONFIRMED"):
            c, u = parse(r.get("created_at")), parse(r.get("updated_at"))
            if c and u and u >= c:
                collection_days.append((u - c).total_seconds() / 86400)

    total_deals = len(rows)
    # "Fully collected" = info complete and in decisioning (has a quote, not yet booked).
    fully_collected = {"count": needs_review["count"] + awaiting["count"] + auto_approved["count"],
                       "value": needs_review["value"] + awaiting["value"] + auto_approved["value"]}
    total_value = active["value"] + inactive["value"] + fully_collected["value"] + booked["value"]
    pct_of = lambda v: round(v / total_value * 100) if total_value else 0
    rate = lambda n: round(n / total_deals * 100) if total_deals else 0
    avg_days = round(sum(collection_days) / len(collection_days), 1) if collection_days else 0.0

    return {
        "kpis": {
            "ai_resolution_rate": rate(auto_approved["count"]),   # handled without humans (auto-approved, no manual review)
            "avg_collection_days": avg_days,
            "pending_review": needs_review["count"],
            # Conversion = enquiries that turned into a delivered proposal (sent) or a booking.
            "conversion_rate": rate(awaiting["count"] + booked["count"]),
            "conversion_sent": awaiting["count"] + booked["count"],
            "conversion_booked": booked["count"],
            "conversion_total": total_deals,
        },
        "pipeline": {
            "total": {"count": total_deals, "value": total_value},
            "fully_collected": {**fully_collected, "pct": pct_of(fully_collected["value"])},
            "active": active,
            "inactive": inactive,
            "auto_approved": auto_approved,
            "needs_review": needs_review,
            "awaiting_response": awaiting,
            "booked": {**booked, "pct": pct_of(booked["value"])},
        },
        "ai_activity": {
            "reactivation_queue": {"leads": inactive["count"], "value": inactive["value"]},
            "currently_collecting": {"threads": active["count"], "value": active["value"]},
            "auto_decisions": {"approved": auto_approved["count"], "value": auto_approved["value"]},
        },
    }


@app.get("/gsa/api/enquiries")
def list_enquiries(channel: str = "email"):
    """Email leads by default; channel=chat lists simulator deals."""
    return db.select("gs_enquiries", order="updated_at.desc", limit=200, channel=channel, kind="group")


def _display(v):
    """Human-readable fact value: config keys -> labels, booleans -> Yes/No."""
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, str):
        return fact_label(v)
    return v


def fact_label(v: str) -> str:
    return runtime.hotel_config(db).LABELS.get(v, v.capitalize() if v.islower() and "_" not in v else v)


@app.get("/gsa/api/enquiries/{tid}")
def get_enquiry(tid: str):
    rows = db.select("gs_enquiries", thread_id=tid)
    if not rows:
        raise HTTPException(404, "enquiry not found")
    emails = db.select("gs_emails", thread_id=tid, order="created_at.asc")
    return _view(rows[0], emails)


@app.get("/gsa/api/enquiries-full")
def list_enquiries_full():
    """Every group lead with its emails, in two queries (the dashboard's list view)."""
    rows = list_enquiries()
    emails = db.select_in("gs_emails", "thread_id", [r["thread_id"] for r in rows], order="created_at.asc")
    by: dict[str, list] = {}
    for m in emails:
        by.setdefault(m["thread_id"], []).append(m)
    return [_view(e, by.get(e["thread_id"], [])) for e in rows]


def _view(e: dict, emails: list[dict]) -> dict:
    """An enquiry as the UI shows it: readable facts, draft addressed reply-all."""
    e["facts_display"] = {k: _display(v) for k, v in (e.get("facts") or {}).items()}
    if e.get("draft") and any(m["direction"] == "inbound" for m in emails):
        env_ = reply_envelope(emails, require("GSA_AGENT_EMAIL"), e.get("subject"))
        e["draft"] |= {"to": env_["to"], "cc": env_["cc"], "subject": env_["subject"]}
    return {"enquiry": e, "emails": emails}


@app.post("/gsa/api/enquiries/{tid}/approve")
def approve_and_send(tid: str):
    rows = db.select("gs_enquiries", thread_id=tid)
    if not rows or not rows[0].get("draft"):
        raise HTTPException(400, "no draft to send")
    d = rows[0]["draft"]
    pdf = None
    if rows[0].get("quote"):
        facts = rows[0].get("facts") or {}
        cover = d["body"].split("PROPOSAL")[0].strip()
        pdf = build_proposal_pdf(rows[0].get("company") or "Guest",
                                 facts.get("event_type") or "event", rows[0]["quote"], cover=cover)
    try:
        env_ = send_in_thread(db, email, tid, d["body"], html=d.get("html"),
                              subject=rows[0].get("subject") or d["subject"], attachment=pdf,
                              attachment_name="Wyndham-Grand-Chicago-Proposal.pdf")
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    status = "SENT" if rows[0].get("quote") else "COLLECTING"  # a clarifier keeps collecting
    db.update("gs_enquiries", {"status": status, "draft": None}, thread_id=tid)
    return {"sent": True, "to": env_["to"], "cc": env_["cc"]}


@app.get("/gsa/api/enquiries/{tid}/pdf")
def proposal_pdf(tid: str):
    rows = db.select("gs_enquiries", thread_id=tid)
    if not rows or not rows[0].get("quote"):
        raise HTTPException(400, "no priced quote yet")
    e = rows[0]
    facts = e.get("facts") or {}
    cover = (e.get("draft") or {}).get("body", "").split("PROPOSAL")[0].strip()
    pdf = build_proposal_pdf(e.get("company") or "Guest", facts.get("event_type") or "event",
                             e["quote"], cover=cover)
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="proposal-{tid}.pdf"'})


@app.post("/gsa/api/enquiries/{tid}/refine")
def refine_draft(tid: str, body: RefineIn):
    """Copilot: redraft the pending reply (clarifier or proposal) per the manager's instruction,
    using the full thread. Quote numbers never change."""
    if not db.select("gs_enquiries", thread_id=tid):
        raise HTTPException(404, "enquiry not found")
    try:
        return agent.refine(tid, body.instruction)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/gsa/api/enquiries/{tid}/insight")
def enquiry_insight(tid: str):
    """Internal displacement + inventory + rate insight for the draft panel (never sent)."""
    return agent.insight(tid)


@app.post("/gsa/api/enquiries/{tid}/recalculate")
def recalculate(tid: str):
    """Apply hand-edited prices from the draft to the quote and refresh displacement."""
    if not db.select("gs_enquiries", thread_id=tid):
        raise HTTPException(404, "enquiry not found")
    return agent.recalculate(tid)


_MANUAL = "Manual edit:"


@app.put("/gsa/api/enquiries/{tid}/draft")
def save_draft(tid: str, body: DraftIn):
    """Manager edits the draft by hand (any text, numbers included). The PDF still comes from the
    stored quote, so amounts that are not in the quote are flagged on the draft."""
    rows = db.select("gs_enquiries", thread_id=tid)
    if not rows or not rows[0].get("draft"):
        raise HTTPException(400, "no draft to edit")
    e, d = rows[0], rows[0]["draft"]
    quote = quote_from_json(e["quote"]) if e.get("quote") else None
    flags = correct.unknown_amounts(body.body, quote, "")
    note = (d.get("manager_note") or "").split(_MANUAL)[0].strip()
    if flags:
        note = (note + f" {_MANUAL} " + ", ".join(correct.money(f) for f in flags)
                + " not in the quote; the PDF still shows the quote.").strip()
    draft = {**d, "subject": body.subject, "body": body.body,
             "html": compose._wrap_html(correct.text_html(body.body)),
             "manager_note": note or None, "manually_edited": True}
    db.update("gs_enquiries", {"draft": draft}, thread_id=tid)
    db.insert("gs_audit", [{"thread_id": tid, "event": "manual_edit", "payload": {"flags": flags}}])
    return {**draft, "flags": flags}


@app.get("/gsa/api/enquiries/{tid}/pipeline")
def get_pipeline(tid: str):
    """Step-by-step trace for a deal's stored facts (read-only inspection)."""
    rows = db.select("gs_enquiries", thread_id=tid)
    if not rows:
        raise HTTPException(404, "enquiry not found")
    facts = rows[0].get("facts") or {}
    return _serialize_pipeline(facts, agent.run_pipeline(facts))


@app.post("/gsa/api/enquiries/{tid}/pipeline")
def preview_pipeline(tid: str, body: FactsIn):
    """Re-run the deterministic pipeline on edited facts (no AI, no save) - live preview."""
    return _serialize_pipeline(body.facts, agent.run_pipeline(body.facts))


@app.post("/gsa/api/enquiries/{tid}/pipeline/apply")
def apply_pipeline(tid: str, body: FactsIn):
    """Commit edited facts: persist, re-run pipeline, regenerate the draft (AI compose)."""
    return agent.apply_facts(tid, body.facts)


def _chat_state(deal_id: str) -> dict:
    rows = db.select("gs_enquiries", thread_id=deal_id)
    e = rows[0] if rows else {}
    msgs = db.select("gs_emails", thread_id=deal_id, order="created_at.asc")
    facts = e.get("facts") or {}
    p = agent.run_pipeline(facts) if facts else None
    plan_rows = db.select("gs_plans", deal_id=deal_id, order="version.desc", limit=1)
    plan = plan_rows[0] if plan_rows else None
    return {
        "plan": ({"version": plan["version"], "md": plan.get("plan_md"),
                  "assumptions": plan.get("assumptions"), "open_items": plan.get("open_items"),
                  "trace": plan.get("trace")}
                 if plan else None),
        "deal_id": deal_id,
        "company": e.get("company"),
        "status": e.get("status"),
        "messages": [{"role": "client" if m["direction"] == "inbound" else "agent",
                      "text": m.get("body", ""), "html": m.get("html"), "at": m.get("created_at")}
                     for m in msgs],
        "facts": facts,
        "quote": e.get("quote"),
        "displacement": e.get("displacement"),
        "manager_note": (e.get("draft") or {}).get("manager_note"),
        "readiness": ({"can_quote": p["can_quote"], "missing": p["missing"],
                       "suggestions": p["suggestions"], "cross_sell": p["cross_sell"]} if p else None),
    }


@app.post("/gsa/api/chat/new")
def chat_new():
    """Start a fresh chat deal (tester role-plays the client)."""
    return {"deal_id": "chat-" + uuid.uuid4().hex[:8]}


@app.post("/gsa/api/chat/{deal_id}/message")
def chat_send(deal_id: str, body: ChatIn):
    """One client turn: Planner updates the versioned plan, deployer builds a quote when ready,
    agent drafts a reply (nothing is actually sent)."""
    draft = agent.chat_turn(deal_id, body.text)
    now = datetime.now(timezone.utc).isoformat()
    db.insert("gs_emails", [{"thread_id": deal_id, "direction": "outbound", "from_addr": "agent",
              "to_addr": deal_id, "subject": draft.get("subject", ""), "body": draft["body"],
              "html": draft.get("html"), "sent_at": now}])
    return {"reply": draft["body"], "html": draft.get("html"), "status": draft["status"],
            "plan_version": draft.get("plan_version"), "would_send": True, "state": _chat_state(deal_id)}


@app.get("/gsa/api/chat/{deal_id}")
def chat_get(deal_id: str):
    return _chat_state(deal_id)


@app.delete("/gsa/api/chat/{deal_id}")
def chat_reset(deal_id: str):
    for t in ("gs_emails", "gs_audit", "gs_enquiries", "gs_plans"):
        db.delete(t, **({"deal_id": deal_id} if t == "gs_plans" else {"thread_id": deal_id}))
    return {"ok": True}


@app.get("/gsa/api/chat/{deal_id}/plans")
def chat_plans(deal_id: str):
    rows = db.select("gs_plans", deal_id=deal_id, order="version.asc")
    return {"versions": [{"version": r["version"], "created_at": r.get("created_at"),
                          "narrative": r.get("narrative")} for r in rows]}


@app.get("/gsa/api/chat/{deal_id}/plan/{version}")
def chat_plan_version(deal_id: str, version: int):
    rows = db.select("gs_plans", deal_id=deal_id, version=version)
    if not rows:
        raise HTTPException(404, "plan version not found")
    r = rows[0]
    return {"version": r["version"], "md": r.get("plan_md"), "fields": r.get("fields"),
            "assumptions": r.get("assumptions"), "open_items": r.get("open_items"),
            "narrative": r.get("narrative")}


@app.post("/gsa/api/chat/{deal_id}/plan/{version}/revert")
def chat_plan_revert(deal_id: str, version: int):
    try:
        agent.revert_plan(deal_id, version)
    except ValueError:
        raise HTTPException(404, "plan version not found")
    return _chat_state(deal_id)


_poll_lock = threading.Lock()
_KIND = {"group_sales": "group", "query": "query", "other": "other"}


def _dispatch(tid: str, m) -> str:
    """Master orchestrator: a NEW thread is classified (group sales / guest query / other); a
    reply follows its thread's kind. Group sales -> GroupSalesAgent; query -> QueryDesk."""
    rows = db.select("gs_enquiries", select="kind", thread_id=tid)
    classification = None
    if rows:
        kind = rows[0]["kind"]
    else:
        classification = query_agent.classify(m.subject, strip_quoted(m.body) or m.body)
        kind = _KIND[classification["category"]]
    if kind == "group":
        try:
            return agent.handle_inbound(tid, m.from_addr, m.subject, m.body, to_addr=m.to_addr, cc=m.cc,
                                        message_id=m.message_id, in_reply_to=m.in_reply_to,
                                        references=m.references, sent_at=m.sent_at)["status"]
        except Exception as exc:
            _needs_review(tid, m, exc)
            raise
    desk.store(tid, m, kind, classification)
    return desk.handle(tid, m) if kind == "query" else "ignored (other)"


def _needs_review(tid: str, m, exc: Exception) -> None:
    """The email is already stored (so it is not retried): make the failure visible as a lead
    with status NEEDS_REVIEW instead of losing it silently."""
    if not db.select("gs_enquiries", thread_id=tid):
        db.insert("gs_enquiries", [{"thread_id": tid, "hotel_id": runtime.wyndham.HOTEL_ID,
                                    "channel": "email", "kind": "group", "status": "NEEDS_REVIEW",
                                    "client_email": m.from_addr, "subject": base_subject(m.subject),
                                    "company": m.from_addr.split("@")[-1]}])
    db.insert("gs_audit", [{"thread_id": tid, "event": "pipeline_error",
                            "payload": {"error": f"{type(exc).__name__}: {exc}"}}])


@app.post("/gsa/api/poll")
def poll_inbox():
    """Ingest new client emails from the agent inbox and run the agent on each, oldest first.

    One email thread = one deal: replies are linked by In-Reply-To/References (then Gmail's
    thread id). With GSA_ALLOW_ALL_SENDERS=1 (a dedicated agent inbox) anyone may start a thread;
    otherwise NEW threads need the allowlist (GSA_CLIENT_EMAILS / GSA_CLIENT_EMAIL). Replies on a
    tracked thread are accepted from anyone on it; automated mail is skipped. Messages are
    deduplicated by Message-ID and never marked read.
    """
    open_inbox = env("GSA_ALLOW_ALL_SENDERS", "0") == "1"
    raw = ",".join(x for x in (env("GSA_CLIENT_EMAILS"), env("GSA_CLIENT_EMAIL")) if x)
    allowed = None if open_inbox else {s.strip().lower() for s in raw.split(",") if s.strip()}
    if allowed is not None and not allowed:
        return {"processed": [], "note": "no allowed senders configured; poller disabled for safety"}
    with _poll_lock:
        known = {r["message_id"] for r in db.select("gs_emails", select="message_id")
                 if r.get("message_id")}
        threads = [r["thread_id"] for r in db.select("gs_enquiries", select="thread_id",
                                                     channel="email") if r["thread_id"].isdigit()]
        msgs = email.fetch("agent", from_addrs=None if open_inbox else sorted(allowed),
                           thread_keys=None if open_inbox else threads,
                           since_days=int(env("GSA_POLL_LOOKBACK_DAYS", "7")),
                           is_known=lambda mid: mid in known,
                           # a new account's first-time senders often land in Spam
                           mailboxes=("INBOX", "[Gmail]/Spam") if open_inbox else ("INBOX",))
        processed, skipped, errors = [], [], []
        for m in sorted(msgs, key=lambda m: m.sent_at):
            if not m.message_id or m.message_id in known:
                continue
            tid = route_message(db, m, allowed)
            if not tid:
                skipped.append({"from": m.from_addr, "subject": m.subject})
                continue
            try:  # isolate each email: one bad message must not block the rest
                status = _dispatch(tid, m)
                known.add(m.message_id)
                processed.append({"thread_id": tid, "status": status, "subject": m.subject})
            except Exception as exc:
                traceback.print_exc()
                errors.append({"thread_id": tid, "subject": m.subject, "error": str(exc)})
    return {"processed": processed, "skipped": skipped, "errors": errors}


@app.on_event("startup")
async def _autopoll():
    """Background inbox poller so new client emails ingest without a manual /poll."""
    if env("GSA_AUTOPOLL", "1") != "1":
        return
    interval = int(env("GSA_POLL_SECONDS", "20"))

    async def loop():
        while True:
            try:
                await asyncio.to_thread(poll_inbox)
            except Exception:
                traceback.print_exc()  # log, but never let the poller kill the server
            await asyncio.sleep(interval)

    asyncio.create_task(loop())
