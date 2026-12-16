"""FastAPI backend + single-page UI. Secrets stay server-side."""
from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from . import agents, deals
from .limits import claude_budget
from .matching import load_offers, rank, screen_offer
from .models import DEMO_BRIEF, BuyerBrief
from .negotiation import negotiate
from .onesoul import get_transport, public_events
from .screening import negotiate_all, results_from, screen_all, tournament

app = FastAPI(title="Greenlight")
STATIC = Path(__file__).parent / "static"
INDEX = (STATIC / "index.html").read_text()
LANDING = (STATIC / "landing.html").read_text()
BUYERS = json.loads((Path(__file__).parent / "data" / "buyers.json").read_text())
DEMO_RUN = json.loads((Path(__file__).parent / "data" / "demo_run.json").read_text())


class NegotiateRequest(BaseModel):
    brief: BuyerBrief
    offer_id: str


class NegotiateAllRequest(BaseModel):
    brief: BuyerBrief


class ParseBriefRequest(BaseModel):
    text: str = Field(min_length=3, max_length=1000)


class ApproveRequest(BaseModel):
    party: str
    terms_hash: str


@app.get("/", response_class=HTMLResponse)
def landing():
    return LANDING


@app.get("/app", response_class=HTMLResponse)
def index():
    return INDEX


@app.get("/api/buyers")
def buyers():
    """Synthetic demo buyers, each a ready-made brief that exercises a different outcome."""
    return BUYERS


@app.get("/api/status")
def status():
    return {
        "data": "Synthetic GB offers, hand-authored. No live market data.",
        "anthropic": (f"Live: {agents.model_name()}" if agents.anthropic_enabled()
                      else "Not configured: deterministic fallback messages"),
        "onesoul": get_transport().label,
        "modal": {"auto": "Modal if deployed, else labelled local fallback",
                  "local": "Local fallback (forced)", "modal": "Modal (required)"}[
            os.environ.get("PPA_SCREENING", "auto")],
        "demo_brief": DEMO_BRIEF.model_dump(mode="json"),
    }


@app.get("/api/offers")
def offers():
    return [o.public() for o in load_offers()]


@app.post("/api/demo/screen")
def demo_screen():
    """Guided demo: replay a recorded run of the demo brief. No Modal or Claude calls, so no rate limit."""
    return {**DEMO_RUN["screen"], "recorded": True}


@app.post("/api/demo/negotiate_all")
def demo_negotiate_all():
    """Guided demo: replay the recorded negotiations; approvals on the resulting deals are live."""
    outcomes = [{**o, "deal_state": deals.create(o["terms"]) if o["deal"] else None}
                for o in DEMO_RUN["negotiate_all"]["outcomes"]]
    return {**DEMO_RUN["negotiate_all"], "outcomes": outcomes, "recorded": True}


@app.post("/api/demo/tournament")
def demo_tournament():
    """Guided demo: replay the recorded strategy tournament; approvals on the resulting deals are live."""
    outcomes = [{**o, "deal_state": deals.create(o["terms"]) if o["deal"] else None}
                for o in DEMO_RUN["tournament"]["outcomes"]]
    return {**DEMO_RUN["tournament"], "outcomes": outcomes, "recorded": True}


@app.post("/api/warm")
def warm():
    """Called on page load so the first screening does not wait for Modal cold starts."""
    from . import screening

    return {"warmed": screening.warm(len(load_offers()))}


@app.post("/api/screen", dependencies=[Depends(claude_budget)])
def screen(brief: BuyerBrief):
    run = screen_all(brief, load_offers())
    ranked = rank(results_from(run))
    jobs = {j["offer_id"]: j for j in run["jobs"]}
    return {"executor": run["executor"], "note": run["note"], "wall_ms": run["wall_ms"],
            "results": [{**r.model_dump(mode="json"), "meet": jobs[r.offer_id]["meet"],
                         "job": {k: jobs[r.offer_id][k] for k in ("call_id", "task_id", "elapsed_ms")}}
                        for r in ranked]}


@app.post("/api/negotiate", dependencies=[Depends(claude_budget)])
def negotiate_route(req: NegotiateRequest):
    offer = next((o for o in load_offers() if o.id == req.offer_id), None)
    if offer is None:
        raise HTTPException(404, "Unknown offer")
    out = negotiate(req.brief, offer, get_transport())
    out["deal_state"] = deals.create(out["terms"]) if out["deal"] else None
    return out


@app.post("/api/negotiate_all", dependencies=[Depends(claude_budget)])
def negotiate_all_route(req: NegotiateAllRequest):
    eligible = [o for o in load_offers() if screen_offer(req.brief, o).status != "rejected"]
    run = negotiate_all(req.brief, eligible)
    outcomes = []
    for j in run["jobs"]:
        j["deal_state"] = deals.create(j["terms"]) if j["deal"] else None
        outcomes.append(j)
    return {"executor": run["executor"], "note": run["note"], "wall_ms": run["wall_ms"], "outcomes": outcomes}


