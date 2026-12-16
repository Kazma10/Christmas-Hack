"""Deterministic screening and ranking. No AI here: every outcome is explainable from the inputs."""
from __future__ import annotations

import json
from pathlib import Path

from .models import BuyerBrief, Factor, ProviderOffer, ScreeningResult

OFFERS_PATH = Path(__file__).parent / "data" / "offers.json"


def load_offers() -> list[ProviderOffer]:
    return [ProviderOffer(**o) for o in json.loads(OFFERS_PATH.read_text())]


def term_overlap(brief: BuyerBrief, offer: ProviderOffer) -> tuple[int, int] | None:
    lo = max(brief.min_term_years, offer.min_term_years)
    hi = min(brief.max_term_years, offer.max_term_years)
    return (lo, hi) if lo <= hi else None


def screen_offer(brief: BuyerBrief, offer: ProviderOffer) -> ScreeningResult:
    reasons: list[str] = []
    hard_fail = False

    if offer.available_mwh < brief.annual_mwh:
        hard_fail = True
        reasons.append(f"Insufficient volume: {offer.available_mwh:,.0f} MWh/yr available, {brief.annual_mwh:,.0f} needed.")
    if offer.region not in brief.accepted_regions():
        hard_fail = True
        reasons.append(f"Region {offer.region} is outside the buyer's delivery region ({brief.region}).")
    techs = [t.lower() for t in brief.technologies]
    if offer.technology.lower() not in techs:
        hard_fail = True
        reasons.append(f"Technology {offer.technology} is not in the buyer's accepted list ({', '.join(brief.technologies)}).")
    overlap = term_overlap(brief, offer)
    if overlap is None:
        hard_fail = True
        reasons.append(
            f"No overlapping term: buyer {brief.min_term_years}-{brief.max_term_years} yrs, "
            f"provider {offer.min_term_years}-{offer.max_term_years} yrs.")
    if offer.earliest_start > brief.start_latest:
        hard_fail = True
        reasons.append(f"Earliest start {offer.earliest_start} is after the buyer's latest start {brief.start_latest}.")

    if offer.asking_price <= brief.max_price:
        price_status = "direct_fit"
        reasons.append(f"Asking price £{offer.asking_price:g}/MWh is within the £{brief.max_price:g}/MWh ceiling.")
    elif offer.price_floor <= brief.max_price:
        price_status = "negotiable"
        reasons.append(
            f"Asking price £{offer.asking_price:g}/MWh is above the £{brief.max_price:g}/MWh ceiling, "
            "but the provider's confidential floor is at or below it.")
    else:
        price_status = "rejected"
        hard_fail = True
        reasons.append("Provider's confidential price floor is above the buyer's ceiling: no deal is possible on price.")

    factors = _factors(brief, offer, overlap, techs)
    status = "rejected" if hard_fail else price_status
    score = round(sum(f.points for f in factors), 1) if status != "rejected" else 0.0
    return ScreeningResult(offer_id=offer.id, project=offer.project, status=status, score=score,
                           factors=factors, reasons=reasons)


def _factors(brief, offer, overlap, techs) -> list[Factor]:
    ceiling = brief.max_price
    if offer.asking_price <= ceiling:
        headroom = (ceiling - offer.asking_price) / ceiling
        price_pts = 30 + min(10.0, headroom * 100)
        price_detail = f"£{ceiling - offer.asking_price:g}/MWh below ceiling"
    elif offer.price_floor <= ceiling:
        # Uses public values only, so the score never leaks the confidential floor.
        price_pts = max(0.0, 25 - 100 * (offer.asking_price - ceiling) / ceiling)
        price_detail = f"£{offer.asking_price - ceiling:g}/MWh above ceiling, negotiable"
    else:
        price_pts, price_detail = 0.0, "floor above ceiling"

    if offer.available_mwh >= brief.annual_mwh:
        vol_pts = 20 * brief.annual_mwh / offer.available_mwh * 0.5 + 10
        vol_detail = f"uses {brief.annual_mwh / offer.available_mwh:.0%} of available volume"
    else:
        vol_pts = 0.0
        vol_detail = f"covers {offer.available_mwh / brief.annual_mwh:.0%} of demand"

    span = brief.max_term_years - brief.min_term_years + 1
    term_pts = 15 * (overlap[1] - overlap[0] + 1) / span if overlap else 0.0
    term_detail = f"{overlap[0]}-{overlap[1]} yrs overlap" if overlap else "no overlap"

    in_region = offer.region in brief.accepted_regions()
    region_pts = 10.0 if in_region else 0.0

    tech = offer.technology.lower()
    tech_pts = 15.0 if techs and tech == techs[0] else 10.0 if tech in techs else 0.0
    tech_detail = "first preference" if tech_pts == 15 else "accepted" if tech_pts else "not accepted"

    return [
        Factor(name="price", points=round(price_pts, 1), max_points=40, detail=price_detail),
        Factor(name="volume fit", points=round(vol_pts, 1), max_points=20, detail=vol_detail),
        Factor(name="term overlap", points=round(term_pts, 1), max_points=15, detail=term_detail),
        Factor(name="region", points=region_pts, max_points=10, detail=offer.region),
        Factor(name="technology", points=tech_pts, max_points=15, detail=f"{offer.technology}, {tech_detail}"),
    ]


_ORDER = {"direct_fit": 0, "negotiable": 1, "rejected": 2}


def rank(results: list[ScreeningResult]) -> list[ScreeningResult]:
    return sorted(results, key=lambda r: (_ORDER[r.status], -r.score, r.offer_id))
