"""Dual-approval gate. The term sheet unlocks only when buyer and provider approve the same terms hash."""
from __future__ import annotations

import hashlib
import json
import threading
import uuid

PARTIES = ("buyer", "provider")
_deals: dict[str, dict] = {}
_lock = threading.Lock()


class ApprovalError(Exception):
    pass


def terms_hash(terms: dict) -> str:
    return hashlib.sha256(json.dumps(terms, sort_keys=True).encode()).hexdigest()[:16]


def create(terms: dict) -> dict:
    deal = {"id": uuid.uuid4().hex[:12], "terms": terms, "terms_hash": terms_hash(terms),
            "approvals": {p: None for p in PARTIES}}
    with _lock:
        _deals[deal["id"]] = deal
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
    return {**{k: deal[k] for k in ("id", "terms", "terms_hash")},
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