@app.post("/api/tournament", dependencies=[Depends(claude_budget)])
def tournament_route(req: NegotiateAllRequest):
    """Every buyer strategy against every eligible offer in parallel; cheapest deal wins, Claude explains."""
    eligible = [o for o in load_offers() if screen_offer(req.brief, o).status != "rejected"]
    run = tournament(req.brief, eligible)
    return {"executor": run["executor"], "note": run["note"], "wall_ms": run["wall_ms"], **_judge(run["jobs"])}


def _judge(jobs: list[dict]) -> dict:
    for j in jobs:
        j["deal_state"] = deals.create(j["terms"]) if j["deal"] else None
    rows = [{"strategy": j["strategy"], "project": j["project"], "deal": j["deal"],
             "price": j["terms"]["price"] if j["deal"] else None} for j in jobs]
    done = [i for i, r in enumerate(rows) if r["deal"]]
    winner = min(done, key=lambda i: rows[i]["price"]) if done else None
    return {"outcomes": jobs, "winner": winner,
            "verdict": agents.judge_verdict(rows, rows[winner] if winner is not None else None)}


def _book(deal_id: str, choose) -> dict:
    """Shared by the live and replayed booking: validate the deal, let `choose` pick, store the result."""
    try:
        deal = deals.view(deal_id)
    except KeyError:
        raise HTTPException(404, "Unknown deal")
    if not deal["term_sheet"]:
        raise HTTPException(409, "both parties must approve the terms before booking an intro call")
    slots = deals.slots()
    try:
        ev = public_events()
        events = ev["upcoming"]  # never suggest meeting at an event that has already happened
    except Exception:
        events = []
    offer = next((o for o in load_offers() if o.id == deal["terms"]["offer_id"]), None)
    pick = choose(deal["terms"], [s.strftime("%a %d %b %H:%M") for s in slots], events,
                  offer.region if offer else "unknown")
    slot = pick["slot"] if 0 <= pick["slot"] < len(slots) else 0
    event = events[pick["event"]] if 0 <= pick["event"] < len(events) else None
    return deals.set_booking(deal_id, {"start": slots[slot].isoformat(), "agenda": pick["agenda"],
                                       "reason": pick["reason"], "event": event, "author": pick["author"]})


@app.post("/api/deals/{deal_id}/book", dependencies=[Depends(claude_budget)])
def book(deal_id: str):
    """Booking agent: Claude picks the slot, a live 1soul event and an agenda, then the invite reflects it."""
    return _book(deal_id, agents.book_meeting)


@app.post("/api/demo/book/{deal_id}")
def demo_book(deal_id: str):
    """Guided demo: replay the recorded booking decision. No Claude call."""
    try:
        booking = {**DEMO_RUN["booking"], "start": deals.slots()[0].isoformat()}  # recorded with no upcoming events
        return {**deals.set_booking(deal_id, booking), "recorded": True}
    except KeyError:
        raise HTTPException(404, "Unknown deal")
    except deals.ApprovalError as e:
        raise HTTPException(409, str(e))


@app.post("/api/deals/{deal_id}/approve")
def approve(deal_id: str, req: ApproveRequest):
    try:
        return deals.approve(deal_id, req.party, req.terms_hash)
    except KeyError:
        raise HTTPException(404, "Unknown deal")
    except deals.ApprovalError as e:
        raise HTTPException(409, str(e))


@app.get("/api/deals/{deal_id}")
def get_deal(deal_id: str):
    try:
        return deals.view(deal_id)
    except KeyError:
        raise HTTPException(404, "Unknown deal")


@app.get("/api/deals/{deal_id}/invite.ics")
def invite(deal_id: str):
    try:
        ics = deals.invite_ics(deal_id)
    except KeyError:
        raise HTTPException(404, "Unknown deal")
    except deals.ApprovalError as e:
        raise HTTPException(409, str(e))
    return Response(ics, media_type="text/calendar",
                    headers={"Content-Disposition": f'attachment; filename="ppa-intro-{deal_id}.ics"'})


@app.post("/api/parse_brief", dependencies=[Depends(claude_budget)])
def parse_brief(req: ParseBriefRequest):
    if not agents.anthropic_enabled():
        raise HTTPException(503, "Claude is not configured; fill in the form instead")
    try:
        return {"brief": agents.parse_brief(req.text, DEMO_BRIEF.model_dump(mode="json")),
                "author": f"anthropic:{agents.model_name()}"}
    except Exception as e:
        raise HTTPException(422, f"Could not turn that into a brief ({type(e).__name__}); try rephrasing")


@app.get("/api/onesoul/events")
def onesoul_events():
    try:
        return public_events()
    except Exception as e:
        raise HTTPException(502, f"1soul events API unavailable ({type(e).__name__})")
