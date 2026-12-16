"""Dual-approval gate. The term sheet unlocks only when buyer and provider approve the same terms hash."""
from __future__ import annotations

import hashlib
import json
import threading
import uuid
from datetime import datetime, time, timedelta, timezone

PARTIES = ("buyer", "provider")
_deals: dict[str, dict] = {}
_lock = threading.Lock()


MAX_DEALS = 2000


class ApprovalError(Exception):
    pass


def terms_hash(terms: dict) -> str:
    return hashlib.sha256(json.dumps(terms, sort_keys=True).encode()).hexdigest()[:16]


def create(terms: dict, region: str = "unknown") -> dict:
    deal = {"id": uuid.uuid4().hex[:12], "terms": terms, "terms_hash": terms_hash(terms),
            "approvals": {p: None for p in PARTIES}, "region": region}
    with _lock:
        _deals[deal["id"]] = deal
        while len(_deals) > MAX_DEALS:  # demo store: drop the oldest so memory stays bounded
            del _deals[next(iter(_deals))]
    return view(deal["id"])


def approve(deal_id: str, party: str, approved_hash: str) -> dict:
    with _lock:
        deal = _deals.get(deal_id)
        if deal is None:
            raise KeyError(deal_id)
        if party not in PARTIES:
            raise ApprovalError(f"party must be one of {PARTIES}")
        if approved_hash != deal["terms_hash"]:
            raise ApprovalError("approved terms do not match the current terms")
        deal["approvals"][party] = approved_hash
    return view(deal_id)


def view(deal_id: str) -> dict:
    deal = _deals[deal_id]
    both = all(deal["approvals"][p] == deal["terms_hash"] for p in PARTIES)
    return {**{k: deal[k] for k in ("id", "terms", "terms_hash")}, "booking": deal.get("booking"),
            "region": deal.get("region", "unknown"),
            "approvals": {p: deal["approvals"][p] is not None for p in PARTIES},
            "term_sheet": term_sheet(deal["terms"]) if both else None}


def term_sheet(t: dict) -> str:
    return "\n".join([
        "SIMULATED LETTER OF INTENT - NON-BINDING DEMO OUTPUT",
        "Synthetic data only. Not a contract, legal document, or financial advice.",
        "",
        f"Project:        {t['project']}",
        f"Price:          £{t['price']:g}/MWh (fixed)",
        f"Volume:         {t['annual_mwh']:,.0f} MWh per year",
        f"Term:           {t['term_years']} years",
        f"Start date:     {t['start_date']}",
        "",
        "Approved by: buyer (demo) and provider (demo).",
    ])


def _ics_text(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    return "\r\n ".join(line[i:i + 60] for i in range(0, len(line), 60))


def slots(now: datetime | None = None) -> list[datetime]:
    """Candidate intro-call slots: 10:00 and 14:00 UTC on the next three weekdays."""
    day, out = (now or datetime.now(timezone.utc)).date(), []
    while len(out) < 6:
        day += timedelta(days=1)
        if day.weekday() < 5:
            out += [datetime.combine(day, time(h), timezone.utc) for h in (10, 14)]
    return out


def set_booking(deal_id: str, booking: dict) -> dict:
    """Store the booking agent's choice (slot, agenda, 1soul event). Only after both parties approve."""
    if not view(deal_id)["term_sheet"]:
        raise ApprovalError("both parties must approve the terms before booking an intro call")
    with _lock:
        _deals[deal_id]["booking"] = booking
    return view(deal_id)


def invite_ics(deal_id: str, now: datetime | None = None) -> str:
    """30-minute buyer-provider intro call at the booked slot (default: next weekday 10:00 UTC).
    Only after both parties approve."""
    deal = view(deal_id)
    if not deal["term_sheet"]:
        raise ApprovalError("both parties must approve the terms before booking an intro call")
    t = deal["terms"]
    now = now or datetime.now(timezone.utc)
    booking = deal["booking"]
    start = datetime.fromisoformat(booking["start"]) if booking else slots(now)[0]
    fmt = "%Y%m%dT%H%M%SZ"
    desc = (f"Intro call to discuss the simulated, non-binding PPA terms agreed by the buyer and provider agents: "
            f"{t['project']}, £{t['price']:g}/MWh, {t['annual_mwh']:,.0f} MWh/yr, {t['term_years']} years from "
            f"{t['start_date']}. Terms hash {deal['terms_hash']}. Synthetic demo data; not a contract.")
    if booking:
        desc += "\n\nAgenda:\n" + "\n".join(f"{i}. {a}" for i, a in enumerate(booking["agenda"], 1))
        if booking.get("event"):
            desc += f"\n\nMeet in person: {booking['event']['title']} ({booking['event'].get('location_label') or ''})."
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//PPA Matchmaker//hackathon demo//EN", "METHOD:PUBLISH",
             "BEGIN:VEVENT", f"UID:{deal_id}@ppa-matchmaker.demo", f"DTSTAMP:{now.strftime(fmt)}",
             "ORGANIZER;CN=Greenlight (demo):mailto:noreply@ppa-matchmaker.demo",
             f"DTSTART:{start.strftime(fmt)}", f"DTEND:{(start + timedelta(minutes=30)).strftime(fmt)}",
             f"SUMMARY:{_ics_text('PPA intro call: buyer x ' + t['project'])}",
             f"DESCRIPTION:{_ics_text(desc)}", "END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"
